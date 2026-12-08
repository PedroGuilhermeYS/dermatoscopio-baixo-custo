"""Configuração do servidor. Tudo pode ser mudado por variável de ambiente."""

import os
from dataclasses import dataclass, field
from pathlib import Path

PASTA_SERVIDOR = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    porta: int = 8000
    porta_descoberta: int = 50505
    total_quadros: int = 5
    intervalo_s: float = 2.0
    # Sem nenhum quadro de vídeo por este tempo, a captura é marcada como incompleta.
    espera_video_s: float = 3.0
    pasta_dados: Path = field(default_factory=lambda: PASTA_SERVIDOR / "dados")
    # Médicos e pacientes fictícios na primeira vez que o banco é criado (para a demonstração).
    exemplos: bool = True

    @classmethod
    def do_ambiente(cls) -> "Config":
        c = cls()
        c.porta = int(os.environ.get("DERMA_PORTA", c.porta))
        c.porta_descoberta = int(os.environ.get("DERMA_PORTA_DESCOBERTA", c.porta_descoberta))
        c.total_quadros = int(os.environ.get("DERMA_QUADROS", c.total_quadros))
        c.intervalo_s = float(os.environ.get("DERMA_INTERVALO", c.intervalo_s))
        c.espera_video_s = float(os.environ.get("DERMA_ESPERA_VIDEO", c.espera_video_s))
        c.exemplos = os.environ.get("DERMA_EXEMPLOS", "1") != "0"
        if os.environ.get("DERMA_DADOS"):
            c.pasta_dados = Path(os.environ["DERMA_DADOS"])
        if not 1 <= c.total_quadros <= 20:
            raise ValueError("DERMA_QUADROS deve ficar entre 1 e 20")
        if not 0.5 <= c.intervalo_s <= 60:
            raise ValueError("DERMA_INTERVALO deve ficar entre 0.5 e 60 segundos")
        return c
