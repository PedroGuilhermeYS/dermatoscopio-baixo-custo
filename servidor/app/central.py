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
        self._vigia: asyncio.Task | None = None
        self._tarefas: set[asyncio.Task] = set()

    # ---------------------------------------------------------------- estado
    def estado(self) -> dict:
        ativa = self.repositorio.obter(self._id_ativa) if self._id_ativa else None
        return {
            "dispositivo": {"conectado": self._ws_dispositivo is not None, **self._info},
            "captura": {
                "total": self.config.total_quadros,
                "intervalo_s": self.config.intervalo_s,
                "ativa": ativa.publico() if ativa else None,
            },
            "ia": {"estado": self.analise.estado, "mensagem": self.analise.mensagem},
        }

    def avisar(self, tipo: str, **dados) -> None:
        texto = json.dumps({"tipo": tipo, **dados}, ensure_ascii=False)
        for v in self.visualizadores:
            v.mandar_evento(texto)

    def avisar_estado(self) -> None:
        self.avisar("estado", estado=self.estado())

    def _avisar_sessao(self, sessao: s.Sessao) -> None:
        self.avisar("sessao", sessao=sessao.publico())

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
        self._info = {"ip": ws.client.host if ws.client else None}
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
        self.avisar_estado()

    def receber_video(self, jpeg: bytes) -> None:
        if len(jpeg) > QUADRO_VIDEO_MAX or not jpeg.startswith(b"\xff\xd8"):
            return
        for v in self.visualizadores:
            v.mandar_quadro(jpeg)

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
        elif tipo == "captura_falhou" and self._id_ativa and msg.get("sessao") == self._id_ativa:
            self._encerrar_incompleta(f"O dermatoscópio não conseguiu tirar a foto: {msg.get('motivo', '')}")

    # --------------------------------------------------------------- captura
    async def iniciar_captura(self, origem: str) -> s.Sessao:
        if self._ws_dispositivo is None:
            raise ErroCaptura(503, "O dermatoscópio não está conectado.")
        if self._id_ativa is not None:
            raise ErroCaptura(409, "Já existe uma captura em andamento.")

        total, intervalo = self.config.total_quadros, self.config.intervalo_s
        sessao = self.repositorio.criar(total, intervalo, origem)
        self._id_ativa = sessao.id
        try:
            await self._ws_dispositivo.send_text(f"CAPTURAR {sessao.id} {total} {int(intervalo * 1000)}")
        except Exception:
            self._encerrar_incompleta("A conexão com o dermatoscópio caiu.")
            raise ErroCaptura(503, "A conexão com o dermatoscópio caiu.") from None
        self._vigia = self._em_segundo_plano(self._vigiar(sessao.id, total * intervalo + self.config.margem_s))
        self._avisar_sessao(sessao)
        return sessao

    async def _vigiar(self, id_sessao: str, prazo: float) -> None:
        await asyncio.sleep(prazo)
        if self._id_ativa == id_sessao:
            sessao = self.repositorio.obter(id_sessao)
            self._encerrar_incompleta(f"Chegaram {len(sessao.quadros)} de {sessao.total} fotos.")

    def _encerrar_incompleta(self, mensagem: str) -> None:
        sessao = self.repositorio.obter(self._id_ativa)
        self._id_ativa = None
        if self._vigia is not None and self._vigia is not asyncio.current_task():
            self._vigia.cancel()
        self._vigia = None
        sessao.estado, sessao.mensagem = s.INCOMPLETA, mensagem
        self.repositorio.salvar(sessao)
        log.warning("Sessão %s incompleta: %s", sessao.id, mensagem)
        self._avisar_sessao(sessao)

    async def receber_foto(self, id_sessao: str, indice: int, jpeg: bytes, decorrido_ms: int | None) -> None:
        sessao = self.repositorio.obter(id_sessao)
        if sessao is None:
            raise ErroCaptura(404, "Sessão não encontrada.")
        if not 1 <= indice <= sessao.total:
            raise ErroCaptura(400, "Número da foto fora do esperado.")
        if indice in sessao.quadros:
            return  # o ESP32 repetiu o envio porque não viu a confirmação
        try:
            largura, altura = await asyncio.to_thread(_validar_jpeg, jpeg)
        except Exception:
            raise ErroCaptura(422, "A foto chegou corrompida.") from None
        # A validação cedeu a vez: confere de novo se a captura continua aberta.
        if sessao.estado != s.CAPTURANDO or self._id_ativa != id_sessao:
            raise ErroCaptura(409, "Esta captura já foi encerrada.")
        if indice in sessao.quadros:
            return

        info = {"largura": largura, "altura": altura, "bytes": len(jpeg),
                "decorrido_ms": decorrido_ms, "recebida_em": time.time()}
        self.repositorio.salvar_quadro(sessao, indice, jpeg, info)
        self._avisar_sessao(sessao)

        if sessao.completa:
            self._id_ativa = None
            if self._vigia is not None:
                self._vigia.cancel()
                self._vigia = None
            self.iniciar_analise(sessao)

    # --------------------------------------------------------------- análise
    def iniciar_analise(self, sessao: s.Sessao) -> None:
        sessao.estado, sessao.mensagem = s.ANALISANDO, ""
        self.repositorio.salvar(sessao)
        self._avisar_sessao(sessao)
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
        self._avisar_sessao(sessao)

    async def carregar_ia(self) -> None:
        await asyncio.to_thread(self.analise.carregar)
        self.avisar_estado()
