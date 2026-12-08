"""Baixa o modelo da IA (model.onnx, 111 MB) da Release do GitHub, se ainda não estiver aqui.

O arquivo passa do limite de 100 MB do GitHub para o repositório, por isso fica como
anexo da Release "pesos-v1". Os outros 3 arquivos (labels, preprocessing, thresholds)
já vêm no repositório.

Uso, na pasta servidor:  .venv\\Scripts\\python -m ia.baixar_pesos
O iniciar_servidor.bat já chama este script; se não houver internet, o servidor liga
sem a IA e avisa que falta o modelo.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

URL = "https://github.com/PedroGuilhermeYS/dermatoscopio-baixo-custo/releases/download/pesos-v1/model.onnx"
SHA256 = "4efcc07ec5aabb353ced66fdc57836108c8bae6669632a8b503f1fae90bc5fd6"
DESTINO = Path(__file__).resolve().parent / "pesos" / "model.onnx"


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def baixar() -> bool:
    if DESTINO.exists():
        return True
    print("Baixando o modelo da IA (111 MB, só na primeira vez)...")
    temporario = DESTINO.with_suffix(".onnx.parcial")
    try:
        with urllib.request.urlopen(URL, timeout=60) as resposta, temporario.open("wb") as saida:
            total = int(resposta.headers.get("Content-Length") or 0)
            feito = 0
            while bloco := resposta.read(1 << 20):
                saida.write(bloco)
                feito += len(bloco)
                if total:
                    print(f"\r  {feito * 100 // total:3d}%", end="", flush=True)
        print()
        if _sha256(temporario) != SHA256:
            raise ValueError("o arquivo baixado está corrompido (SHA-256 diferente)")
        temporario.replace(DESTINO)
        print("Modelo da IA instalado.")
        return True
    except Exception as erro:  # sem internet, GitHub fora do ar etc.
        temporario.unlink(missing_ok=True)
        print(f"\nNão foi possível baixar o modelo da IA: {erro}")
        print(f"Baixe à mão em {URL}")
        print(f"e salve em {DESTINO}")
        return False


if __name__ == "__main__":
    sys.exit(0 if baixar() else 1)
