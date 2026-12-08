"""Cadastro de pacientes e médicos: validação, CRUD e CPF mascarado (LGPD)."""

import re
import sqlite3
from datetime import date, datetime

from app.banco import Banco, sem_acento

UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}
FORMATO_CRM = re.compile(r"^(\d{4,7})\s*[-/ ]?\s*([A-Za-z]{2})$")

PACIENTE = "paciente"
MEDICO = "medico"
_TABELA = {PACIENTE: "pacientes", MEDICO: "medicos"}
_NOME = {PACIENTE: "paciente", MEDICO: "médico"}


class ErroCadastro(Exception):
    """Erro para mostrar ao usuário. `campo` diz qual campo do formulário corrigir."""

    def __init__(self, mensagem: str, campo: str | None = None, codigo: int = 422):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.campo = campo
        self.codigo = codigo


# ------------------------------------------------------------------------ CPF
def so_digitos(texto: str | None) -> str:
    return re.sub(r"\D", "", texto or "")


def digitos_verificadores(base9: str) -> str:
    """Os 2 últimos dígitos do CPF, calculados a partir dos 9 primeiros."""
    d = [int(c) for c in base9]
    for peso_inicial in (10, 11):
        soma = sum(v * (peso_inicial - i) for i, v in enumerate(d))
        d.append(soma * 10 % 11 % 10)
    return f"{d[9]}{d[10]}"


def cpf_valido(cpf: str) -> bool:
    d = so_digitos(cpf)
    return len(d) == 11 and d != d[0] * 11 and d[9:] == digitos_verificadores(d[:9])


def formatar_cpf(d: str) -> str:
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def mascarar_cpf(d: str) -> str:
    """LGPD: mostra só os 6 dígitos do meio, como nos sites do governo (***.456.789-**)."""
    return f"***.{d[3:6]}.{d[6:9]}-**"


# ------------------------------------------------------------------ validação
def idade(nascimento: str, hoje: date | None = None) -> int:
    n = date.fromisoformat(nascimento)
    hoje = hoje or date.today()
    return hoje.year - n.year - ((hoje.month, hoje.day) < (n.month, n.day))


def _nome(valor: str | None) -> str:
    nome = " ".join((valor or "").split())
    if not nome:
        raise ErroCadastro("Informe o nome.", "nome")
    if any(c.isdigit() for c in nome) or sum(c.isalpha() for c in nome) < 3:
        raise ErroCadastro("Nome inválido.", "nome")
    if len(nome) > 120:
        raise ErroCadastro("Nome muito longo (máximo de 120 letras).", "nome")
    return nome


def _cpf(valor: str | None) -> str:
    d = so_digitos(valor)
    if not d:
        raise ErroCadastro("Informe o CPF.", "cpf")
    if not cpf_valido(d):
        raise ErroCadastro("CPF inválido: confira os números.", "cpf")
    return d


def _nascimento(valor: str | None, idade_minima: int = 0) -> str:
    if not valor:
        raise ErroCadastro("Informe a data de nascimento.", "nascimento")
    try:
        n = date.fromisoformat(valor)
    except ValueError:
        raise ErroCadastro("Data de nascimento inválida.", "nascimento") from None
    if n > date.today():
        raise ErroCadastro("A data de nascimento está no futuro.", "nascimento")
    if n.year < 1900:
        raise ErroCadastro("Data de nascimento inválida.", "nascimento")
    if idade(n.isoformat()) < idade_minima:
        raise ErroCadastro(f"O médico precisa ter pelo menos {idade_minima} anos.", "nascimento")
    return n.isoformat()


def _crm(valor: str | None) -> str:
    texto = (valor or "").strip()
    if not texto:
        raise ErroCadastro("Informe o CRM.", "crm")
    m = FORMATO_CRM.match(texto)
    if not m or m.group(2).upper() not in UFS:
        raise ErroCadastro("CRM inválido. Use o número e a UF, por exemplo 123456/SP.", "crm")
    return f"{m.group(1)}/{m.group(2).upper()}"


def validar(tipo: str, dados: dict) -> dict:
    limpo = {
        "nome": _nome(dados.get("nome")),
        "cpf": _cpf(dados.get("cpf")),
        "nascimento": _nascimento(dados.get("nascimento"), 18 if tipo == MEDICO else 0),
    }
    if tipo == MEDICO:
        limpo["crm"] = _crm(dados.get("crm"))
    return limpo


# ----------------------------------------------------------------------- CRUD
def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def publico(tipo: str, linha: sqlite3.Row | dict, completo: bool = False) -> dict:
    """O que vai para o site. O CPF inteiro só sai quando `completo` (formulário de edição)."""
    d = dict(linha)
    cpf = d.pop("cpf")
    saida = {
        "id": d["id"],
        "nome": d["nome"],
        "cpf": mascarar_cpf(cpf),
        "nascimento": d["nascimento"],
        "idade": idade(d["nascimento"]),
        "criado_em": d.get("criado_em"),
        "atualizado_em": d.get("atualizado_em"),
    }
    if tipo == MEDICO:
        saida["crm"] = d["crm"]
    for extra in ("n_exames", "ultimo_exame"):
        if extra in d:
            saida[extra] = d[extra]
    if completo:
        saida["cpf_completo"] = formatar_cpf(cpf)
    return saida


class Cadastro:
    def __init__(self, banco: Banco):
        self.banco = banco

    def listar(self, tipo: str, busca: str = "") -> list[dict]:
        tabela = _TABELA[tipo]
        coluna = "paciente_id" if tipo == PACIENTE else "medico_id"
        filtro, args = "", []
        busca = (busca or "").strip()
        if busca:
            escapado = sem_acento(busca).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            filtro = "WHERE sem_acento(p.nome) LIKE ? ESCAPE '\\'"
            args.append(f"%{escapado}%")
            if digitos := so_digitos(busca):
                filtro += " OR p.cpf LIKE ?"
                args.append(f"%{digitos}%")
            if tipo == MEDICO:
                filtro += " OR p.crm LIKE ? ESCAPE '\\'"
                args.append(f"%{escapado.upper()}%")
        linhas = self.banco.todos(
            f"""SELECT p.*, COUNT(e.id) AS n_exames, MAX(e.criada_em) AS ultimo_exame
                FROM {tabela} p LEFT JOIN exames e ON e.{coluna} = p.id
                {filtro} GROUP BY p.id ORDER BY sem_acento(p.nome)""",
            args,
        )
        return [publico(tipo, linha) for linha in linhas]

    def obter(self, tipo: str, id_: int) -> sqlite3.Row:
        linha = self.banco.um(f"SELECT * FROM {_TABELA[tipo]} WHERE id = ?", (id_,))
        if linha is None:
            raise ErroCadastro(f"{_NOME[tipo].capitalize()} não encontrado.", codigo=404)
        return linha

    def _conferir_unicos(self, tipo: str, dados: dict, ignorar_id: int | None = None) -> None:
        tabela = _TABELA[tipo]
        campos = [("cpf", "CPF")] + ([("crm", "CRM")] if tipo == MEDICO else [])
        for campo, rotulo in campos:
            outro = self.banco.um(f"SELECT id FROM {tabela} WHERE {campo} = ? AND id IS NOT ?", (dados[campo], ignorar_id))
            if outro:
                raise ErroCadastro(f"Já existe um {_NOME[tipo]} com este {rotulo}.", campo, 409)

    def criar(self, tipo: str, dados: dict) -> dict:
        limpo = validar(tipo, dados)
        self._conferir_unicos(tipo, limpo)
        agora = _agora()
        colunas = list(limpo) + ["criado_em", "atualizado_em"]
        valores = list(limpo.values()) + [agora, agora]
        try:
            with self.banco.transacao() as c:
                cursor = c.execute(
                    f"INSERT INTO {_TABELA[tipo]} ({', '.join(colunas)}) VALUES ({', '.join('?' * len(colunas))})",
                    valores,
                )
        except sqlite3.IntegrityError:  # dois cadastros iguais ao mesmo tempo
            raise ErroCadastro(f"Já existe um {_NOME[tipo]} com estes dados.", codigo=409) from None
        return publico(tipo, self.obter(tipo, cursor.lastrowid), completo=True)

    def atualizar(self, tipo: str, id_: int, dados: dict) -> dict:
        self.obter(tipo, id_)
        limpo = validar(tipo, dados)
        self._conferir_unicos(tipo, limpo, ignorar_id=id_)
        trechos = ", ".join(f"{c} = ?" for c in limpo)
        try:
            with self.banco.transacao() as c:
                c.execute(
                    f"UPDATE {_TABELA[tipo]} SET {trechos}, atualizado_em = ? WHERE id = ?",
                    [*limpo.values(), _agora(), id_],
                )
        except sqlite3.IntegrityError:
            raise ErroCadastro(f"Já existe um {_NOME[tipo]} com estes dados.", codigo=409) from None
        return publico(tipo, self.obter(tipo, id_), completo=True)

    def resumo(self, tipo: str, id_: int | None) -> dict | None:
        """Nome e documento para mostrar junto do exame."""
        if id_ is None:
            return None
        linha = self.banco.um(f"SELECT * FROM {_TABELA[tipo]} WHERE id = ?", (id_,))
        if linha is None:
            return None
        p = publico(tipo, linha)
        campos = ("id", "nome", "crm") if tipo == MEDICO else ("id", "nome", "cpf", "nascimento", "idade")
        return {k: p[k] for k in campos}

    def excluir_medico(self, id_: int) -> None:
        self.obter(MEDICO, id_)
        n = self.banco.um("SELECT COUNT(*) FROM exames WHERE medico_id = ?", (id_,))[0]
        if n:
            raise ErroCadastro(
                f"Este médico é o responsável por {n} exame(s). Troque o responsável ou exclua os exames antes.",
                codigo=409,
            )
        self.banco.executar("DELETE FROM medicos WHERE id = ?", (id_,))
