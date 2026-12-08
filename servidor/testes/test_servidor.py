import io
import socket
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.analise import Analise
from app.config import Config
from app.main import criar_app
from app.rede import CABECALHO_VIDEO, Descoberta, MontadorVideo
from ia.contrato import IANaoInstalada, Resultado, media


def jpeg(cor=(200, 150, 130)) -> bytes:
    saida = io.BytesIO()
    Image.new("RGB", (64, 48), cor).save(saida, "JPEG")
    return saida.getvalue()


class ModeloFalso:
    def __init__(self):
        self.recebidas = None

    def carregar(self):
        pass

    def analisar(self, imagens):
        self.recebidas = imagens
        assert all(p.exists() for p in imagens)
        return Resultado(classe="benigno", confianca=0.8, probabilidades={"benigno": 0.8, "maligno": 0.2})


class ModeloAusente:
    def carregar(self):
        raise IANaoInstalada("em treinamento")


class ModeloQuebrado:
    def carregar(self):
        pass

    def analisar(self, imagens):
        raise ValueError("falha proposital")


class Cliente(TestClient):
    """Já entra com o login de teste ao abrir."""

    def __enter__(self):
        super().__enter__()
        r = self.post("/api/entrar", json={"login": "demo", "senha": "tcc2026"})
        assert r.status_code == 200, r.text
        return self

    def tela(self):
        """WebSocket do navegador, com o cookie de acesso."""
        cookie = f"derma_acesso={self.cookies.get('derma_acesso')}"
        return self.websocket_connect("/ws/visualizador", headers={"origin": "http://testserver", "cookie": cookie})


def montar(tmp_path, modelo, **config):
    # Intervalo curto para o teste não levar 10 s por captura.
    c = Config(pasta_dados=tmp_path, **{"intervalo_s": 0.05, **config})
    return Cliente(criar_app(c, Analise(lambda: modelo), descoberta=False), base_url="http://derma.local:8000")


def esperar(cliente, id_sessao, *estados):
    for _ in range(100):
        s = cliente.get(f"/api/sessoes/{id_sessao}").json()
        if s["estado"] in estados:
            return s
        time.sleep(0.05)
    raise AssertionError(f"ficou em {s['estado']}")


def transmitir_ate(cliente, ws, id_sessao, *estados, quadros=None):
    """Faz o papel do ESP32: manda vídeo até a sessão chegar a um dos estados."""
    for i in range(500):
        ws.send_bytes(quadros(i) if quadros else jpeg())
        s = cliente.get(f"/api/sessoes/{id_sessao}").json()
        if s["estado"] in estados:
            return s
        time.sleep(0.01)
    raise AssertionError(f"ficou em {s['estado']}")


def ate(ws, tipo, condicao=lambda m: True):
    for _ in range(50):
        m = ws.receive_json()
        if m["tipo"] == tipo and condicao(m):
            return m
    raise AssertionError(f"não veio {tipo}")


def capturar(cliente):
    r = cliente.post("/api/capturar")
    assert r.status_code == 202, r.text
    assert r.json()["estado"] == "capturando"
    return r.json()["id"]


def test_fluxo_completo(tmp_path):
    modelo = ModeloFalso()
    with montar(tmp_path, modelo) as c, c.websocket_connect("/ws/dispositivo", headers={"origin": "file://"}) as ws:
        id_sessao = capturar(c)
        s = transmitir_ate(c, ws, id_sessao, "concluida")
    assert s["resultado"]["classe"] == "benigno"
    assert [q["indice"] for q in s["quadros"]] == [1, 2, 3, 4, 5]
    tempos = [q["decorrido_ms"] for q in s["quadros"]]
    assert tempos == sorted(tempos) and tempos[0] >= 50
    assert [p.name for p in modelo.recebidas] == [f"quadro_{n}.jpg" for n in range(1, 6)]


def test_fotos_sao_quadros_diferentes_do_video(tmp_path):
    enviados = {}

    def quadro(i):
        enviados[i] = jpeg((i % 256, 100, 100))
        return enviados[i]

    with montar(tmp_path, ModeloFalso()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c)
        s = transmitir_ate(c, ws, id_sessao, "concluida", quadros=quadro)
        fotos = [c.get(q["url"]).content for q in s["quadros"]]
    assert all(f in enviados.values() for f in fotos)
    assert len(set(fotos)) == 5


def test_video_chega_no_navegador_tambem_durante_a_captura(tmp_path):
    with montar(tmp_path, ModeloFalso(), intervalo_s=5) as c, c.tela() as tela, c.websocket_connect("/ws/dispositivo") as ws:
        ate(tela, "estado", lambda m: m["estado"]["dispositivo"]["conectado"])
        ws.send_bytes(b"isto nao e jpeg")
        for cor in ((1, 2, 3), (4, 5, 6)):
            if cor == (4, 5, 6):
                capturar(c)
            quadro = jpeg(cor)
            ws.send_bytes(quadro)
            for _ in range(20):
                msg = tela.receive()
                if msg.get("bytes") is not None:
                    break
            assert msg["bytes"] == quadro


def test_botao_fisico_inicia_captura(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        ws.send_json({"tipo": "botao"})
        s = esperar(c, c.get("/api/sessoes").json()[0]["id"], "capturando")
        assert s["origem"] == "botao"


def test_sem_dispositivo_e_captura_dupla(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        assert c.post("/api/capturar").status_code == 503
        with c.websocket_connect("/ws/dispositivo"):
            capturar(c)
            assert c.post("/api/capturar").status_code == 409


def test_video_parado_marca_incompleta(tmp_path):
    with montar(tmp_path, ModeloFalso(), espera_video_s=0.3) as c, c.websocket_connect("/ws/dispositivo"):
        id_sessao = capturar(c)
        s = esperar(c, id_sessao, "incompleta")
        assert "vídeo parou" in s["mensagem"] and s["resultado"] is None
        assert c.post(f"/api/sessoes/{id_sessao}/analisar").status_code == 409
        assert c.post("/api/capturar").status_code == 202


def test_queda_do_dispositivo_durante_a_captura(tmp_path):
    with montar(tmp_path, ModeloFalso(), intervalo_s=5) as c:
        with c.websocket_connect("/ws/dispositivo"):
            id_sessao = capturar(c)
        s = esperar(c, id_sessao, "incompleta")
        assert "caiu" in s["mensagem"]
        assert c.get("/api/estado").json()["captura"]["ativa"] is None


def test_quadros_corrompidos_sao_pulados(tmp_path):
    def quadro(i):
        return jpeg() if i % 3 == 0 else jpeg()[:-200]  # 2 de cada 3 chegam cortados

    with montar(tmp_path, ModeloFalso()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c)
        s = transmitir_ate(c, ws, id_sessao, "concluida", quadros=quadro)
        for q in s["quadros"]:
            Image.open(io.BytesIO(c.get(q["url"]).content)).load()


def test_sem_ia_nao_inventa_resultado_e_permite_analisar_depois(tmp_path):
    with montar(tmp_path, ModeloAusente()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c)
        assert transmitir_ate(c, ws, id_sessao, "sem_ia")["resultado"] is None

    with montar(tmp_path, ModeloFalso()) as c:
        assert c.post(f"/api/sessoes/{id_sessao}/analisar").status_code == 202
        assert esperar(c, id_sessao, "concluida")["resultado"]["classe"] == "benigno"


def test_erro_da_ia_nao_derruba_o_servidor(tmp_path):
    with montar(tmp_path, ModeloQuebrado()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c)
        s = transmitir_ate(c, ws, id_sessao, "erro")
        assert "falha proposital" in s["mensagem"] and s["resultado"] is None


def test_outro_site_nao_acessa_a_camera(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        mau = {"origin": "https://site-qualquer.com"}
        for caminho in ("/ws/visualizador", "/ws/dispositivo"):
            with pytest.raises(Exception):
                with c.websocket_connect(caminho, headers=mau) as ws:
                    ws.receive_text()
        with pytest.raises(Exception):
            with c.websocket_connect("/ws/visualizador", headers={"origin": "file://"}) as ws:
                ws.receive_text()
        assert c.post("/api/capturar", headers=mau).status_code == 403
        # Sem login: nem a câmera nem a API.
        with pytest.raises(Exception):
            with c.websocket_connect("/ws/visualizador", headers={"origin": "http://testserver"}) as ws:
                ws.receive_text()
        c.post("/api/sair")
        assert c.get("/api/estado").status_code == 401
        assert c.post("/api/capturar").status_code == 401


def test_reinicio_no_meio_da_captura(tmp_path):
    with montar(tmp_path, ModeloFalso(), intervalo_s=0.3) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c)
        for _ in range(500):
            ws.send_bytes(jpeg())
            if c.get(f"/api/sessoes/{id_sessao}").json()["quadros"]:
                break
            time.sleep(0.01)
    with montar(tmp_path, ModeloFalso()) as c:
        s = c.get(f"/api/sessoes/{id_sessao}").json()
        assert s["estado"] == "incompleta" and 1 <= len(s["quadros"]) < 5
        assert c.get(s["quadros"][0]["url"]).headers["content-type"] == "image/jpeg"


def test_site_e_qr(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        assert "Dermatoscópio" in c.get("/").text
        assert c.get("/app.js").status_code == 200
        assert c.get("/api/qr.svg").headers["content-type"].startswith("image/svg")
        assert c.get("/../app/config.py").status_code == 404


def test_descoberta_udp():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    d = Descoberta(porta, 8123)
    d.iniciar()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(3)
            s.sendto(b"qualquer coisa", ("127.0.0.1", porta))
            s.sendto(b"DERMATOSCOPIO?", ("127.0.0.1", porta))
            assert s.recvfrom(64)[0] == b"DERMATOSCOPIO-SERVIDOR 8123"
    finally:
        d.encerrar()


def pedacos_udp(dados: bytes, quadro: int, tamanho: int = 1400) -> list[bytes]:
    """Faz o papel do firmware: corta um JPEG nos pacotes do vídeo por UDP."""
    partes = [dados[i:i + tamanho] for i in range(0, len(dados), tamanho)]
    return [CABECALHO_VIDEO.pack(b"DV", 1, 0, quadro, i, len(partes)) + p for i, p in enumerate(partes)]


def test_montador_video_udp():
    grande = jpeg() * 40  # vários pedaços
    m = MontadorVideo()
    pacotes = pedacos_udp(grande, 10)
    # Fora de ordem e com repetição: só o último pedaço completa o quadro.
    ordem = pacotes[::-1] + [pacotes[0]]
    saidas = [m.receber("1.2.3.4", p) for p in ordem]
    assert saidas[:-2] == [None] * (len(pacotes) - 1) and saidas[-2] == grande and saidas[-1] is None

    # Quadro com pedaço perdido não aparece; o seguinte sim.
    for p in pedacos_udp(grande, 11)[1:]:
        assert m.receber("1.2.3.4", p) is None
    assert [m.receber("1.2.3.4", p) for p in pedacos_udp(b"ok", 12)] == [b"ok"]
    # Quadro atrasado (mais velho que o último mostrado) é ignorado.
    assert [m.receber("1.2.3.4", p) for p in pedacos_udp(b"velho", 9)] == [None]
    # ESP32 reiniciado recomeça a contagem: vale como novo.
    assert [m.receber("1.2.3.4", p) for p in pedacos_udp(b"novo", 0xFFFF0000)] == [b"novo"]
    # Lixo não derruba nada.
    for lixo in (b"DV", b"DV" + bytes(20), CABECALHO_VIDEO.pack(b"DV", 1, 0, 1, 5, 2) + b"x"):
        assert m.receber("1.2.3.4", lixo) is None


def test_descoberta_recebe_video_udp():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    recebidos = []
    d = Descoberta(porta, 8123, lambda ip, dados: recebidos.append((ip, dados)))
    d.iniciar()
    try:
        quadro = jpeg() * 5
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for p in pedacos_udp(quadro, 1):
                s.sendto(p, ("127.0.0.1", porta))
            s.settimeout(3)
            s.sendto(b"DERMATOSCOPIO?", ("127.0.0.1", porta))
            assert s.recvfrom(64)[0] == b"DERMATOSCOPIO-SERVIDOR 8123"
        for _ in range(100):
            if recebidos:
                break
            time.sleep(0.02)
        assert recebidos == [("127.0.0.1", quadro)]
    finally:
        d.encerrar()


def test_video_udp_vai_ao_site_e_e_confirmado(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c, c.tela() as tela, c.websocket_connect("/ws/dispositivo") as ws:
        central = c.app.state.central
        ate(tela, "estado", lambda m: m["estado"]["dispositivo"]["conectado"])
        # De outro aparelho da rede: ignorado.
        c.portal.call(central.receber_video_udp, "10.9.9.9", jpeg((9, 9, 9)))
        quadro = jpeg((1, 2, 3))
        c.portal.call(central.receber_video_udp, "testclient", quadro)
        assert ws.receive_json() == {"tipo": "video_udp"}
        m = ate(tela, "estado", lambda m: m["estado"]["dispositivo"].get("video") == "udp")
        assert m
        for _ in range(20):
            msg = tela.receive()
            if msg.get("bytes") is not None:
                break
        assert msg["bytes"] == quadro
        # Voltou ao WebSocket: o site fica sabendo.
        ws.send_bytes(jpeg())
        ate(tela, "estado", lambda m: m["estado"]["dispositivo"].get("video") == "websocket")


def test_contrato_da_ia():
    assert media([{"a": 0.9, "b": 0.1}, {"a": 0.7, "b": 0.3}]) == pytest.approx({"a": 0.8, "b": 0.2})
    for ruim in (1.5, -0.1, float("nan")):
        with pytest.raises(ValueError):
            Resultado(classe="x", confianca=ruim)
    with pytest.raises(ValueError):
        Resultado(classe=" ", confianca=0.5)
