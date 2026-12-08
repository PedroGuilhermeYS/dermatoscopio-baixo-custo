"""Login: senha guardada com hash (PBKDF2) e acesso por cookie com prazo de validade."""

import hashlib
import hmac
import secrets
import time

from app.banco import Banco

COOKIE = "derma_acesso"
DURACAO_S = 12 * 3600  # um dia de trabalho

# Login de teste do protótipo: já vem preenchido na tela de entrada.
LOGIN_TESTE = "demo"
SENHA_TESTE = "tcc2026"

_ITERACOES = 200_000


def gerar_hash(senha: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, _ITERACOES)
    return f"pbkdf2_sha256${_ITERACOES}${sal.hex()}${h.hex()}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, iteracoes, sal, h = guardado.split("$")
        calculado = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), int(iteracoes))
    except ValueError:
        return False
    return hmac.compare_digest(calculado.hex(), h)


def _resumo_token(token: str) -> str:
    # O banco guarda só o resumo: quem copiar o arquivo não consegue usar os acessos.
    return hashlib.sha256(token.encode()).hexdigest()


class Acesso:
    def __init__(self, banco: Banco):
        self.banco = banco
        self._hash_falso = gerar_hash(secrets.token_hex(8))

    def garantir_usuario_teste(self, medico_id: int | None = None) -> None:
        if self.banco.um("SELECT 1 FROM usuarios WHERE login = ?", (LOGIN_TESTE,)):
            return
        self.banco.executar(
            "INSERT INTO usuarios (login, nome, senha, medico_id) VALUES (?, ?, ?, ?)",
            (LOGIN_TESTE, "Usuário de teste", gerar_hash(SENHA_TESTE), medico_id),
        )

    def conferir(self, login: str, senha: str) -> int | None:
        """Id do usuário, ou None. Lento de propósito (PBKDF2): rode fora do laço principal."""
        linha = self.banco.um("SELECT id, senha FROM usuarios WHERE login = ?", ((login or "").strip(),))
        # Mesmo sem usuário, calcula um hash: o tempo de resposta não revela quem existe.
        ok = conferir_senha(senha or "", linha["senha"] if linha else self._hash_falso)
        return linha["id"] if linha and ok else None

    def abrir(self, usuario_id: int) -> str:
        token = secrets.token_urlsafe(32)
        agora = time.time()
        with self.banco.transacao() as c:
            c.execute("DELETE FROM acessos WHERE expira_em < ?", (agora,))
            c.execute("INSERT INTO acessos VALUES (?, ?, ?)", (_resumo_token(token), usuario_id, agora + DURACAO_S))
        return token

    def usuario(self, token: str | None) -> dict | None:
        if not token:
            return None
        linha = self.banco.um(
            """SELECT u.id, u.login, u.nome, u.medico_id, m.nome AS medico_nome, m.crm AS medico_crm
               FROM acessos a JOIN usuarios u ON u.id = a.usuario_id
               LEFT JOIN medicos m ON m.id = u.medico_id
               WHERE a.token = ? AND a.expira_em > ?""",
            (_resumo_token(token), time.time()),
        )
        if linha is None:
            return None
        u = dict(linha)
        # Quem está ligado a um médico aparece com o nome dele.
        u["nome"] = u.pop("medico_nome") or u["nome"]
        return u

    def fechar(self, token: str | None) -> None:
        if token:
            self.banco.executar("DELETE FROM acessos WHERE token = ?", (_resumo_token(token),))
