"""Rotas do servidor local do dermatoscópio."""

import asyncio
import io
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import urlsplit

import segno
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import exemplos
from app import sessoes as s
from app.acesso import COOKIE, DURACAO_S, Acesso
from app.analise import Analise
from app.banco import Banco
from app.cadastro import MEDICO, PACIENTE, Cadastro, ErroCadastro, publico
from app.central import Central, ErroCaptura, Visualizador
from app.config import PASTA_SERVIDOR, Config
from app.laudo import gerar_pdf
from app.rede import Descoberta, ip_local

log = logging.getLogger("derma.main")
PASTA_WEB = PASTA_SERVIDOR / "web"

# Rotas da API abertas sem login (o resto pede o cookie de acesso).
ROTAS_ABERTAS = {"/api/entrar", "/api/sair"}


class DadosEntrar(BaseModel):
    login: str = ""
    senha: str = ""


class DadosPessoa(BaseModel):
    nome: str = ""
    cpf: str = ""
    nascimento: str = ""
    crm: str = ""


class DadosCaptura(BaseModel):
    paciente_id: int | None = None
    medico_id: int | None = None
    local_lesao: str = ""


class DadosExame(BaseModel):
    paciente_id: int | None = None
    medico_id: int | None = None
    local_lesao: str | None = None
    parecer: str | None = None
    parecer_texto: str | None = None


def _mesma_origem(cabecalhos) -> bool:
    """Falso quando o pedido parte de uma página de outro site aberta no navegador.

    Sem isso, qualquer site aberto em um aparelho da casa poderia assistir à câmera.
    """
    origem = cabecalhos.get("origin")
    return not origem or urlsplit(origem).netloc == cabecalhos.get("host")


def _texto_curto(valor: str | None, campo: str, limite: int) -> str:
    texto = " ".join((valor or "").split()) if campo != "parecer_texto" else (valor or "").strip()
    if len(texto) > limite:
        raise ErroCadastro(f"Texto muito longo (máximo de {limite} caracteres).", campo)
    return texto


def criar_app(config: Config | None = None, analise: Analise | None = None, descoberta: bool = True) -> FastAPI:
    config = config or Config.do_ambiente()
    banco = Banco(config.pasta_dados / "derma.db")
    cadastro = Cadastro(banco)
    acesso = Acesso(banco)
    acesso.garantir_usuario_teste()
    if banco.criado_agora and config.exemplos:
        exemplos.popular(cadastro, acesso)
    central = Central(config, s.Repositorio(config.pasta_dados, banco, cadastro), analise or Analise())
    repositorio = central.repositorio

    @asynccontextmanager
    async def ciclo(_: FastAPI):
        relogio = asyncio.get_running_loop()

        def video_udp(ip: str, jpeg: bytes) -> None:
            # Chega pela thread da porta UDP: entrega ao laço principal.
            try:
                relogio.call_soon_threadsafe(central.receber_video_udp, ip, jpeg)
            except RuntimeError:
                pass  # servidor encerrando

        busca = Descoberta(config.porta_descoberta, config.porta, video_udp) if descoberta else None
        if busca:
            busca.iniciar()
        carga = asyncio.create_task(central.carregar_ia())
        yield
        carga.cancel()
        if busca:
            busca.encerrar()
        await central.encerrar()
        banco.fechar()

    app = FastAPI(title="Dermatoscópio de baixo custo", lifespan=ciclo)
    app.state.central = central
    app.state.banco = banco

    @app.middleware("http")
    async def proteger(request: Request, proximo):
        if request.method not in ("GET", "HEAD") and not _mesma_origem(request.headers):
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
        caminho = request.url.path
        if caminho.startswith("/api/") and caminho not in ROTAS_ABERTAS:
            usuario = acesso.usuario(request.cookies.get(COOKIE))
            if usuario is None:
                return JSONResponse({"detail": "Entre com seu usuário para continuar."}, status_code=401)
            request.state.usuario = usuario
        resposta = await proximo(request)
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        if caminho.startswith("/api/"):
            # Dados e fotos de pacientes: nada fica guardado no cache do navegador.
            resposta.headers["Cache-Control"] = "no-store"
        else:
            resposta.headers["Cache-Control"] = "no-cache"
        return resposta

    @app.exception_handler(ErroCaptura)
    async def erro_captura(_: Request, erro: ErroCaptura):
        return JSONResponse({"detail": erro.mensagem}, status_code=erro.codigo)

    @app.exception_handler(ErroCadastro)
    async def erro_cadastro(_: Request, erro: ErroCadastro):
        return JSONResponse({"detail": erro.mensagem, "campo": erro.campo}, status_code=erro.codigo)

    @app.exception_handler(RequestValidationError)
    async def erro_validacao(_: Request, erro: RequestValidationError):
        return JSONResponse({"detail": "Dados inválidos: confira os campos."}, status_code=422)

    def obter_sessao(id_sessao: str) -> s.Sessao:
        sessao = repositorio.obter(id_sessao)
        if sessao is None:
            raise HTTPException(404, "Exame não encontrado.")
        return sessao

    def conferir_vinculos(paciente_id: int | None, medico_id: int | None) -> None:
        if paciente_id is not None:
            cadastro.obter(PACIENTE, paciente_id)
        if medico_id is not None:
            cadastro.obter(MEDICO, medico_id)

    # ----------------------------------------------------------------- login
    @app.post("/api/entrar")
    async def entrar(dados: DadosEntrar):
        usuario_id = await asyncio.to_thread(acesso.conferir, dados.login, dados.senha)
        if usuario_id is None:
            await asyncio.sleep(0.5)  # atrasa quem tenta adivinhar senhas
            raise HTTPException(401, "Usuário ou senha incorretos.")
        token = acesso.abrir(usuario_id)
        resposta = JSONResponse(acesso.usuario(token))
        resposta.set_cookie(COOKIE, token, max_age=DURACAO_S, httponly=True, samesite="strict", path="/")
        return resposta

    @app.post("/api/sair")
    async def sair(request: Request):
        acesso.fechar(request.cookies.get(COOKIE))
        resposta = JSONResponse({"ok": True})
        resposta.delete_cookie(COOKIE, path="/")
        return resposta

    @app.get("/api/eu")
    async def eu(request: Request):
        return request.state.usuario

    # ------------------------------------------------------ pacientes e médicos
    def rotas_pessoa(tipo: str, caminho: str) -> None:
        @app.get(f"/api/{caminho}", name=f"listar_{caminho}")
        async def listar(busca: str = ""):
            return cadastro.listar(tipo, busca)

        @app.post(f"/api/{caminho}", status_code=201, name=f"criar_{caminho}")
        async def criar(dados: DadosPessoa):
            return cadastro.criar(tipo, dados.model_dump())

        @app.get(f"/api/{caminho}/{{id_}}", name=f"obter_{caminho}")
        async def obter(id_: int):
            pessoa = publico(tipo, cadastro.obter(tipo, id_), completo=True)
            filtro = {"paciente_id": id_} if tipo == PACIENTE else {"medico_id": id_}
            pessoa["exames"] = [repositorio.publico(x) for x in repositorio.listar(limite=None, **filtro)]
            return pessoa

        @app.put(f"/api/{caminho}/{{id_}}", name=f"atualizar_{caminho}")
        async def atualizar(id_: int, dados: DadosPessoa):
            return cadastro.atualizar(tipo, id_, dados.model_dump())

    rotas_pessoa(PACIENTE, "pacientes")
    rotas_pessoa(MEDICO, "medicos")

    @app.delete("/api/pacientes/{id_}")
    async def excluir_paciente(id_: int):
        """LGPD (direito de eliminação): apaga o paciente, os exames e as fotos dele."""
        cadastro.obter(PACIENTE, id_)
        exames = repositorio.listar(limite=None, paciente_id=id_)
        if any(x.em_andamento for x in exames):
            raise HTTPException(409, "Este paciente tem um exame em andamento. Aguarde terminar.")
        with banco.transacao() as c:
            c.execute("DELETE FROM exames WHERE paciente_id = ?", (id_,))
            c.execute("DELETE FROM pacientes WHERE id = ?", (id_,))
        repositorio.esquecer(exames)
        log.info("Paciente %s excluído com %d exame(s)", id_, len(exames))
        return {"ok": True, "exames_excluidos": len(exames)}

    @app.delete("/api/medicos/{id_}")
    async def excluir_medico(id_: int):
        cadastro.excluir_medico(id_)
        return {"ok": True}

    # ---------------------------------------------------------------- câmera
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
    async def capturar(dados: DadosCaptura | None = None):
        dados = dados or DadosCaptura()
        conferir_vinculos(dados.paciente_id, dados.medico_id)
        local = _texto_curto(dados.local_lesao, "local_lesao", 80)
        sessao = await central.iniciar_captura("site", dados.paciente_id, dados.medico_id, local)
        return repositorio.publico(sessao)

    # ---------------------------------------------------------------- exames
    @app.get("/api/sessoes")
    async def listar_sessoes(paciente_id: int | None = None, sem_paciente: bool = False, limite: int = 100):
        lista = repositorio.listar(limite=max(1, min(limite, 500)), paciente_id=paciente_id, sem_paciente=sem_paciente)
        return [repositorio.publico(x) for x in lista]

    @app.get("/api/sessoes/{id_sessao}")
    async def detalhe(id_sessao: str):
        return repositorio.publico(obter_sessao(id_sessao))

    @app.patch("/api/sessoes/{id_sessao}")
    async def editar_sessao(id_sessao: str, dados: DadosExame):
        """Vincula paciente e médico, registra o local da lesão e o parecer do médico.
        O resultado da IA nunca é editado: o parecer fica ao lado dele."""
        sessao = obter_sessao(id_sessao)
        mudancas = dados.model_dump(exclude_unset=True)
        conferir_vinculos(mudancas.get("paciente_id"), mudancas.get("medico_id"))
        if "parecer" in mudancas and mudancas["parecer"] not in (None, *s.PARECERES):
            raise ErroCadastro("Parecer inválido.", "parecer")
        if mudancas.get("parecer") and sessao.estado != s.CONCLUIDA:
            raise ErroCadastro("O parecer só pode ser dado depois do resultado da IA.", "parecer", 409)
        if "local_lesao" in mudancas:
            mudancas["local_lesao"] = _texto_curto(mudancas["local_lesao"], "local_lesao", 80)
        if "parecer_texto" in mudancas:
            mudancas["parecer_texto"] = _texto_curto(mudancas["parecer_texto"], "parecer_texto", 600)

        for campo, valor in mudancas.items():
            setattr(sessao, campo, valor)
        if {"parecer", "parecer_texto"} & mudancas.keys():
            sessao.parecer_em = datetime.now().isoformat(timespec="seconds") if sessao.parecer else None
            if not sessao.parecer:
                sessao.parecer_texto = ""
        repositorio.salvar(sessao)
        central.avisar_sessao(sessao)
        return repositorio.publico(sessao)

    @app.delete("/api/sessoes/{id_sessao}")
    async def excluir_sessao(id_sessao: str):
        sessao = obter_sessao(id_sessao)
        if sessao.em_andamento:
            raise HTTPException(409, "Este exame ainda está em andamento.")
        repositorio.excluir(sessao)
        central.avisar("excluida", id=sessao.id)
        return {"ok": True}

    @app.post("/api/sessoes/{id_sessao}/analisar", status_code=202)
    async def analisar(id_sessao: str):
        sessao = obter_sessao(id_sessao)
        if not sessao.completa:
            raise HTTPException(409, "Este exame não tem todas as fotos.")
        if sessao.em_andamento:
            raise HTTPException(409, "Este exame ainda está em andamento.")
        central.iniciar_analise(sessao)
        return repositorio.publico(sessao)

    @app.get("/api/sessoes/{id_sessao}/quadros/{indice}")
    async def foto(id_sessao: str, indice: int):
        sessao = obter_sessao(id_sessao)
        if indice not in sessao.quadros:
            raise HTTPException(404, "Foto não encontrada.")
        return FileResponse(repositorio.caminho_quadro(sessao, indice), media_type="image/jpeg")

    @app.get("/api/sessoes/{id_sessao}/laudo.pdf")
    async def laudo(request: Request, id_sessao: str, baixar: bool = False):
        sessao = obter_sessao(id_sessao)
        if sessao.paciente_id is None:
            raise HTTPException(409, "Vincule um paciente ao exame antes de emitir o laudo.")
        if sessao.em_andamento:
            raise HTTPException(409, "Este exame ainda está em andamento.")
        exame = repositorio.publico(sessao)
        pdf = await asyncio.to_thread(gerar_pdf, exame, repositorio.caminhos_quadros(sessao), request.state.usuario["nome"])
        nome = f"laudo_{exame['paciente']['nome'].split()[0].lower()}_{sessao.id}.pdf"
        nome = "".join(c for c in nome if c.isascii() and (c.isalnum() or c in "._-")) or "laudo.pdf"
        modo = "attachment" if baixar else "inline"
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'{modo}; filename="{nome}"'})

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
                    central.receber_video_ws(msg["bytes"])
                elif msg.get("text") is not None:
                    await central.receber_texto(msg["text"])
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            central.desconectar_dispositivo(ws)

    @app.websocket("/ws/visualizador")
    async def ws_visualizador(ws: WebSocket):
        if not _mesma_origem(ws.headers) or acesso.usuario(ws.cookies.get(COOKIE)) is None:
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
