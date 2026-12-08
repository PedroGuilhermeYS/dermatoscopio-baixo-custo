"""Liga o dermatoscópio (ESP32), os navegadores e a análise."""

import asyncio
import io
import json
import logging
import time
from collections import deque

from fastapi import WebSocket
from PIL import Image

from app import sessoes as s
from app.analise import Analise
from app.config import Config
from ia.contrato import IANaoInstalada

log = logging.getLogger("derma.central")

QUADRO_VIDEO_MAX = 2 * 1024 * 1024


class ErroCaptura(Exception):
    def __init__(self, codigo: int, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


class Visualizador:
    """Um navegador aberto. Guarda só o quadro mais novo: se o celular for lento,
    ele perde quadros em vez de acumular atraso."""

    def __init__(self, ws: WebSocket):
        self._ws = ws
        self._quadro: bytes | None = None
        self._eventos: deque[str] = deque(maxlen=50)
        self._sinal = asyncio.Event()

    def mandar_quadro(self, jpeg: bytes) -> None:
        self._quadro = jpeg
        self._sinal.set()

    def mandar_evento(self, texto: str) -> None:
        self._eventos.append(texto)
        self._sinal.set()

    async def transmitir(self) -> None:
        while True:
            await self._sinal.wait()
            self._sinal.clear()
            while self._eventos:
                await self._ws.send_text(self._eventos.popleft())
            quadro, self._quadro = self._quadro, None
            if quadro is not None:
                await self._ws.send_bytes(quadro)


def _validar_jpeg(dados: bytes) -> tuple[int, int]:
    """Confere se é mesmo um JPEG inteiro e devolve largura e altura."""
    with Image.open(io.BytesIO(dados), formats=["JPEG"]) as imagem:
        imagem.load()
        return imagem.size


class Central:
    def __init__(self, config: Config, repositorio: s.Repositorio, analise: Analise):
        self.config = config
        self.repositorio = repositorio
        self.analise = analise
        self.visualizadores: set[Visualizador] = set()
        self._ws_dispositivo: WebSocket | None = None
        self._info: dict = {}
        self._id_ativa: str | None = None
        self._captura: asyncio.Task | None = None
        self._esperas: list[asyncio.Future] = []  # quem aguarda o próximo quadro do vídeo
        self._tarefas: set[asyncio.Task] = set()
        self._ultima_confirmacao_udp = 0.0

    # ---------------------------------------------------------------- estado
    def estado(self) -> dict:
        ativa = self.repositorio.obter(self._id_ativa) if self._id_ativa else None
        return {
            "dispositivo": {"conectado": self._ws_dispositivo is not None, **self._info},
            "captura": {
                "total": self.config.total_quadros,
                "intervalo_s": self.config.intervalo_s,
                "ativa": self.repositorio.publico(ativa) if ativa else None,
            },
            "ia": {"estado": self.analise.estado, "mensagem": self.analise.mensagem},
        }

    def avisar(self, tipo: str, **dados) -> None:
        texto = json.dumps({"tipo": tipo, **dados}, ensure_ascii=False)
        for v in self.visualizadores:
            v.mandar_evento(texto)

    def avisar_estado(self) -> None:
        self.avisar("estado", estado=self.estado())

    def avisar_sessao(self, sessao: s.Sessao) -> None:
        self.avisar("sessao", sessao=self.repositorio.publico(sessao))

    def _em_segundo_plano(self, corrotina) -> asyncio.Task:
        tarefa = asyncio.create_task(corrotina)
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefas.discard)
        return tarefa

    async def encerrar(self) -> None:
        for tarefa in list(self._tarefas):
            tarefa.cancel()
        await asyncio.gather(*self._tarefas, return_exceptions=True)

    # ----------------------------------------------------------- dispositivo
    async def conectar_dispositivo(self, ws: WebSocket) -> None:
        anterior, self._ws_dispositivo = self._ws_dispositivo, ws
        self._info = {"ip": ws.client.host if ws.client else None, "video": "websocket"}
        self._ultima_confirmacao_udp = 0.0
        if anterior is not None:
            try:
                await anterior.close(code=1012)
            except RuntimeError:
                pass  # já estava fechada
        log.info("Dermatoscópio conectado: %s", self._info["ip"])
        self.avisar_estado()

    def desconectar_dispositivo(self, ws: WebSocket) -> None:
        if self._ws_dispositivo is not ws:
            return  # uma conexão mais nova já tomou o lugar
        self._ws_dispositivo = None
        self._info = {}
        log.info("Dermatoscópio desconectado")
        if self._id_ativa is not None:
            self._encerrar_incompleta("A conexão com o dermatoscópio caiu durante a captura.")
        self.avisar_estado()

    def receber_video(self, jpeg: bytes) -> None:
        if len(jpeg) > QUADRO_VIDEO_MAX or not jpeg.startswith(b"\xff\xd8"):
            return
        # Primeiro os navegadores, sem esperar nada: o vídeo não depende da captura.
        for v in self.visualizadores:
            v.mandar_quadro(jpeg)
        # Depois entrega o quadro à captura, se ela estiver esperando um.
        esperas, self._esperas = self._esperas, []
        for espera in esperas:
            if not espera.done():
                espera.set_result(jpeg)

    def receber_video_ws(self, jpeg: bytes) -> None:
        """Quadro que chegou pelo WebSocket (sem UDP, ou firmware antigo)."""
        if self._info.get("video") != "websocket":
            self._info["video"] = "websocket"
            self.avisar_estado()
        self.receber_video(jpeg)

    def receber_video_udp(self, ip: str, jpeg: bytes) -> None:
        """Quadro que chegou por UDP. Só vale o do aparelho conectado ao WebSocket."""
        ws = self._ws_dispositivo
        if ws is None or ip != self._info.get("ip"):
            return
        self.receber_video(jpeg)
        if self._info.get("video") != "udp":
            self._info["video"] = "udp"
            log.info("Vídeo chegando por UDP")
            self.avisar_estado()
        # O ESP32 só continua no UDP enquanto receber esta confirmação.
        agora = time.monotonic()
        if agora - self._ultima_confirmacao_udp >= 1.0:
            self._ultima_confirmacao_udp = agora
            self._em_segundo_plano(self._confirmar_udp(ws))

    @staticmethod
    async def _confirmar_udp(ws: WebSocket) -> None:
        try:
            await ws.send_text('{"tipo":"video_udp"}')
        except Exception:
            pass  # a conexão caiu: o fim dela já é tratado em ws_dispositivo

    async def receber_texto(self, texto: str) -> None:
        try:
            msg = json.loads(texto)
            tipo = msg.get("tipo")
        except (ValueError, AttributeError):
            return
        if tipo == "ola":
            for campo in ("id", "firmware"):
                if isinstance(msg.get(campo), str):
                    self._info[campo] = msg[campo][:40]
            self.avisar_estado()
        elif tipo == "status":
            for campo in ("rssi", "fps", "memoria"):
                if isinstance(msg.get(campo), (int, float)):
                    self._info[campo] = msg[campo]
            self.avisar_estado()
        elif tipo == "botao":
            try:
                await self.iniciar_captura("botao")
            except ErroCaptura as erro:
                log.info("Botão ignorado: %s", erro.mensagem)

    # --------------------------------------------------------------- captura
    #  O ESP32 só transmite o vídeo. As fotos para a IA são quadros desse mesmo
    #  vídeo, separados aqui no servidor: o aparelho não faz trabalho dobrado.
    async def iniciar_captura(self, origem: str, paciente_id: int | None = None,
                              medico_id: int | None = None, local_lesao: str = "") -> s.Sessao:
        if self._ws_dispositivo is None:
            raise ErroCaptura(503, "O dermatoscópio não está conectado.")
        if self._id_ativa is not None:
            raise ErroCaptura(409, "Já existe uma captura em andamento.")

        sessao = self.repositorio.criar(
            self.config.total_quadros, self.config.intervalo_s, origem, paciente_id, medico_id, local_lesao
        )
        self._id_ativa = sessao.id
        self._captura = self._em_segundo_plano(self._capturar(sessao))
        self.avisar_sessao(sessao)
        return sessao

    async def _proximo_quadro(self, limite_s: float) -> bytes | None:
        """O próximo quadro de vídeo que chegar, ou None se o vídeo parar."""
        espera = asyncio.get_running_loop().create_future()
        self._esperas.append(espera)
        try:
            return await asyncio.wait_for(espera, limite_s)
        except asyncio.TimeoutError:
            return None
        finally:
            if espera in self._esperas:
                self._esperas.remove(espera)

    async def _separar_quadro(self) -> tuple[bytes, int, int] | None:
        """Pega um quadro novo e inteiro do vídeo; pula quadros corrompidos."""
        relogio = asyncio.get_running_loop()
        prazo = relogio.time() + self.config.espera_video_s
        while (restante := prazo - relogio.time()) > 0:
            jpeg = await self._proximo_quadro(restante)
            if jpeg is None:
                return None
            try:
                largura, altura = await asyncio.to_thread(_validar_jpeg, jpeg)
            except Exception:
                continue
            return jpeg, largura, altura
        return None

    async def _capturar(self, sessao: s.Sessao) -> None:
        relogio = asyncio.get_running_loop()
        inicio = relogio.time()
        for indice in range(1, sessao.total + 1):
            await asyncio.sleep(max(0.0, inicio + indice * sessao.intervalo_s - relogio.time()))
            separado = await self._separar_quadro()
            if separado is None:
                self._encerrar_incompleta(
                    f"O vídeo parou durante a captura ({len(sessao.quadros)} de {sessao.total} fotos)."
                )
                return
            jpeg, largura, altura = separado
            info = {"largura": largura, "altura": altura, "bytes": len(jpeg),
                    "decorrido_ms": round((relogio.time() - inicio) * 1000), "recebida_em": time.time()}
            self.repositorio.salvar_quadro(sessao, indice, jpeg, info)
            self.avisar_sessao(sessao)

        self._id_ativa = None
        self._captura = None
        self.iniciar_analise(sessao)

    def _encerrar_incompleta(self, mensagem: str) -> None:
        sessao = self.repositorio.obter(self._id_ativa)
        self._id_ativa = None
        if self._captura is not None and self._captura is not asyncio.current_task():
            self._captura.cancel()
        self._captura = None
        sessao.estado, sessao.mensagem = s.INCOMPLETA, mensagem
        self.repositorio.salvar(sessao)
        log.warning("Sessão %s incompleta: %s", sessao.id, mensagem)
        self.avisar_sessao(sessao)

    # --------------------------------------------------------------- análise
    def iniciar_analise(self, sessao: s.Sessao) -> None:
        sessao.estado, sessao.mensagem = s.ANALISANDO, ""
        self.repositorio.salvar(sessao)
        self.avisar_sessao(sessao)
        self._em_segundo_plano(self._analisar(sessao))

    async def _analisar(self, sessao: s.Sessao) -> None:
        try:
            resultado = await asyncio.to_thread(self.analise.executar, self.repositorio.caminhos_quadros(sessao))
        except IANaoInstalada as aviso:
            sessao.estado, sessao.mensagem = s.SEM_IA, str(aviso)
        except Exception as erro:
            log.exception("Falha na análise da sessão %s", sessao.id)
            sessao.estado, sessao.mensagem = s.ERRO, f"{type(erro).__name__}: {erro}"
        else:
            sessao.estado, sessao.resultado = s.CONCLUIDA, resultado
        self.repositorio.salvar(sessao)
        self.avisar_sessao(sessao)

    async def carregar_ia(self) -> None:
        await asyncio.to_thread(self.analise.carregar)
        self.avisar_estado()
