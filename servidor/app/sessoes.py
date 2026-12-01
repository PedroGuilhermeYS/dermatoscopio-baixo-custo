"""Sessões de captura: as 5 fotos e o resultado, guardados em pastas no disco."""

import json
import logging
import os
import re
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

log = logging.getLogger("derma.sessoes")

ID_VALIDO = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}")

# Estados possíveis de uma sessão
CAPTURANDO = "capturando"  # o ESP32 ainda está tirando ou enviando fotos
INCOMPLETA = "incompleta"  # faltaram fotos
ANALISANDO = "analisando"  # a IA está trabalhando
SEM_IA = "sem_ia"          # fotos salvas, mas a IA ainda não foi instalada
ERRO = "erro"              # a IA falhou
CONCLUIDA = "concluida"    # há resultado


@dataclass
class Sessao:
    id: str
    criada_em: str
    total: int
    intervalo_s: float
    origem: str
    estado: str = CAPTURANDO
    mensagem: str = ""
    quadros: dict[int, dict] = field(default_factory=dict)
    resultado: dict | None = None

    @property
    def completa(self) -> bool:
        return len(self.quadros) == self.total

    def publico(self) -> dict:
        d = asdict(self)
        d["quadros"] = [
            {"indice": n, "url": f"/api/sessoes/{self.id}/quadros/{n}", **info}
            for n, info in sorted(self.quadros.items())
        ]
        return d


class Repositorio:
    def __init__(self, pasta_dados: Path):
        self._pasta = pasta_dados / "sessoes"
        self._pasta.mkdir(parents=True, exist_ok=True)
        self._sessoes: dict[str, Sessao] = {}
        self._carregar()

    def _carregar(self) -> None:
        for arquivo in sorted(self._pasta.glob("*/sessao.json")):
            try:
                bruto = json.loads(arquivo.read_text(encoding="utf-8"))
                bruto["quadros"] = {int(n): info for n, info in bruto["quadros"].items()}
                sessao = Sessao(**bruto)
            except (ValueError, TypeError, KeyError, AttributeError) as erro:
                log.warning("Sessão ignorada (%s): %s", arquivo, erro)
                continue
            if sessao.id != arquivo.parent.name:
                log.warning("Sessão ignorada (%s): id não confere com a pasta", arquivo)
                continue
            # O servidor foi desligado no meio do trabalho.
            if sessao.estado == CAPTURANDO:
                sessao.estado, sessao.mensagem = INCOMPLETA, "O servidor foi reiniciado durante a captura."
            elif sessao.estado == ANALISANDO:
                sessao.estado, sessao.mensagem = ERRO, "O servidor foi reiniciado durante a análise."
            self._sessoes[sessao.id] = sessao

    def criar(self, total: int, intervalo_s: float, origem: str) -> Sessao:
        agora = datetime.now()
        sessao = Sessao(
            id=f"{agora:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}",
            criada_em=agora.isoformat(timespec="seconds"),
            total=total,
            intervalo_s=intervalo_s,
            origem=origem,
        )
        (self._pasta / sessao.id).mkdir()
        self._sessoes[sessao.id] = sessao
        self.salvar(sessao)
        return sessao

    def obter(self, id_sessao: str) -> Sessao | None:
        return self._sessoes.get(id_sessao)

    def listar(self, limite: int = 30) -> list[Sessao]:
        return sorted(self._sessoes.values(), key=lambda s: s.id, reverse=True)[:limite]

    def caminho_quadro(self, sessao: Sessao, indice: int) -> Path:
        return self._pasta / sessao.id / f"quadro_{indice}.jpg"

    def caminhos_quadros(self, sessao: Sessao) -> list[Path]:
        return [self.caminho_quadro(sessao, n) for n in sorted(sessao.quadros)]

    def salvar_quadro(self, sessao: Sessao, indice: int, jpeg: bytes, info: dict) -> None:
        self.caminho_quadro(sessao, indice).write_bytes(jpeg)
        sessao.quadros[indice] = info
        self.salvar(sessao)

    def salvar(self, sessao: Sessao) -> None:
        destino = self._pasta / sessao.id / "sessao.json"
        temporario = destino.with_suffix(".tmp")
        temporario.write_text(json.dumps(asdict(sessao), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporario, destino)
