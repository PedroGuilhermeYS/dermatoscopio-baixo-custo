"""Carrega e executa a IA de ia/modelo.py, uma análise por vez."""

import logging
import threading
from pathlib import Path

from ia.contrato import IANaoInstalada, Resultado

log = logging.getLogger("derma.ia")

CARREGANDO = "carregando"
PRONTA = "pronta"
NAO_INSTALADA = "nao_instalada"
FALHOU = "erro"


def _modelo_padrao():
    from ia.modelo import Modelo

    return Modelo()


class Analise:
    def __init__(self, criar_modelo=_modelo_padrao):
        self._criar_modelo = criar_modelo
        self._modelo = None
        self._trava = threading.Lock()
        self.estado = CARREGANDO
        self.mensagem = ""

    def carregar(self) -> None:
        with self._trava:
            try:
                modelo = self._criar_modelo()
                modelo.carregar()
            except IANaoInstalada as aviso:
                self.estado, self.mensagem = NAO_INSTALADA, str(aviso)
                log.warning("IA não instalada: %s", aviso)
            except Exception as erro:
                self.estado, self.mensagem = FALHOU, f"{type(erro).__name__}: {erro}"
                log.exception("A IA não carregou")
            else:
                self._modelo = modelo
                self.estado, self.mensagem = PRONTA, ""
                log.info("IA carregada")

    def executar(self, imagens: list[Path]) -> dict:
        # Se a IA ainda está carregando, a trava segura a análise até terminar.
        with self._trava:
            if self.estado == FALHOU:
                raise RuntimeError(f"A IA não carregou ({self.mensagem})")
            if self._modelo is None:
                raise IANaoInstalada(self.mensagem or "A IA ainda não foi instalada.")
            resultado = self._modelo.analisar(imagens)
        if not isinstance(resultado, Resultado):
            raise TypeError("Modelo.analisar precisa devolver um Resultado (ia/contrato.py)")
        return resultado.para_dict()
