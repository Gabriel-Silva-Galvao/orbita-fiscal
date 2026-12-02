"""PLAN-002 T3 (ARES-SEC-019 e restrição ARES-SEC-028): o cadastro, o reenvio e a troca de e-mail mandavam código para um
endereço escolhido pelo cliente sem limite de envios (só o reenvio esperava 60 s por desafio), então um anônimo inundava a
caixa de um terceiro e a tabela `desafios` crescia sem limpeza. Agora há um limite de envio por (destino normalizado, IP),
por IP e um teto por destino. Restrição de desenho (SEC-028): o teto por destino só vale para IP que JÁ pediu aquele
destino na janela, senão três pedidos de terceiros impediriam a vítima de criar a própria conta."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app import auth
from tests.conftest import entrar

SENHA = "senha-forte-1"


@pytest.fixture
def enviados(monkeypatch):
    """Caixa de entrada falsa: lista (e-mail, código) de tudo que a API tentou enviar, na ordem."""
    lista: list[tuple[str, str]] = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: lista.append((email, codigo)))
    return lista


def de(http, ip: str) -> TestClient:
    """Cliente com IP e cookies próprios (cada pessoa tem o seu navegador)."""
    return TestClient(http.app, client=(ip, 50000))


def cadastro(cliente, email: str):
    return cliente.post("/auth/cadastro", json={"nome": "Ana", "email": email, "senha": SENHA})


def criar_conta(banco, uid="u1", email="dono@exemplo.test") -> None:
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Dono', ?)", uid, email, auth.hash_senha(SENHA))


# ---------- SEC-019: limite de envio ----------

def test_cadastro_tem_limite_por_destino_e_ip(api, enviados):
    http, *_ = api
    respostas = [cadastro(http, "alvo@exemplo.test") for _ in range(4)]
    assert [r.status_code for r in respostas] == [202, 202, 202, 429], [r.status_code for r in respostas]
    assert respostas[3].json()["codigo"] == "muitos_envios"
    assert len(enviados) == 3, f"a API mandou {len(enviados)} códigos para um teto de 3"


def test_mais_etiqueta_e_pontos_do_gmail_contam_como_o_mesmo_destino(api, enviados):
    http, *_ = api
    variantes = ["vi.tima+1@gmail.com", "vitima+2@googlemail.com", "v.i.t.i.m.a@gmail.com", "vitima+4@gmail.com"]
    codigos = [cadastro(http, v).status_code for v in variantes]
    assert codigos == [202, 202, 202, 429], codigos
    assert [e for e, _ in enviados] == variantes[:3]  # o endereço enviado continua o digitado (PR-04)


def test_reenvio_conta_no_limite_de_envio(api, enviados, monkeypatch):
    http, *_ = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)  # tira a espera de 60 s: aqui só o limite de envios está em jogo
    assert cadastro(http, "alvo@exemplo.test").status_code == 202  # 1º envio
    assert http.post("/auth/codigo/reenviar").status_code == 202  # 2º
    assert http.post("/auth/codigo/reenviar").status_code == 202  # 3º
    r = http.post("/auth/codigo/reenviar")  # 4º
    assert r.status_code == 429 and r.json()["codigo"] == "muitos_envios", (r.status_code, r.json())
    assert len(enviados) == 3


def test_troca_de_email_conta_no_limite_de_envio(api, enviados):
    http, _, banco = api
    criar_conta(banco)
    entrar(http, banco, "u1", "dono@exemplo.test")
    codigos = [http.post("/auth/email/trocar", json={"email": "nova@exemplo.test", "senha": SENHA}).status_code for _ in range(4)]
    assert codigos == [202, 202, 202, 429], codigos
    assert len(enviados) == 3


def test_limite_por_ip_soma_destinos(api, enviados):
    http, *_ = api
    codigos = [cadastro(http, f"pessoa{i}@exemplo.test").status_code for i in range(21)]
    assert codigos == [202] * 20 + [429], codigos
    assert len(enviados) == 20


def test_desafio_vencido_e_apagado_no_proximo_desafio(api, enviados):
    http, _, banco = api
    assert cadastro(http, "velho@exemplo.test").status_code == 202
    banco.executar("UPDATE desafios SET expira = ?", time.time() - 1)  # o desafio acima venceu
    assert cadastro(de(http, "203.0.113.50"), "novo@exemplo.test").status_code == 202
    restantes = [l["email"] for l in banco.todos("SELECT email FROM desafios")]
    assert restantes == ["novo@exemplo.test"], restantes


# ---------- SEC-028: o limite não pode ser arma contra a vítima ----------

def test_terceiros_nao_impedem_o_cadastro_da_vitima(api, enviados):
    """Quatro IPs de terceiros pedem 3 códigos cada um para o e-mail da vítima (12 pedidos): o teto por destino é
    atingido e os IPs deles são recusados (o controle existe). Mesmo assim, a vítima, de um IP que nunca pediu aquele
    destino, recebe o código e cria a conta."""
    http, _, banco = api
    alvo = "vitima@exemplo.test"
    recusas = 0
    for n in range(4):
        atacante = de(http, f"198.51.100.{n + 1}")
        for _ in range(3):
            recusas += cadastro(atacante, alvo).status_code == 429
    assert recusas >= 1, "nenhum pedido de terceiro foi recusado: o teto por destino não existe"

    vitima = de(http, "203.0.113.200")
    antes = len(enviados)
    r = cadastro(vitima, alvo)
    assert r.status_code == 202, (r.status_code, r.json())
    assert len(enviados) == antes + 1 and enviados[-1][0] == alvo
    assert vitima.post("/auth/codigo", json={"codigo": enviados[-1][1]}).status_code == 200
    assert banco.um("SELECT 1 FROM usuarios WHERE email=?", alvo)


def test_teto_por_destino_recusa_ip_que_ja_pediu(api, enviados):
    """O teto (10 por hora) existe: depois de 10 pedidos de 10 IPs diferentes, um IP que já pediu aquele destino
    é recusado, embora ainda esteja abaixo dos 3 do par (destino, IP)."""
    http, *_ = api
    alvo = "alvo@exemplo.test"
    clientes = [de(http, f"198.51.100.{n + 1}") for n in range(10)]
    assert [cadastro(c, alvo).status_code for c in clientes] == [202] * 10  # cada IP é "novo": todos passam
    r = cadastro(clientes[0], alvo)  # este IP já pediu: o teto vale
    assert r.status_code == 429 and r.json()["codigo"] == "muitos_envios", (r.status_code, r.json())
    assert cadastro(de(http, "203.0.113.77"), alvo).status_code == 202  # um IP novo ainda é atendido


def test_cadastros_nao_contam_no_login(api, enviados):
    """Cadastros de um IP para o e-mail do dono esgotam o limite de ENVIO desse IP, mas o login do dono, do mesmo IP,
    com a senha certa, continua passando: os contadores são separados."""
    http, _, banco = api
    criar_conta(banco)
    codigos = [cadastro(http, "dono@exemplo.test").status_code for _ in range(20)]
    assert codigos[3:] == [429] * 17, codigos  # o limite de envio existe e foi atingido (os 3 primeiros dão 409)
    r = http.post("/auth/login", json={"email": "dono@exemplo.test", "senha": SENHA})
    assert r.status_code == 202, (r.status_code, r.json())
