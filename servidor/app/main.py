"""Rotas do servidor local do dermatoscópio."""

import asyncio
import io
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import segno
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app import sessoes as s
from app.analise import Analise
from app.central import Central, ErroCaptura, Visualizador
from app.config import PASTA_SERVIDOR, Config
from app.rede import Descoberta, ip_local

log = logging.getLogger("derma.main")
PASTA_WEB = PASTA_SERVIDOR / "web"


def _mesma_origem(cabecalhos) -> bool:
    """Falso quando o pedido parte de uma página de outro site aberta no navegador.

    Sem isso, qualquer site aberto em um aparelho da casa poderia assistir à câmera.
    """
    origem = cabecalhos.get("origin")
    return not origem or urlsplit(origem).netloc == cabecalhos.get("host")


def criar_app(config: Config | None = None, analise: Analise | None = None, descoberta: bool = True) -> FastAPI:
    config = config or Config.do_ambiente()
    central = Central(config, s.Repositorio(config.pasta_dados), analise or Analise())

    @asynccontextmanager
    async def ciclo(_: FastAPI):
        busca = Descoberta(config.porta_descoberta, config.porta) if descoberta else None
        if busca:
            busca.iniciar()
        carga = asyncio.create_task(central.carregar_ia())
        yield
        carga.cancel()
        if busca:
            busca.encerrar()
        await central.encerrar()

    app = FastAPI(title="Dermatoscópio de baixo custo", lifespan=ciclo)
    app.state.central = central

    @app.middleware("http")
    async def proteger(request: Request, proximo):
        if request.method not in ("GET", "HEAD") and not _mesma_origem(request.headers):
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
        resposta = await proximo(request)
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/api/sessoes/"):
            resposta.headers["Cache-Control"] = "no-cache"
        return resposta

    @app.exception_handler(ErroCaptura)
    async def erro_captura(_: Request, erro: ErroCaptura):
        return JSONResponse({"detail": erro.mensagem}, status_code=erro.codigo)

    def obter_sessao(id_sessao: str) -> s.Sessao:
        sessao = central.repositorio.obter(id_sessao)
        if sessao is None:
            raise HTTPException(404, "Sessão não encontrada.")
        return sessao

    # ------------------------------------------------------------------ API
    @app.get("/api/estado")
    async def estado():
        return {**central.estado(), "url": f"http://{ip_local()}:{config.porta}"}

    @app.get("/api/qr.svg")
    async def qr():
        saida = io.BytesIO()
        segno.make(f"http://{ip_local()}:{config.porta}", error="m").save(
            saida, kind="svg", scale=6, border=2, dark="#1b1a22", light="#ffffff"
        )
        return Response(saida.getvalue(), media_type="image/svg+xml")

    @app.post("/api/capturar", status_code=202)
    async def capturar():
        return (await central.iniciar_captura("site")).publico()

    @app.get("/api/sessoes")
    async def listar():
        return [x.publico() for x in central.repositorio.listar()]

    @app.get("/api/sessoes/{id_sessao}")
    async def detalhe(id_sessao: str):
        return obter_sessao(id_sessao).publico()

    @app.post("/api/sessoes/{id_sessao}/analisar", status_code=202)
    async def analisar(id_sessao: str):
        sessao = obter_sessao(id_sessao)
        if not sessao.completa:
            raise HTTPException(409, "Esta sessão não tem todas as fotos.")
        if sessao.estado in (s.CAPTURANDO, s.ANALISANDO):
            raise HTTPException(409, "Esta sessão ainda está em andamento.")
        central.iniciar_analise(sessao)
        return sessao.publico()

    @app.get("/api/sessoes/{id_sessao}/quadros/{indice}")
    async def foto(id_sessao: str, indice: int):
        sessao = obter_sessao(id_sessao)
        if indice not in sessao.quadros:
            raise HTTPException(404, "Foto não encontrada.")
        return FileResponse(central.repositorio.caminho_quadro(sessao, indice), media_type="image/jpeg")

    @app.post("/api/sessoes/{id_sessao}/quadros/{indice}")
    async def receber_foto(id_sessao: str, indice: int, request: Request):
        partes, tamanho = [], 0
        async for parte in request.stream():
            tamanho += len(parte)
            if tamanho > config.tamanho_max_foto:
                raise HTTPException(413, "Foto grande demais.")
            partes.append(parte)
        decorrido = request.headers.get("x-decorrido-ms", "")
        await central.receber_foto(
            id_sessao, indice, b"".join(partes), int(decorrido) if decorrido.isdecimal() else None
        )
        return {"ok": True}

    # ----------------------------------------------------------- WebSockets
    @app.websocket("/ws/dispositivo")
    async def ws_dispositivo(ws: WebSocket):
        # A biblioteca do ESP32 sempre manda "Origin: file://".
        if ws.headers.get("origin") != "file://" and not _mesma_origem(ws.headers):
            await ws.close(code=1008)
            return
        await ws.accept()
        await central.conectar_dispositivo(ws)
        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    central.receber_video(msg["bytes"])
                elif msg.get("text") is not None:
                    await central.receber_texto(msg["text"])
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            central.desconectar_dispositivo(ws)

    @app.websocket("/ws/visualizador")
    async def ws_visualizador(ws: WebSocket):
        if not _mesma_origem(ws.headers):
            await ws.close(code=1008)
            return
        await ws.accept()
        visualizador = Visualizador(ws)
        central.visualizadores.add(visualizador)
        central.avisar_estado()
        envio = asyncio.create_task(visualizador.transmitir())
        leitura = asyncio.create_task(ws.receive())
        try:
            # O navegador não manda nada: qualquer fim de tarefa significa que saiu.
            await asyncio.wait({envio, leitura}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            central.visualizadores.discard(visualizador)
            for tarefa in (envio, leitura):
                tarefa.cancel()
            await asyncio.gather(envio, leitura, return_exceptions=True)

    app.mount("/", StaticFiles(directory=PASTA_WEB, html=True), name="web")
    return app
