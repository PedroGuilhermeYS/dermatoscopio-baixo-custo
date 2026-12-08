"""Exames (sessões de captura): as 5 fotos ficam em dados/exames/<id>/, o resto no banco."""

import json
import logging
import secrets
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.banco import Banco
from app.cadastro import MEDICO, PACIENTE, Cadastro

log = logging.getLogger("derma.sessoes")

# Estados possíveis de uma sessão
CAPTURANDO = "capturando"  # o servidor ainda está separando quadros do vídeo
INCOMPLETA = "incompleta"  # faltaram fotos
ANALISANDO = "analisando"  # a IA está trabalhando
SEM_IA = "sem_ia"          # fotos salvas, mas a IA ainda não foi instalada
ERRO = "erro"              # a IA falhou
CONCLUIDA = "concluida"    # há resultado

EM_ANDAMENTO = (CAPTURANDO, ANALISANDO)

# Parecer do médico sobre o resultado da IA
PARECERES = ("concorda", "discorda", "inconclusivo")

_COLUNAS = (
    "id", "criada_em", "total", "intervalo_s", "origem", "estado", "mensagem", "quadros", "resultado",
    "paciente_id", "medico_id", "local_lesao", "parecer", "parecer_texto", "parecer_em",
)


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
    paciente_id: int | None = None
    medico_id: int | None = None
    local_lesao: str = ""
    parecer: str | None = None
    parecer_texto: str = ""
    parecer_em: str | None = None

    @property
    def completa(self) -> bool:
        return len(self.quadros) == self.total

    @property
    def em_andamento(self) -> bool:
        return self.estado in EM_ANDAMENTO

    def _linha(self) -> tuple:
        valores = {c: getattr(self, c) for c in _COLUNAS}
        valores["quadros"] = json.dumps(self.quadros, ensure_ascii=False)
        valores["resultado"] = json.dumps(self.resultado, ensure_ascii=False) if self.resultado is not None else None
        return tuple(valores[c] for c in _COLUNAS)

    @classmethod
    def _da_linha(cls, linha) -> "Sessao":
        d = dict(linha)
        d["quadros"] = {int(n): info for n, info in json.loads(d["quadros"]).items()}
        d["resultado"] = json.loads(d["resultado"]) if d["resultado"] else None
        return cls(**d)


class Repositorio:
    def __init__(self, pasta_dados: Path, banco: Banco, cadastro: Cadastro):
        self._pasta = pasta_dados / "exames"
        self._pasta.mkdir(parents=True, exist_ok=True)
        self.banco = banco
        self.cadastro = cadastro
        self._sessoes: dict[str, Sessao] = {}
        self._carregar()

    def _carregar(self) -> None:
        for linha in self.banco.todos(f"SELECT {', '.join(_COLUNAS)} FROM exames"):
            sessao = Sessao._da_linha(linha)
            # O servidor foi desligado no meio do trabalho.
            if sessao.estado == CAPTURANDO:
                sessao.estado, sessao.mensagem = INCOMPLETA, "O servidor foi reiniciado durante a captura."
                self.salvar(sessao)
            elif sessao.estado == ANALISANDO:
                sessao.estado, sessao.mensagem = ERRO, "O servidor foi reiniciado durante a análise."
                self.salvar(sessao)
            self._sessoes[sessao.id] = sessao

    def criar(self, total: int, intervalo_s: float, origem: str, paciente_id: int | None = None,
              medico_id: int | None = None, local_lesao: str = "") -> Sessao:
        agora = datetime.now()
        sessao = Sessao(
            id=f"{agora:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}",
            criada_em=agora.isoformat(timespec="seconds"),
            total=total,
            intervalo_s=intervalo_s,
            origem=origem,
            paciente_id=paciente_id,
            medico_id=medico_id,
            local_lesao=local_lesao,
        )
        (self._pasta / sessao.id).mkdir()
        self.salvar(sessao)
        self._sessoes[sessao.id] = sessao
        return sessao

    def obter(self, id_sessao: str) -> Sessao | None:
        return self._sessoes.get(id_sessao)

    def listar(self, limite: int | None = 30, paciente_id: int | None = None,
               medico_id: int | None = None, sem_paciente: bool = False) -> list[Sessao]:
        lista = [
            s for s in self._sessoes.values()
            if (paciente_id is None or s.paciente_id == paciente_id)
            and (medico_id is None or s.medico_id == medico_id)
            and (not sem_paciente or s.paciente_id is None)
        ]
        lista.sort(key=lambda s: s.id, reverse=True)
        return lista[:limite] if limite else lista

    def caminho_quadro(self, sessao: Sessao, indice: int) -> Path:
        return self._pasta / sessao.id / f"quadro_{indice}.jpg"

    def caminhos_quadros(self, sessao: Sessao) -> list[Path]:
        return [self.caminho_quadro(sessao, n) for n in sorted(sessao.quadros)]

    def salvar_quadro(self, sessao: Sessao, indice: int, jpeg: bytes, info: dict) -> None:
        self.caminho_quadro(sessao, indice).write_bytes(jpeg)
        sessao.quadros[indice] = info
        self.salvar(sessao)

    def salvar(self, sessao: Sessao) -> None:
        marcas = ", ".join("?" * len(_COLUNAS))
        self.banco.executar(f"INSERT OR REPLACE INTO exames ({', '.join(_COLUNAS)}) VALUES ({marcas})", sessao._linha())

    def esquecer(self, sessoes: list[Sessao]) -> None:
        """Tira da memória e apaga as fotos de exames que já saíram do banco."""
        for sessao in sessoes:
            self._sessoes.pop(sessao.id, None)
            shutil.rmtree(self._pasta / sessao.id, ignore_errors=True)

    def excluir(self, sessao: Sessao) -> None:
        self.banco.executar("DELETE FROM exames WHERE id = ?", (sessao.id,))
        self.esquecer([sessao])

    def publico(self, sessao: Sessao) -> dict:
        d = {c: getattr(sessao, c) for c in _COLUNAS}
        d["quadros"] = [
            {"indice": n, "url": f"/api/sessoes/{sessao.id}/quadros/{n}", **info}
            for n, info in sorted(sessao.quadros.items())
        ]
        d["paciente"] = self.cadastro.resumo(PACIENTE, sessao.paciente_id)
        d["medico"] = self.cadastro.resumo(MEDICO, sessao.medico_id)
        return d
