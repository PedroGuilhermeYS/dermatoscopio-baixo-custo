# Instalar a IA

Só um arquivo muda: [`servidor/ia/modelo.py`](../servidor/ia/modelo.py).

> A IA do projeto (ConvNeXt-T) já vem instalada: o `iniciar_servidor.bat` baixa o `model.onnx` da Release `pesos-v1` ([`baixar_pesos.py`](../servidor/ia/baixar_pesos.py)). Os passos abaixo são para trocar por outro modelo.

1. Copie os pesos para `servidor/ia/pesos/` (o Git ignora arquivos grandes como `.onnx` e `.pt`; os `.json` entram no repositório).
2. Preencha a classe `Modelo`.
3. Instale as bibliotecas da IA no ambiente do servidor, por exemplo `.venv\Scripts\python -m pip install ultralytics`, e acrescente-as ao `requirements.txt`.
4. Reinicie o servidor.

## Contrato

```python
class Modelo:
    def carregar(self) -> None: ...                            # uma vez, ao ligar
    def analisar(self, imagens: list[Path]) -> Resultado: ...  # as 5 fotos, em ordem
```

`Resultado` (em [`contrato.py`](../servidor/ia/contrato.py)); confianças e probabilidades vão de 0 a 1:

| Campo | Obrigatório | Exemplo |
|---|---|---|
| `classe` | sim | `"benigno"` |
| `confianca` | sim | `0.91` |
| `probabilidades` | não | `{"benigno": 0.91, "maligno": 0.09}` |
| `subtipo`, `subtipo_confianca`, `subtipo_probabilidades` | não | `"nevo_melanocitico"`, `0.8`, `{...}` |
| `por_quadro` | não | `[{"classe": "benigno", "confianca": 0.9}, ...]` |

Se a IA der erro, a sessão fica como "Análise falhou", as fotos continuam salvas e o site oferece tentar de novo.

## Exemplo: YOLO em cascata

Combina as 5 fotos pela média das probabilidades antes de escolher o segundo modelo. Assim, uma foto tremida não decide sozinha o ramo da cascata.

```python
from pathlib import Path

from ia.contrato import Resultado, media

PASTA_PESOS = Path(__file__).resolve().parent / "pesos"


class Modelo:
    def carregar(self) -> None:
        from ultralytics import YOLO

        self.binario = YOLO(PASTA_PESOS / "binary.pt")
        self.ramos = {
            "benigno": YOLO(PASTA_PESOS / "benign.pt"),
            "maligno": YOLO(PASTA_PESOS / "malignant.pt"),
        }

    @staticmethod
    def _probabilidades(modelo, imagens: list[Path]) -> list[dict[str, float]]:
        # Passe o caminho do arquivo: o Ultralytics interpreta arrays NumPy como
        # BGR, e um array RGB chegaria à rede com as cores trocadas.
        return [
            {r.names[i]: float(p) for i, p in enumerate(r.probs.data.tolist())}
            for r in (modelo.predict(source=str(img), verbose=False)[0] for img in imagens)
        ]

    def analisar(self, imagens: list[Path]) -> Resultado:
        por_foto = self._probabilidades(self.binario, imagens)
        probs = media(por_foto)
        classe = max(probs, key=probs.get)

        sub = media(self._probabilidades(self.ramos[classe], imagens))
        subtipo = max(sub, key=sub.get)

        return Resultado(
            classe=classe,
            confianca=probs[classe],
            probabilidades=probs,
            subtipo=subtipo,
            subtipo_confianca=sub[subtipo],
            subtipo_probabilidades=sub,
            por_quadro=[{"classe": max(p, key=p.get), "confianca": max(p.values())} for p in por_foto],
        )
```

## Cuidados ao avaliar

- As imagens do ESP32 (lente, iluminação, foco) são diferentes das do HAM10000. A acurácia medida na validação do treino não vale automaticamente para este aparelho.
- O HAM10000 tem várias fotos da mesma lesão (`lesion_id`). Se a divisão treino/validação não separar por lesão, a acurácia sai inflada.
- O modelo sempre escolhe uma das classes que conhece, mesmo em uma foto sem lesão nenhuma.
