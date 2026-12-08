"""IA do dermatoscópio: ConvNeXt-T de 7 classes (HAM10000, sem vazamento) com pesos por classe.

Origem: pasta IA-Final do TCC (1_modelo/). Os 4 arquivos ficam em servidor/ia/pesos/:
  model.onnx          rede ConvNeXt-T, saída já em probabilidades, TTA de 8 simetrias embutido
  labels.json         ordem das 7 classes
  preprocessing.json  redimensionar o lado menor para 384, recorte central 384x384, normalizar
  thresholds.json     prior do treino e pesos por classe (escolhidos na validação)

Regra (igual à do TCC):
  classe = argmax_c P(c) / prior_c * exp(w_c)
  encaminhar se a classe for akiec, bcc ou mel

As 5 fotos são combinadas pela média das probabilidades antes de aplicar a regra, para
que uma foto tremida não decida sozinha. As confianças mostradas são as probabilidades
do modelo (média das 5 fotos), sem os pesos.

Os números do TCC (acurácia balanceada 0,79 a 0,81) valem para fotos dermatoscópicas do
HAM10000. Para as imagens do ESP32 eles ainda não foram medidos.
"""

import json
from pathlib import Path

from ia.contrato import IANaoInstalada, Resultado, media

PASTA_PESOS = Path(__file__).resolve().parent / "pesos"

ENCAMINHAR = "encaminhar_ao_dermatologista"
BENIGNO = "benigno"
NAO_BENIGNAS = {"akiec", "bcc", "mel"}

# Nome mostrado no site (o site troca "_" por espaço e acerta os acentos que conhece)
NOMES = {
    "akiec": "ceratose_actinica",
    "bcc": "carcinoma_basocelular",
    "bkl": "ceratose_benigna",
    "df": "dermatofibroma",
    "mel": "melanoma",
    "nv": "nevo_melanocitico",
    "vasc": "lesao_vascular",
}


class Modelo:
    def carregar(self) -> None:
        """Roda uma vez, quando o servidor liga."""
        arquivos = ["model.onnx", "labels.json", "preprocessing.json", "thresholds.json"]
        faltando = [a for a in arquivos if not (PASTA_PESOS / a).exists()]
        if faltando:
            raise IANaoInstalada(f"Faltam em servidor/ia/pesos/: {', '.join(faltando)}")

        import numpy as np
        import onnxruntime as ort

        ler = lambda nome: json.loads((PASTA_PESOS / nome).read_text(encoding="utf-8"))
        self.classes = ler("labels.json")["classes"]
        self.spec = ler("preprocessing.json")
        thr = ler("thresholds.json")
        if thr["class_order"] != self.classes:
            raise ValueError("thresholds.json tem outra ordem de classes que labels.json")
        self.ajuste = np.exp(np.array(thr["class_weights"], dtype=np.float64)) / np.array(
            thr["class_prior_train"], dtype=np.float64
        )
        self.np = np
        self.sessao = ort.InferenceSession(str(PASTA_PESOS / "model.onnx"), providers=["CPUExecutionProvider"])

    def _preprocessar(self, caminho: Path):
        """Mesmo pré-processamento do treino (cópia de dermatriagem.inference.preprocess)."""
        from PIL import Image, ImageOps

        np, spec = self.np, self.spec
        with Image.open(caminho) as f:
            img = ImageOps.exif_transpose(f).convert("RGB")
        s = spec["resize_shorter"]
        w, h = img.size
        nw, nh = (s, int(h * s / w)) if w <= h else (int(w * s / h), s)
        img = img.resize((nw, nh), Image.BILINEAR)
        cw, ch = spec["center_crop"]
        esq, topo = int(round((nw - cw) / 2.0)), int(round((nh - ch) / 2.0))
        img = img.crop((esq, topo, esq + cw, topo + ch))
        x = np.asarray(img, dtype=np.float32) * spec["scale"]
        x = (x - np.array(spec["mean"], dtype=np.float32)) / np.array(spec["std"], dtype=np.float32)
        return x.transpose(2, 0, 1)[None]

    def _probabilidades(self, caminho: Path) -> dict[str, float]:
        saida = self.sessao.run([self.spec["output_name"]], {self.spec["input_name"]: self._preprocessar(caminho)})
        return {c: float(p) for c, p in zip(self.classes, saida[0][0])}

    def _decidir(self, probs: dict[str, float]) -> str:
        """Classe decidida pela regra com pesos: argmax P(c) / prior_c * exp(w_c)."""
        p = self.np.array([probs[c] for c in self.classes], dtype=self.np.float64)
        return self.classes[int((p * self.ajuste).argmax())]

    def analisar(self, imagens: list[Path]) -> Resultado:
        """Recebe os caminhos das 5 fotos (em ordem) e devolve um único Resultado."""
        por_foto = [self._probabilidades(img) for img in imagens]
        probs = media(por_foto)
        decidida = self._decidir(probs)

        p_encaminhar = sum(probs[c] for c in NAO_BENIGNAS)
        grupo = ENCAMINHAR if decidida in NAO_BENIGNAS else BENIGNO
        grupos = {BENIGNO: min(1.0, max(0.0, 1.0 - p_encaminhar)), ENCAMINHAR: min(1.0, p_encaminhar)}

        quadros = []
        for p in por_foto:
            c = self._decidir(p)
            quadros.append({"classe": NOMES[c], "confianca": p[c]})

        return Resultado(
            classe=grupo,
            confianca=grupos[grupo],
            probabilidades=grupos,
            subtipo=NOMES[decidida],
            subtipo_confianca=probs[decidida],
            subtipo_probabilidades={NOMES[c]: v for c, v in probs.items()},
            por_quadro=quadros,
        )
