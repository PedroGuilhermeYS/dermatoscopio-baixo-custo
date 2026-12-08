"""Endereço do servidor na rede local, busca automática e vídeo por UDP do ESP32."""

import logging
import socket
import struct
import threading
from collections.abc import Callable

log = logging.getLogger("derma.rede")

PERGUNTA = b"DERMATOSCOPIO?"
RESPOSTA = "DERMATOSCOPIO-SERVIDOR {porta}"

# Vídeo por UDP: cada quadro JPEG vai em pedaços de até 1400 bytes, cada um com
# este cabeçalho (ordem de rede): "DV", versão 1, reservado, nº do quadro,
# nº do pedaço, total de pedaços. Detalhes em docs/ARQUITETURA.md.
CABECALHO_VIDEO = struct.Struct("!2sBBIHH")
MAGICA_VIDEO = b"DV"
MAX_PEDACOS = 1600  # ~2,2 MB: acima disso não é um quadro de vídeo


def _ja_passou(quadro: int, referencia: int) -> bool:
    """Verdadeiro se o quadro é o mesmo ou até 1000 antes da referência.

    Um salto maior (o ESP32 reiniciou e recomeçou a contagem) vale como novo.
    """
    return (referencia - quadro) & 0xFFFFFFFF < 1000


class MontadorVideo:
    """Junta os pedaços UDP de cada quadro.

    Quadro com pedaço perdido é descartado: o próximo chega logo em seguida, e
    mostrar um quadro velho ou pela metade seria pior.
    """

    MAX_PENDENTES = 4

    def __init__(self):
        self._pendentes: dict[tuple[str, int], list] = {}  # (ip, quadro) -> [faltam, pedaços]
        self._ultimo: dict[str, int] = {}  # último quadro entregue de cada ip

    def receber(self, origem: str, pacote: bytes) -> bytes | None:
        """Guarda um pedaço; devolve o JPEG quando o quadro fica completo."""
        if len(pacote) <= CABECALHO_VIDEO.size:
            return None
        magica, versao, _, quadro, indice, total = CABECALHO_VIDEO.unpack_from(pacote)
        if magica != MAGICA_VIDEO or versao != 1 or not 0 < total <= MAX_PEDACOS or indice >= total:
            return None
        ultimo = self._ultimo.get(origem)
        if ultimo is not None and _ja_passou(quadro, ultimo):
            return None  # chegou atrasado: já foi mostrado um quadro mais novo

        chave = (origem, quadro)
        pendente = self._pendentes.get(chave)
        if pendente is None:
            if len(self._pendentes) >= self.MAX_PENDENTES:
                del self._pendentes[next(iter(self._pendentes))]  # o mais antigo
            pendente = self._pendentes[chave] = [total, [None] * total]
        faltam, pedacos = pendente
        if len(pedacos) != total or pedacos[indice] is not None:
            return None
        pedacos[indice] = pacote[CABECALHO_VIDEO.size:]
        pendente[0] = faltam - 1
        if pendente[0] > 0:
            return None

        del self._pendentes[chave]
        self._ultimo[origem] = quadro
        for velha in [k for k in self._pendentes if k[0] == origem and _ja_passou(k[1], quadro)]:
            del self._pendentes[velha]
        return b"".join(pedacos)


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
    """Responde aos broadcasts UDP do ESP32 informando a porta do servidor e,
    na mesma porta, recebe o vídeo por UDP.

    `ao_receber_video(ip, jpeg)` é chamado nesta thread, a cada quadro completo.
    """

    def __init__(self, porta_udp: int, porta_http: int,
                 ao_receber_video: Callable[[str, bytes], None] | None = None):
        self._porta_udp = porta_udp
        self._resposta = RESPOSTA.format(porta=porta_http).encode()
        self._ao_receber_video = ao_receber_video
        self._montador = MontadorVideo()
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
        try:
            # Os pedaços de um quadro chegam de uma vez: fila grande evita perdê-los.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass
        s.settimeout(0.5)
        self._socket = s
        self._thread = threading.Thread(target=self._atender, name="descoberta", daemon=True)
        self._thread.start()

    def _atender(self) -> None:
        while not self._parar.is_set():
            try:
                dados, origem = self._socket.recvfrom(2048)
                if dados.startswith(MAGICA_VIDEO):
                    if self._ao_receber_video is not None:
                        jpeg = self._montador.receber(origem[0], dados)
                        if jpeg is not None:
                            self._ao_receber_video(origem[0], jpeg)
                elif dados.strip() == PERGUNTA:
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
