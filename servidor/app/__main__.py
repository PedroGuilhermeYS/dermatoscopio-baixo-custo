"""Liga o servidor:  python -m app"""

import logging

import segno
import uvicorn

from app.config import Config
from app.main import criar_app
from app.rede import ip_local


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    config = Config.do_ambiente()
    url = f"http://{ip_local()}:{config.porta}"

    print("\n  DERMATOSCÓPIO - servidor local")
    print(f"  Neste computador:          http://localhost:{config.porta}")
    print(f"  Celular na mesma rede:     {url}\n")
    try:
        segno.make(url, error="l").terminal(compact=True)
    except Exception:
        pass  # terminal sem suporte aos caracteres do QR Code
    print("\n  Para desligar: Ctrl+C\n")

    uvicorn.run(
        criar_app(config),
        host="0.0.0.0",
        port=config.porta,
        log_level="warning",
        ws_max_size=4 * 1024 * 1024,
        ws_per_message_deflate=False,  # JPEG já é comprimido
        timeout_graceful_shutdown=3,
    )


if __name__ == "__main__":
    main()
