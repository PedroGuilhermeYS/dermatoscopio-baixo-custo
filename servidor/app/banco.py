"""Banco de dados SQLite (servidor/dados/derma.db): médicos, pacientes, usuários e exames.

As fotos ficam em arquivos (dados/exames/<id>/); o banco guarda todo o resto.
O SQLite já vem com o Python: nada para instalar.
"""

import sqlite3
import threading
import unicodedata
from contextlib import contextmanager
from pathlib import Path

VERSAO = 1

ESQUEMA = """
CREATE TABLE medicos (
    id            INTEGER PRIMARY KEY,
    nome          TEXT NOT NULL,
    cpf           TEXT NOT NULL UNIQUE,
    nascimento    TEXT NOT NULL,
    crm           TEXT NOT NULL UNIQUE,
    criado_em     TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE pacientes (
    id            INTEGER PRIMARY KEY,
    nome          TEXT NOT NULL,
    cpf           TEXT NOT NULL UNIQUE,
    nascimento    TEXT NOT NULL,
    criado_em     TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE usuarios (
    id        INTEGER PRIMARY KEY,
    login     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nome      TEXT NOT NULL,
    senha     TEXT NOT NULL,
    medico_id INTEGER REFERENCES medicos(id) ON DELETE SET NULL
);

CREATE TABLE acessos (
    token      TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    expira_em  REAL NOT NULL
);

CREATE TABLE exames (
    id            TEXT PRIMARY KEY,
    criada_em     TEXT NOT NULL,
    total         INTEGER NOT NULL,
    intervalo_s   REAL NOT NULL,
    origem        TEXT NOT NULL,
    estado        TEXT NOT NULL,
    mensagem      TEXT NOT NULL DEFAULT '',
    quadros       TEXT NOT NULL DEFAULT '{}',
    resultado     TEXT,
    paciente_id   INTEGER REFERENCES pacientes(id) ON DELETE CASCADE,
    medico_id     INTEGER REFERENCES medicos(id) ON DELETE RESTRICT,
    local_lesao   TEXT NOT NULL DEFAULT '',
    parecer       TEXT,
    parecer_texto TEXT NOT NULL DEFAULT '',
    parecer_em    TEXT
);
CREATE INDEX exames_paciente ON exames(paciente_id);
CREATE INDEX exames_medico ON exames(medico_id);
"""


def sem_acento(texto: str | None) -> str | None:
    """'José Ávila' -> 'jose avila': a busca acha o nome com ou sem acento."""
    if texto is None:
        return None
    decomposto = unicodedata.normalize("NFD", str(texto))
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn").lower()


class Banco:
    def __init__(self, arquivo: Path):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        # Uma conexão para o servidor todo, protegida por uma trava: o volume é pequeno.
        self._con = sqlite3.connect(arquivo, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA foreign_keys = ON")
        self._con.execute("PRAGMA journal_mode = WAL")
        self._con.create_function("sem_acento", 1, sem_acento, deterministic=True)
        self._trava = threading.RLock()

        versao = self._con.execute("PRAGMA user_version").fetchone()[0]
        self.criado_agora = versao == 0
        if versao == 0:
            self._con.executescript(f"BEGIN;\n{ESQUEMA}\nPRAGMA user_version = {VERSAO};\nCOMMIT;")
        elif versao > VERSAO:
            raise RuntimeError(f"O banco {arquivo} é de uma versão mais nova do servidor.")

    @contextmanager
    def transacao(self):
        """Tudo dentro do bloco é gravado junto, ou nada é gravado."""
        with self._trava:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                yield self._con
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            self._con.execute("COMMIT")

    def um(self, sql: str, args=()) -> sqlite3.Row | None:
        with self._trava:
            return self._con.execute(sql, args).fetchone()

    def todos(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._trava:
            return self._con.execute(sql, args).fetchall()

    def executar(self, sql: str, args=()) -> sqlite3.Cursor:
        with self._trava:
            return self._con.execute(sql, args)

    def fechar(self) -> None:
        with self._trava:
            self._con.close()
