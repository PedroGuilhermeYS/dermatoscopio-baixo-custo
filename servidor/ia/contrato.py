"""O que a IA precisa devolver para o servidor. Não é preciso editar este arquivo."""

import math
from dataclasses import asdict, dataclass, field


class IANaoInstalada(Exception):
    """A IA ainda não foi colocada em ia/modelo.py."""


def _probabilidade(valor, nome: str) -> float:
    valor = float(valor)
    if not math.isfinite(valor) or not 0.0 <= valor <= 1.0:
        raise ValueError(f"{nome} deve ficar entre 0 e 1 (veio {valor})")
    return valor


@dataclass
class Resultado:
    """Resultado das 5 fotos juntas. Confianças e probabilidades vão de 0 a 1."""

    classe: str
    confianca: float
    probabilidades: dict[str, float] = field(default_factory=dict)
    subtipo: str | None = None
    subtipo_confianca: float | None = None
    subtipo_probabilidades: dict[str, float] = field(default_factory=dict)
    # Opcional: resultado de cada foto, ex. [{"classe": "benigno", "confianca": 0.9}, ...]
    por_quadro: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.classe = str(self.classe).strip()
        if not self.classe:
            raise ValueError("classe não pode ser vazia")
        self.confianca = _probabilidade(self.confianca, "confianca")
        self.probabilidades = {
            str(k): _probabilidade(v, f"probabilidade de {k}") for k, v in self.probabilidades.items()
        }
        if self.subtipo is not None:
            self.subtipo = str(self.subtipo)
        if self.subtipo_confianca is not None:
            self.subtipo_confianca = _probabilidade(self.subtipo_confianca, "subtipo_confianca")
        self.subtipo_probabilidades = {
            str(k): _probabilidade(v, f"probabilidade de {k}") for k, v in self.subtipo_probabilidades.items()
        }
        self.por_quadro = [
            {"classe": str(q["classe"]), "confianca": _probabilidade(q["confianca"], "confianca do quadro")}
            for q in self.por_quadro
        ]

    def para_dict(self) -> dict:
        return asdict(self)


def media(lista: list[dict[str, float]]) -> dict[str, float]:
    """Média das probabilidades de várias fotos: [{"a": .9}, {"a": .7}] -> {"a": .8}"""
    if not lista:
        raise ValueError("lista vazia")
    classes = {c for item in lista for c in item}
    return {c: sum(float(item.get(c, 0.0)) for item in lista) / len(lista) for c in sorted(classes)}
