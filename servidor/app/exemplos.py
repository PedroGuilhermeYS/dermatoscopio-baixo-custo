"""Médicos e pacientes fictícios para a demonstração. Entram só quando o banco é criado.

Os CPFs são inventados: os 9 primeiros dígitos foram escolhidos à mão e os 2 últimos
são calculados para passar na validação. Não use dados de pessoas reais na apresentação.
Para começar sem eles: DERMA_EXEMPLOS=0.
"""

from app.acesso import LOGIN_TESTE, Acesso
from app.cadastro import MEDICO, PACIENTE, Cadastro, digitos_verificadores

MEDICOS = [
    ("Dra. Helena Duarte", "123456789", "1984-03-14", "123456/SP"),
    ("Dr. Rafael Moreira", "987654321", "1979-11-02", "234567/MG"),
]

PACIENTES = [
    ("Ana Beatriz Lima", "111444777", "1990-05-21"),
    ("Carlos Eduardo Souza", "529982247", "1962-08-09"),
    ("Mariana Costa Ferreira", "390533447", "2001-12-30"),
    ("José Ribeiro dos Santos", "247815360", "1955-02-17"),
    ("Fernanda Alves Rocha", "741852963", "1978-07-04"),
]


def cpf_ficticio(base9: str) -> str:
    return base9 + digitos_verificadores(base9)


def popular(cadastro: Cadastro, acesso: Acesso) -> None:
    ids_medicos = [
        cadastro.criar(MEDICO, {"nome": n, "cpf": cpf_ficticio(b), "nascimento": d, "crm": crm})["id"]
        for n, b, d, crm in MEDICOS
    ]
    for n, b, d in PACIENTES:
        cadastro.criar(PACIENTE, {"nome": n, "cpf": cpf_ficticio(b), "nascimento": d})
    # O login de teste fica ligado à primeira médica: ela vira a responsável padrão dos exames.
    acesso.banco.executar("UPDATE usuarios SET medico_id = ? WHERE login = ?", (ids_medicos[0], LOGIN_TESTE))
