import io
import socket
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.analise import Analise
from app.config import Config
from app.main import criar_app
from app.rede import Descoberta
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


def montar(tmp_path, modelo, **config):
    c = Config(pasta_dados=tmp_path, **config)
    return TestClient(criar_app(c, Analise(lambda: modelo), descoberta=False), base_url="http://derma.local:8000")


def esperar(cliente, id_sessao, *estados):
    for _ in range(100):
        s = cliente.get(f"/api/sessoes/{id_sessao}").json()
        if s["estado"] in estados:
            return s
        time.sleep(0.05)
    raise AssertionError(f"ficou em {s['estado']}")


def ate(ws, tipo, condicao=lambda m: True):
    for _ in range(50):
        m = ws.receive_json()
        if m["tipo"] == tipo and condicao(m):
            return m
    raise AssertionError(f"não veio {tipo}")


def enviar(cliente, id_sessao, n, dados=None, **cab):
    return cliente.post(f"/api/sessoes/{id_sessao}/quadros/{n}", content=dados or jpeg(),
                        headers={"Content-Type": "image/jpeg", "X-Decorrido-Ms": str(n * 2000), **cab})


def capturar(cliente, ws):
    r = cliente.post("/api/capturar")
    assert r.status_code == 202, r.text
    comando = ws.receive_text().split()
    assert comando == ["CAPTURAR", r.json()["id"], "5", "2000"]
    return r.json()["id"]


def test_fluxo_completo(tmp_path):
    modelo = ModeloFalso()
    with montar(tmp_path, modelo) as c, c.websocket_connect("/ws/dispositivo", headers={"origin": "file://"}) as ws:
        id_sessao = capturar(c, ws)
        for n in range(1, 6):
            assert enviar(c, id_sessao, n).status_code == 200
        s = esperar(c, id_sessao, "concluida")
    assert s["resultado"]["classe"] == "benigno"
    assert [q["indice"] for q in s["quadros"]] == [1, 2, 3, 4, 5]
    assert s["quadros"][4]["decorrido_ms"] == 10000
    assert [p.name for p in modelo.recebidas] == [f"quadro_{n}.jpg" for n in range(1, 6)]


def test_fotos_fora_de_ordem_chegam_ordenadas_na_ia(tmp_path):
    modelo = ModeloFalso()
    with montar(tmp_path, modelo) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c, ws)
        for n in (3, 1, 5, 2, 4):
            enviar(c, id_sessao, n)
        esperar(c, id_sessao, "concluida")
    assert [p.name for p in modelo.recebidas] == [f"quadro_{n}.jpg" for n in range(1, 6)]


def test_video_chega_no_navegador(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c, \
            c.websocket_connect("/ws/visualizador", headers={"origin": "http://testserver"}) as tela, \
            c.websocket_connect("/ws/dispositivo") as ws:
        ate(tela, "estado", lambda m: m["estado"]["dispositivo"]["conectado"])
        quadro = jpeg((1, 2, 3))
        ws.send_bytes(b"isto nao e jpeg")
        ws.send_bytes(quadro)
        assert tela.receive_bytes() == quadro


def test_botao_fisico_inicia_captura(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        ws.send_json({"tipo": "botao"})
        assert ws.receive_text().startswith("CAPTURAR ")
        assert c.get("/api/sessoes").json()[0]["origem"] == "botao"


def test_sem_dispositivo_e_captura_dupla(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        assert c.post("/api/capturar").status_code == 503
        with c.websocket_connect("/ws/dispositivo") as ws:
            capturar(c, ws)
            assert c.post("/api/capturar").status_code == 409


def test_prazo_esgotado_marca_incompleta_e_recusa_atrasadas(tmp_path):
    with montar(tmp_path, ModeloFalso(), intervalo_s=0.5, margem_s=-2.2) as c, \
            c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = c.post("/api/capturar").json()["id"]
        ws.receive_text()
        enviar(c, id_sessao, 1)
        s = esperar(c, id_sessao, "incompleta")
        assert s["resultado"] is None
        assert enviar(c, id_sessao, 2).status_code == 409
        assert c.post(f"/api/sessoes/{id_sessao}/analisar").status_code == 409
        assert c.post("/api/capturar").status_code == 202


def test_falha_avisada_pelo_esp32(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c, ws)
        ws.send_json({"tipo": "captura_falhou", "sessao": id_sessao, "motivo": "camera nao respondeu"})
        assert "camera nao respondeu" in esperar(c, id_sessao, "incompleta")["mensagem"]


def test_envio_repetido_e_fotos_invalidas(tmp_path):
    with montar(tmp_path, ModeloFalso(), tamanho_max_foto=50_000) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c, ws)
        assert enviar(c, id_sessao, 1).status_code == 200
        assert enviar(c, id_sessao, 1).status_code == 200
        assert enviar(c, id_sessao, 2, dados=b"lixo").status_code == 422
        assert enviar(c, id_sessao, 2, dados=jpeg()[:-200]).status_code == 422
        assert enviar(c, id_sessao, 2, dados=b"x" * 60_000).status_code == 413
        assert enviar(c, id_sessao, 6).status_code == 400
        assert enviar(c, "20260101-000000-abcd", 1).status_code == 404
        assert len(c.get(f"/api/sessoes/{id_sessao}").json()["quadros"]) == 1


def test_sem_ia_nao_inventa_resultado_e_permite_analisar_depois(tmp_path):
    with montar(tmp_path, ModeloAusente()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c, ws)
        for n in range(1, 6):
            enviar(c, id_sessao, n)
        assert esperar(c, id_sessao, "sem_ia")["resultado"] is None

    with montar(tmp_path, ModeloFalso()) as c:
        assert c.post(f"/api/sessoes/{id_sessao}/analisar").status_code == 202
        assert esperar(c, id_sessao, "concluida")["resultado"]["classe"] == "benigno"


def test_erro_da_ia_nao_derruba_o_servidor(tmp_path):
    with montar(tmp_path, ModeloQuebrado()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c, ws)
        for n in range(1, 6):
            enviar(c, id_sessao, n)
        s = esperar(c, id_sessao, "erro")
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


def test_reinicio_no_meio_da_captura(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c, c.websocket_connect("/ws/dispositivo") as ws:
        id_sessao = capturar(c, ws)
        enviar(c, id_sessao, 1)
    with montar(tmp_path, ModeloFalso()) as c:
        s = c.get(f"/api/sessoes/{id_sessao}").json()
        assert s["estado"] == "incompleta" and len(s["quadros"]) == 1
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


def test_contrato_da_ia():
    assert media([{"a": 0.9, "b": 0.1}, {"a": 0.7, "b": 0.3}]) == pytest.approx({"a": 0.8, "b": 0.2})
    for ruim in (1.5, -0.1, float("nan")):
        with pytest.raises(ValueError):
            Resultado(classe="x", confianca=ruim)
    with pytest.raises(ValueError):
        Resultado(classe=" ", confianca=0.5)
