"""Laudo do exame em PDF, desenhado com o Pillow (já instalado): nada novo para instalar.

Página A4 a 150 dpi. Se o texto não couber, o laudo continua em outra página.
"""

import io
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

DPI = 150
LARGURA, ALTURA = 1240, 1754  # A4
MARGEM = 90
UTIL = LARGURA - 2 * MARGEM

VIOLETA = (90, 45, 145)
TINTA = (27, 26, 34)
SUAVE = (95, 94, 107)
LINHA = (212, 213, 220)
FUNDO_BARRA = (236, 229, 245)

_FONTES = {
    False: ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Helvetica.ttc"),
    True: ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Helvetica.ttc"),
}

# As pastas do treino não têm acento; no laudo entra o nome correto.
NOMES = {
    "benigno": "Benigno",
    "encaminhar_ao_dermatologista": "Encaminhar ao dermatologista",
    "nevo_melanocitico": "Nevo melanocítico",
    "lesao_vascular": "Lesão vascular",
    "ceratose_actinica": "Ceratose actínica",
}
PARECERES = {"concorda": "Concorda com a IA", "discorda": "Discorda da IA", "inconclusivo": "Inconclusivo"}
RESSALVA = (
    "Protótipo acadêmico (TCC). O resultado da IA é uma triagem e não é diagnóstico: "
    "não substitui a avaliação presencial de um dermatologista. Desempenho medido em imagens "
    "dermatoscópicas do HAM10000; com as imagens deste aparelho ainda não foi avaliado."
)


def nome_classe(classe: str) -> str:
    conhecido = NOMES.get(str(classe).lower())
    if conhecido:
        return conhecido
    t = str(classe).replace("_", " ").lower()
    return t[:1].upper() + t[1:]


def data_br(iso: str | None, com_hora: bool = True) -> str:
    if not iso:
        return "–"
    if len(iso) == 10:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M" if com_hora else "%d/%m/%Y")


def pct(v: float) -> str:
    return f"{v * 100:.1f}%".replace(".", ",")


@lru_cache(maxsize=None)
def fonte(tamanho: int, negrito: bool = False) -> ImageFont.ImageFont:
    for nome in _FONTES[negrito]:
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    return ImageFont.load_default(tamanho)


class _Documento:
    """Desenha de cima para baixo e abre outra página quando o espaço acaba."""

    def __init__(self, rodape: str):
        self.paginas: list[Image.Image] = []
        self.rodape = rodape
        self._nova_pagina()

    def _nova_pagina(self) -> None:
        self.img = Image.new("RGB", (LARGURA, ALTURA), "white")
        self.d = ImageDraw.Draw(self.img)
        self.paginas.append(self.img)
        self.y = MARGEM

    def caber(self, altura: int) -> None:
        if self.y + altura > ALTURA - MARGEM - 60:
            self._nova_pagina()

    def texto(self, texto: str, tamanho: int = 26, negrito: bool = False, cor=TINTA, x: int = MARGEM,
              largura: int = UTIL, espaco: float = 1.35) -> None:
        f = fonte(tamanho, negrito)
        altura_linha = round(tamanho * espaco)
        for linha in self._quebrar(texto, f, largura):
            self.caber(altura_linha)
            self.d.text((x, self.y), linha, font=f, fill=cor)
            self.y += altura_linha

    def _quebrar(self, texto: str, f, largura: int) -> list[str]:
        linhas = []
        for paragrafo in str(texto).split("\n"):
            atual = ""
            for palavra in paragrafo.split():
                teste = f"{atual} {palavra}".strip()
                if self.d.textlength(teste, font=f) <= largura or not atual:
                    atual = teste
                else:
                    linhas.append(atual)
                    atual = palavra
            linhas.append(atual)
        return linhas

    def secao(self, titulo: str) -> None:
        self.caber(90)
        self.y += 14
        self.d.text((MARGEM, self.y), titulo.upper(), font=fonte(22, True), fill=VIOLETA)
        self.y += 32
        self.d.line((MARGEM, self.y, LARGURA - MARGEM, self.y), fill=LINHA, width=2)
        self.y += 12

    def campos(self, pares: list[tuple[str, str]], colunas: int = 2) -> None:
        largura = UTIL // colunas
        for i in range(0, len(pares), colunas):
            self.caber(70)
            topo = self.y
            for j, (rotulo, valor) in enumerate(pares[i:i + colunas]):
                x = MARGEM + j * largura
                self.d.text((x, topo), rotulo, font=fonte(20), fill=SUAVE)
                self.d.text((x, topo + 26), self._cortar(valor, fonte(26, True), largura - 20),
                            font=fonte(26, True), fill=TINTA)
            self.y = topo + 72

    def _cortar(self, texto: str, f, largura: int) -> str:
        texto = str(texto)
        if self.d.textlength(texto, font=f) <= largura:
            return texto
        while texto and self.d.textlength(texto + "…", font=f) > largura:
            texto = texto[:-1]
        return texto + "…"

    def fotos(self, caminhos: list[Path]) -> None:
        if not caminhos:
            self.texto("Sem fotos.", cor=SUAVE)
            return
        n = len(caminhos)
        lado = min((UTIL - 14 * (n - 1)) // n, 180)
        espaco = (UTIL - lado * n) // (n - 1) if n > 1 else 0
        self.caber(lado + 40)
        for i, caminho in enumerate(caminhos):
            x = MARGEM + i * (lado + espaco)
            try:
                with Image.open(caminho) as f:
                    miniatura = ImageOps.fit(ImageOps.exif_transpose(f).convert("RGB"), (lado, lado))
                self.img.paste(miniatura, (x, self.y))
            except OSError:
                self.d.rectangle((x, self.y, x + lado, self.y + lado), fill=LINHA)
            self.d.rectangle((x, self.y, x + lado - 1, self.y + lado - 1), outline=LINHA, width=2)
            self.d.text((x, self.y + lado + 6), f"Foto {i + 1}", font=fonte(18), fill=SUAVE)
        self.y += lado + 40

    def barras(self, probabilidades: dict[str, float]) -> None:
        """Probabilidades em duas colunas, da maior para a menor (lidas de cima para baixo)."""
        itens = sorted(probabilidades.items(), key=lambda kv: -kv[1])
        metade = (len(itens) + 1) // 2
        espaco = 50
        largura = (UTIL - espaco) // 2
        f = fonte(21)
        for linha in range(metade):
            self.caber(44)
            for coluna, indice in enumerate((linha, linha + metade)):
                if indice >= len(itens):
                    continue
                classe, v = itens[indice]
                x = MARGEM + coluna * (largura + espaco)
                valor = pct(v)
                self.d.text((x, self.y), nome_classe(classe), font=f, fill=TINTA)
                self.d.text((x + largura - self.d.textlength(valor, font=f), self.y), valor, font=f, fill=TINTA)
                topo = self.y + 29
                self.d.rounded_rectangle((x, topo, x + largura, topo + 7), 3, fill=FUNDO_BARRA)
                if v > 0:
                    self.d.rounded_rectangle((x, topo, x + max(7, round(largura * v)), topo + 7), 3, fill=VIOLETA)
            self.y += 44

    def finalizar(self) -> list[Image.Image]:
        total = len(self.paginas)
        for n, pagina in enumerate(self.paginas, 1):
            d = ImageDraw.Draw(pagina)
            y = ALTURA - MARGEM + 10
            d.line((MARGEM, y - 14, LARGURA - MARGEM, y - 14), fill=LINHA, width=2)
            d.text((MARGEM, y), self.rodape, font=fonte(18), fill=SUAVE)
            marca = f"Página {n} de {total}"
            d.text((LARGURA - MARGEM - d.textlength(marca, font=fonte(18)), y), marca, font=fonte(18), fill=SUAVE)
        return self.paginas


def desenhar_paginas(exame: dict, fotos: list[Path], emitido_por: str) -> list[Image.Image]:
    """`exame` é o que Repositorio.publico devolve (paciente com CPF já mascarado)."""
    agora = datetime.now()
    doc = _Documento(f"Exame {exame['id']} · emitido em {agora:%d/%m/%Y %H:%M} por {emitido_por}")

    # Cabeçalho
    doc.d.rectangle((0, 0, LARGURA, 18), fill=VIOLETA)
    doc.y = MARGEM - 20
    doc.texto("Laudo de dermatoscopia", 46, True)
    doc.texto("Dermatoscópio de baixo custo com triagem por IA · protótipo acadêmico (TCC)", 22, cor=SUAVE)

    paciente = exame.get("paciente") or {}
    doc.secao("Paciente")
    doc.campos([
        ("Nome", paciente.get("nome", "Sem paciente vinculado")),
        ("CPF", paciente.get("cpf", "–")),
        ("Nascimento", f"{data_br(paciente.get('nascimento'))} ({paciente['idade']} anos)" if paciente else "–"),
    ], colunas=3)

    medico = exame.get("medico") or {}
    doc.secao("Exame")
    doc.campos([
        ("Data", data_br(exame["criada_em"])),
        ("Local da lesão", exame.get("local_lesao") or "Não informado"),
        ("Médico responsável", medico.get("nome", "Não informado")),
        ("CRM", medico.get("crm", "–")),
    ])

    doc.secao("Imagens capturadas")
    doc.fotos(fotos)

    doc.secao("Resultado da IA")
    r = exame.get("resultado")
    if r:
        doc.texto(nome_classe(r["classe"]), 40, True, cor=VIOLETA)
        doc.texto(f"Confiança do modelo: {pct(r['confianca'])}", 24, cor=SUAVE)
        if r.get("subtipo"):
            extra = f" ({pct(r['subtipo_confianca'])})" if r.get("subtipo_confianca") is not None else ""
            doc.texto(f"Subtipo mais provável: {nome_classe(r['subtipo'])}{extra}", 26)
        doc.y += 10
        doc.barras(r.get("subtipo_probabilidades") or r.get("probabilidades") or {})
    else:
        doc.texto(exame.get("mensagem") or "Este exame ainda não tem resultado da IA.", cor=SUAVE)

    doc.secao("Parecer do médico")
    if exame.get("parecer"):
        doc.texto(PARECERES.get(exame["parecer"], exame["parecer"]), 30, True)
        if exame.get("parecer_texto"):
            doc.texto(exame["parecer_texto"], 26)
        if exame.get("parecer_em"):
            doc.texto(f"Registrado em {data_br(exame['parecer_em'])}", 20, cor=SUAVE)
    else:
        doc.texto("Ainda sem parecer registrado.", cor=SUAVE)

    # Assinatura
    doc.caber(150)
    doc.y += 70
    centro = LARGURA // 2
    doc.d.line((centro - 300, doc.y, centro + 300, doc.y), fill=TINTA, width=2)
    doc.y += 10
    assinatura = medico.get("nome", "Médico responsável") + (f" · CRM {medico['crm']}" if medico else "")
    f = fonte(22)
    doc.d.text((centro - doc.d.textlength(assinatura, font=f) / 2, doc.y), assinatura, font=f, fill=TINTA)
    doc.y += 50

    doc.texto(RESSALVA, 19, cor=SUAVE)

    return doc.finalizar()


def gerar_pdf(exame: dict, fotos: list[Path], emitido_por: str) -> bytes:
    paginas = desenhar_paginas(exame, fotos, emitido_por)
    medico = exame.get("medico") or {}
    saida = io.BytesIO()
    paginas[0].save(
        saida, "PDF", resolution=DPI, save_all=True, append_images=paginas[1:], quality=92,
        title=f"Laudo {exame['id']}", author=medico.get("nome", "Dermatoscópio"),
    )
    return saida.getvalue()
