"""Login, pacientes, médicos, exames (parecer e vínculos), laudo e exclusão (LGPD)."""

import pytest

from app.cadastro import cpf_valido, digitos_verificadores, mascarar_cpf
from app.exemplos import cpf_ficticio
from test_servidor import ModeloFalso, capturar, montar, transmitir_ate

CPF_A = cpf_ficticio("321654987")
CPF_B = cpf_ficticio("456123789")


def novo_paciente(c, nome="Paula Teste", cpf=CPF_A, nascimento="1995-04-10"):
    r = c.post("/api/pacientes", json={"nome": nome, "cpf": cpf, "nascimento": nascimento})
    assert r.status_code == 201, r.text
    return r.json()


def exame_concluido(c, paciente_id=None, medico_id=None):
    with c.websocket_connect("/ws/dispositivo") as ws:
        r = c.post("/api/capturar", json={"paciente_id": paciente_id, "medico_id": medico_id, "local_lesao": "Costas"})
        assert r.status_code == 202, r.text
        return transmitir_ate(c, ws, r.json()["id"], "concluida")


def test_cpf():
    assert digitos_verificadores("111444777") == "35"
    assert cpf_valido("111.444.777-35") and cpf_valido("11144477735")
    for ruim in ("111.444.777-36", "11111111111", "123", ""):
        assert not cpf_valido(ruim)
    assert mascarar_cpf("11144477735") == "***.444.777-**"


def test_login(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        c.post("/api/sair")
        assert c.get("/api/eu").status_code == 401
        assert c.post("/api/entrar", json={"login": "demo", "senha": "errada"}).status_code == 401
        assert c.post("/api/entrar", json={"login": "ninguem", "senha": "tcc2026"}).status_code == 401
        r = c.post("/api/entrar", json={"login": "DEMO", "senha": "tcc2026"})
        assert r.status_code == 200
        assert "httponly" in r.headers["set-cookie"].lower()
        # O usuário de teste é a médica de exemplo: ela é a responsável padrão.
        eu = c.get("/api/eu").json()
        assert eu["nome"] == "Dra. Helena Duarte" and eu["medico_crm"] == "123456/SP"


def test_exemplos_ficticios(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        pacientes = c.get("/api/pacientes").json()
        assert len(pacientes) == 5 and len(c.get("/api/medicos").json()) == 2
    # Ao religar não duplica nada.
    with montar(tmp_path, ModeloFalso()) as c:
        assert len(c.get("/api/pacientes").json()) == 5


def test_crud_paciente_com_cpf_mascarado(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        p = novo_paciente(c, nome="  joão   da  Silva ", cpf="321.654.987-" + CPF_A[-2:])
        assert p["nome"] == "joão da Silva"
        assert p["cpf"] == mascarar_cpf(CPF_A) and CPF_A not in str(c.get("/api/pacientes").json())
        # O CPF inteiro só aparece no detalhe (formulário de edição).
        assert c.get(f"/api/pacientes/{p['id']}").json()["cpf_completo"].replace(".", "").replace("-", "") == CPF_A

        # Busca sem acento, por pedaço do nome ou do CPF.
        assert [x["id"] for x in c.get("/api/pacientes", params={"busca": "JOAO"}).json()] == [p["id"]]
        assert [x["id"] for x in c.get("/api/pacientes", params={"busca": CPF_A[3:8]}).json()] == [p["id"]]
        assert c.get("/api/pacientes", params={"busca": "%"}).json() == []

        r = c.put(f"/api/pacientes/{p['id']}", json={"nome": "João da Silva", "cpf": CPF_A, "nascimento": "1995-04-11"})
        assert r.status_code == 200 and r.json()["nascimento"] == "1995-04-11"
        assert c.get("/api/pacientes/999").status_code == 404


@pytest.mark.parametrize("dados, campo", [
    ({"nome": "Paula", "cpf": "111.444.777-00", "nascimento": "1990-01-01"}, "cpf"),
    ({"nome": "", "cpf": CPF_A, "nascimento": "1990-01-01"}, "nome"),
    ({"nome": "R2D2", "cpf": CPF_A, "nascimento": "1990-01-01"}, "nome"),
    ({"nome": "Paula", "cpf": CPF_A, "nascimento": "2999-01-01"}, "nascimento"),
    ({"nome": "Paula", "cpf": CPF_A, "nascimento": "01/01/1990"}, "nascimento"),
])
def test_paciente_invalido(tmp_path, dados, campo):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        r = c.post("/api/pacientes", json=dados)
        assert r.status_code == 422 and r.json()["campo"] == campo


def test_cpf_e_crm_unicos(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        novo_paciente(c)
        r = c.post("/api/pacientes", json={"nome": "Outra Pessoa", "cpf": CPF_A, "nascimento": "1990-01-01"})
        assert r.status_code == 409 and r.json()["campo"] == "cpf"

        m = {"nome": "Dr. Teste", "cpf": CPF_A, "nascimento": "1980-01-01", "crm": "55555 sp"}
        r = c.post("/api/medicos", json=m)
        assert r.status_code == 201 and r.json()["crm"] == "55555/SP"  # médico e paciente podem ter o mesmo CPF
        r = c.post("/api/medicos", json={**m, "cpf": CPF_B, "crm": "55555/SP"})
        assert r.status_code == 409 and r.json()["campo"] == "crm"
        for crm in ("", "12/SP", "123456/XX"):
            r = c.post("/api/medicos", json={**m, "cpf": CPF_B, "crm": crm})
            assert r.status_code == 422 and r.json()["campo"] == "crm"
        r = c.post("/api/medicos", json={**m, "cpf": CPF_B, "crm": "77777/SP", "nascimento": "2015-01-01"})
        assert r.status_code == 422 and r.json()["campo"] == "nascimento"  # médico menor de idade


def test_exame_do_paciente_parecer_e_laudo(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        p = novo_paciente(c)
        m = c.post("/api/medicos", json={"nome": "Dra. Teste", "cpf": CPF_B, "nascimento": "1980-01-01", "crm": "1234/RJ"}).json()
        s = exame_concluido(c, p["id"], m["id"])
        assert s["paciente"]["nome"] == "Paula Teste" and s["paciente"]["cpf"].startswith("***")
        assert s["medico"]["crm"] == "1234/RJ" and s["local_lesao"] == "Costas"

        r = c.patch(f"/api/sessoes/{s['id']}", json={"parecer": "discorda", "parecer_texto": "Biópsia indicada."})
        assert r.status_code == 200 and r.json()["parecer_em"]
        assert r.json()["resultado"] == s["resultado"]  # o resultado da IA não muda
        assert c.patch(f"/api/sessoes/{s['id']}", json={"parecer": "talvez"}).status_code == 422

        ficha = c.get(f"/api/pacientes/{p['id']}").json()
        assert [x["id"] for x in ficha["exames"]] == [s["id"]]
        assert c.get("/api/pacientes").json()[0]["n_exames"] == 1

        r = c.get(f"/api/sessoes/{s['id']}/laudo.pdf", params={"baixar": 1})
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
        assert r.headers["content-disposition"].startswith("attachment")

        # Médico com exame não pode ser apagado (o laudo depende dele).
        assert c.delete(f"/api/medicos/{m['id']}").status_code == 409


def test_exame_sem_paciente_vinculado_depois(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c, c.websocket_connect("/ws/dispositivo") as ws:
        ws.send_json({"tipo": "botao"})  # botão do aparelho: não sabe quem é o paciente
        id_sessao = c.get("/api/sessoes").json()[0]["id"]
        s = transmitir_ate(c, ws, id_sessao, "concluida")
        assert s["paciente"] is None
        assert c.get(f"/api/sessoes/{s['id']}/laudo.pdf").status_code == 409
        assert [x["id"] for x in c.get("/api/sessoes", params={"sem_paciente": True}).json()] == [s["id"]]

        p = novo_paciente(c)
        r = c.patch(f"/api/sessoes/{s['id']}", json={"paciente_id": p["id"], "local_lesao": "Face"})
        assert r.json()["paciente"]["id"] == p["id"]
        assert c.patch(f"/api/sessoes/{s['id']}", json={"paciente_id": 999}).status_code == 404
        assert c.get("/api/sessoes", params={"sem_paciente": True}).json() == []


def test_parecer_so_depois_do_resultado(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False, intervalo_s=5) as c, c.websocket_connect("/ws/dispositivo"):
        id_sessao = capturar(c)
        r = c.patch(f"/api/sessoes/{id_sessao}", json={"parecer": "concorda"})
        assert r.status_code == 409
        assert c.delete(f"/api/sessoes/{id_sessao}").status_code == 409  # em andamento


def test_excluir_paciente_apaga_exames_e_fotos(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        p = novo_paciente(c)
        s = exame_concluido(c, p["id"])
        assert (tmp_path / "exames" / s["id"] / "quadro_1.jpg").exists()

        r = c.delete(f"/api/pacientes/{p['id']}")
        assert r.json() == {"ok": True, "exames_excluidos": 1}
        assert not (tmp_path / "exames" / s["id"]).exists()
        assert c.get(f"/api/sessoes/{s['id']}").status_code == 404
        assert c.get(f"/api/pacientes/{p['id']}").status_code == 404


def test_excluir_exame(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        s = exame_concluido(c)
        assert c.delete(f"/api/sessoes/{s['id']}").json() == {"ok": True}
        assert not (tmp_path / "exames" / s["id"]).exists()
        assert c.get("/api/sessoes").json() == []


def test_dados_ficam_no_banco_depois_de_religar(tmp_path):
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        p = novo_paciente(c)
        s = exame_concluido(c, p["id"])
        c.patch(f"/api/sessoes/{s['id']}", json={"parecer": "concorda"})
    with montar(tmp_path, ModeloFalso(), exemplos=False) as c:
        s2 = c.get(f"/api/sessoes/{s['id']}").json()
        assert s2["paciente"]["id"] == p["id"] and s2["parecer"] == "concorda" and len(s2["quadros"]) == 5
        assert c.get(s2["quadros"][0]["url"]).headers["content-type"] == "image/jpeg"


def test_api_nao_fica_no_cache_do_navegador(tmp_path):
    with montar(tmp_path, ModeloFalso()) as c:
        assert c.get("/api/pacientes").headers["cache-control"] == "no-store"
