"""PLAN-007 T2: ARES-SEC-041 (desafio de login sobrevive à troca de senha/e-mail e `reenviar` o renova) e
ARES-SEC-040 (o teto absoluto de códigos da troca de e-mail era por DESTINO, não por conta).

SEC-041: quem teve a senha uma vez guardava o cookie de um desafio de login pendente; a troca de senha do dono só apagava as
sessões, e `/auth/codigo/reenviar` renovava o desafio (5 chutes e 10 min novos) sem conferir validade nem senha.
SEC-040: a chave `codigo-email:email:{destino}` era a mesma para todas as contas que trocam para o mesmo endereço; uma conta
enchia o teto e a outra recebia 429 até com o código certo.

Invariantes que NÃO podem regredir (PLAN-006 D1): SEC-002 (teto absoluto de 10 chutes por (finalidade, conta), o acerto não
zera o teto) e SEC-032 (cadastro continua por (e-mail, IP)); ver também test_teto_codigo_plan005.py."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app import auth
from tests.conftest import entrar

SENHA = "senha-forte-1"
SENHA_NOVA = "senha-nova-2"
DONO = "dono@exemplo.test"
OUTRO = "outro@exemplo.test"
DESTINO = "novo@exemplo.test"
IP_ATACANTE, IP_DONO = "198.51.100.1", "203.0.113.200"
TETO = 10


@pytest.fixture
def enviados(monkeypatch):
    lista: list[tuple[str, str]] = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: lista.append((email, codigo)))
    return lista


def de(http, ip: str) -> TestClient:
    return TestClient(http.app, client=(ip, 50000))


def criar_conta(banco, uid: str = "u1", email: str = DONO) -> None:
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Conta', ?)", uid, email, auth.hash_senha(SENHA))


def errado(certo: str) -> str:
    return "000000" if certo != "000000" else "111111"


def semear(banco, cliente, email: str, finalidade: str, usuario_id: str | None = None) -> str:
    """Grava um desafio direto no banco (sem o limite de envio), põe o cookie dele no cliente e devolve o código certo."""
    token, codigo = f"tok-{time.time_ns()}", f"{time.time_ns() % 10**6:06d}"
    agora = time.time()
    banco.executar(
        "INSERT INTO desafios (token_hash, finalidade, email, nome, senha_hash, codigo_hash, expira, tentativas, enviado_em, usuario_id)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        auth._sha(token), finalidade, email, "Conta", auth.hash_senha(SENHA_NOVA) if finalidade == "senha" else None,
        auth._sha(codigo), agora + auth.CODIGO_VALIDADE, auth.CODIGO_TENTATIVAS, agora, usuario_id,
    )
    cliente.cookies.set(auth.COOKIE_DESAFIO, token)
    return codigo


def desafios_de_login(banco, email: str) -> int:
    return banco.um("SELECT COUNT(*) AS n FROM desafios WHERE email=? AND finalidade='login'", email)["n"]


def atacante_com_desafio_de_login(http, enviados) -> TestClient:
    """Quem tem a senha (o atacante) passa do 1º fator e fica com o cookie de um desafio de login que não consegue concluir."""
    atacante = de(http, IP_ATACANTE)
    assert atacante.post("/auth/login", json={"email": DONO, "senha": SENHA}).status_code == 202
    assert enviados[-1][0] == DONO
    return atacante


def dono_troca_a_senha(http, banco, enviados) -> None:
    dono = de(http, IP_DONO)
    entrar(dono, banco, "u1", DONO)
    assert dono.post("/auth/senha/trocar", json={"atual": SENHA, "nova": SENHA_NOVA}).status_code == 202
    r = dono.post("/auth/confirmar", json={"codigo": enviados[-1][1]})
    assert r.status_code == 200, r.text


# ---------- ARES-SEC-041 ----------

def test_trocar_a_senha_derruba_desafios_de_login_pendentes(api, enviados, monkeypatch):
    """O atacante (que tinha a senha) fica com um desafio de login; o dono troca a senha. O desafio morre: reenviar e
    /auth/codigo respondem 410, e nenhum e-mail novo sai."""
    http, _, banco = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    criar_conta(banco)
    atacante = atacante_com_desafio_de_login(http, enviados)
    assert desafios_de_login(banco, DONO) == 1
    antes = len(enviados)

    dono_troca_a_senha(http, banco, enviados)

    assert desafios_de_login(banco, DONO) == 0, "o desafio de login pendente sobreviveu à troca de senha"
    r = atacante.post("/auth/codigo/reenviar")
    assert r.status_code == 410 and r.json()["codigo"] == "expirado", (r.status_code, r.text)
    r = atacante.post("/auth/codigo", json={"codigo": errado(enviados[antes - 1][1])})
    assert r.status_code == 410 and r.json()["codigo"] == "expirado", (r.status_code, r.text)
    assert len(enviados) == antes + 1, "reenviar mandou código novo ao dono depois da troca (só o da própria troca era esperado)"


def test_trocar_o_email_derruba_desafios_de_login_pendentes(api, enviados, monkeypatch):
    """Mesma garantia na troca de e-mail: o desafio de login do endereço antigo não pode sobreviver (e sem conta nesse
    endereço, um código certo ali ainda cairia num erro 500, pois `existente` seria None)."""
    http, _, banco = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    criar_conta(banco)
    atacante = atacante_com_desafio_de_login(http, enviados)
    assert desafios_de_login(banco, DONO) == 1

    dono = de(http, IP_DONO)
    entrar(dono, banco, "u1", DONO)
    assert dono.post("/auth/email/trocar", json={"email": DESTINO, "senha": SENHA}).status_code == 202
    r = dono.post("/auth/confirmar", json={"codigo": enviados[-1][1]})
    assert r.status_code == 200 and r.json()["email"] == DESTINO, r.text

    assert desafios_de_login(banco, DONO) == 0, "o desafio de login do e-mail antigo sobreviveu à troca de e-mail"
    for rota, corpo in (("/auth/codigo/reenviar", None), ("/auth/codigo", {"codigo": "000000"})):
        r = atacante.post(rota, json=corpo) if corpo else atacante.post(rota)
        assert r.status_code == 410 and r.json()["codigo"] == "expirado", (rota, r.status_code, r.text)


def test_reenviar_recusa_desafio_vencido(api, enviados, monkeypatch):
    """ARES-QA-026: `reenviar` renovava um desafio já vencido (202 e e-mail novo). Vencido é 410, como em /auth/codigo."""
    http, _, banco = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    cliente = de(http, IP_ATACANTE)
    semear(banco, cliente, DONO, "login")
    banco.executar("UPDATE desafios SET expira=?, enviado_em=?", time.time() - 1, time.time() - 1000)
    r = cliente.post("/auth/codigo/reenviar")
    assert r.status_code == 410 and r.json()["codigo"] == "expirado", (r.status_code, r.text)
    # Texto decidido pelo dono: em `reenviar` o desafio vencido usa a mesma mensagem do caso sem desafio nessa rota.
    assert r.json()["descricao"] == "Entre de novo para receber outro código.", r.text
    assert enviados == [], "um desafio vencido não pode gerar e-mail novo"


def test_reenviar_desafio_vigente_continua_funcionando(api, enviados, monkeypatch):
    """Controle: a correção não pode quebrar o reenvio legítimo (desafio dentro da validade)."""
    http, _, banco = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    criar_conta(banco)
    atacante = atacante_com_desafio_de_login(http, enviados)  # aqui é o próprio dono pedindo; o fluxo é o mesmo
    assert atacante.post("/auth/codigo/reenviar").status_code == 202
    assert len(enviados) == 2


def test_trocar_a_senha_nao_apaga_desafios_de_outros_enderecos(api, enviados):
    """Controle contra exclusão larga demais: só os desafios de LOGIN do e-mail da conta caem."""
    http, _, banco = api
    criar_conta(banco)
    de_outro = de(http, IP_ATACANTE)
    semear(banco, de_outro, OUTRO, "login")
    semear(banco, de(http, IP_ATACANTE), DONO, "cadastro")
    dono_troca_a_senha(http, banco, enviados)
    assert desafios_de_login(banco, OUTRO) == 1
    assert banco.um("SELECT COUNT(*) AS n FROM desafios WHERE email=? AND finalidade='cadastro'", DONO)["n"] == 1


def test_o_teto_de_codigos_de_login_continua_cheio_depois_da_troca_de_senha(api, enviados):
    """Invariante SEC-002: apagar os desafios NÃO zera o teto absoluto de códigos de login errados do e-mail. Com o teto
    cheio (10 erros de dois desafios), o dono, mesmo com a senha nova, não ganha desafio novo até a janela passar."""
    http, _, banco = api
    criar_conta(banco)
    for _ in range(2):
        atacante = atacante_com_desafio_de_login(http, enviados)
        certo = enviados[-1][1]
        for _ in range(5):
            atacante.post("/auth/codigo", json={"codigo": errado(certo)})
    dono_troca_a_senha(http, banco, enviados)
    novo_login = de(http, "198.51.100.77").post("/auth/login", json={"email": DONO, "senha": SENHA_NOVA})
    assert novo_login.status_code == 429, (novo_login.status_code, novo_login.text)
    assert novo_login.json()["codigo"] == "muitas_tentativas"


# ---------- ARES-SEC-040 ----------

def _estourar_o_teto_de_email(http, banco, usuario_id: str, email_da_conta: str, destino: str) -> TestClient:
    """A conta `usuario_id` gasta os 10 chutes errados de troca de e-mail para `destino` (2 desafios x 5 chutes)."""
    cliente = de(http, IP_ATACANTE)
    entrar(cliente, banco, usuario_id, email_da_conta)
    for _ in range(2):
        certo = semear(banco, cliente, destino, "email", usuario_id=usuario_id)
        for _ in range(5):
            r = cliente.post("/auth/confirmar", json={"codigo": errado(certo)})
            assert r.status_code in (400, 429), r.text
    return cliente


def test_erros_de_troca_de_email_de_uma_conta_nao_travam_a_troca_de_outra_conta_para_o_mesmo_destino(api, enviados):
    """A conta A erra 10 códigos de troca para X. A conta B (outra pessoa, outro IP) troca para X e confirma o código CERTO: 200.
    E A, no 11º chute, continua recusada (o teto por conta não afrouxou)."""
    http, _, banco = api
    criar_conta(banco, "u1", DONO)
    criar_conta(banco, "u2", OUTRO)
    a = _estourar_o_teto_de_email(http, banco, "u1", DONO, DESTINO)

    b = de(http, IP_DONO)
    entrar(b, banco, "u2", OUTRO)
    certo_b = semear(banco, b, DESTINO, "email", usuario_id="u2")
    r = b.post("/auth/confirmar", json={"codigo": certo_b})
    assert r.status_code == 200, f"a conta B foi travada pelos erros da conta A: {r.status_code} {r.text}"
    assert banco.um("SELECT email FROM usuarios WHERE id='u2'")["email"] == DESTINO

    certo_a = semear(banco, a, DESTINO, "email", usuario_id="u1")
    r = a.post("/auth/confirmar", json={"codigo": errado(certo_a)})
    assert r.status_code == 429, (r.status_code, r.text)
    # e nem o código certo da própria A passa com o teto cheio (SEC-002: o teto da conta continua absoluto)
    certo_a = semear(banco, a, DESTINO, "email", usuario_id="u1")
    assert a.post("/auth/confirmar", json={"codigo": certo_a}).status_code == 429


def test_teto_de_troca_de_email_vale_por_conta_mesmo_trocando_o_destino(api, enviados):
    """SEC-002 é por (finalidade, conta): com a chave por destino, a mesma conta ganhava 10 chutes novos a cada endereço."""
    http, _, banco = api
    criar_conta(banco, "u1", DONO)
    a = _estourar_o_teto_de_email(http, banco, "u1", DONO, DESTINO)
    certo = semear(banco, a, "outro-destino@exemplo.test", "email", usuario_id="u1")
    r = a.post("/auth/confirmar", json={"codigo": errado(certo)})
    assert r.status_code == 429, f"teto por conta contornado trocando o destino: {r.status_code} {r.text}"


def test_teto_de_troca_de_senha_continua_por_conta(api, enviados):
    """Controle: a finalidade `senha` não muda (a chave já era a da própria conta)."""
    http, _, banco = api
    criar_conta(banco, "u1", DONO)
    cliente = de(http, IP_ATACANTE)
    entrar(cliente, banco, "u1", DONO)
    for _ in range(2):
        certo = semear(banco, cliente, DONO, "senha", usuario_id="u1")
        for _ in range(5):
            cliente.post("/auth/confirmar", json={"codigo": errado(certo)})
    certo = semear(banco, cliente, DONO, "senha", usuario_id="u1")
    assert cliente.post("/auth/confirmar", json={"codigo": errado(certo)}).status_code == 429
