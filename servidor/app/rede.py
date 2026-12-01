"""Endereço do servidor na rede local e resposta à busca automática do ESP32."""

import logging
import socket
import threading

log = logging.getLogger("derma.rede")

PERGUNTA = b"DERMATOSCOPIO?"
RESPOSTA = "DERMATOSCOPIO-SERVIDOR {porta}"


def ip_local() -> str:
    """IP da placa de rede usada para sair à internet (a da rede de casa).

    Conectar um socket UDP não envia nenhum pacote; só faz o sistema escolher a
    rota, o que evita pegar o IP de VPN ou de placa virtual.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class Descoberta:
    """Responde aos broadcasts UDP do ESP32 informando a porta do servidor."""

    def __init__(self, porta_udp: int, porta_http: int):
        self._porta_udp = porta_udp
        self._resposta = RESPOSTA.format(porta=porta_http).encode()
        self._socket: socket.socket | None = None
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("0.0.0.0", self._porta_udp))
        except OSError as erro:
            s.close()
            log.warning("Busca automática desligada (porta UDP %s): %s", self._porta_udp, erro)
            return
        s.settimeout(0.5)
        self._socket = s
        self._thread = threading.Thread(target=self._atender, name="descoberta", daemon=True)
        self._thread.start()

    def _atender(self) -> None:
        while not self._parar.is_set():
            try:
                dados, origem = self._socket.recvfrom(64)
                if dados.strip() == PERGUNTA:
                    self._socket.sendto(self._resposta, origem)
            except TimeoutError:
                continue
            except OSError:
                # No Windows, responder a quem já fechou a porta gera erro aqui.
                if self._parar.is_set():
                    return

    def encerrar(self) -> None:
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._socket:
            self._socket.close()
