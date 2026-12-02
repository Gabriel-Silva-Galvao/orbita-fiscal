"""PLAN-002 T4 (ARES-SEC-020): o limite de senhas erradas do login usava só o e-mail como chave, então 10 senhas erradas de
QUALQUER pessoa trancavam o dono por 15 minutos (renovável: bloqueio dirigido de conta). Agora a chave dura é (e-mail, IP)
e o teto por e-mail (50) só recusa um IP que já falhou para aquele e-mail: falhas de outro IP nunca bloqueiam o dono.
O cadastro e o login têm contadores separados (um limite não alimenta o outro).

O scrypt é trocado por uma comparação direta nestes testes: eles medem a regra de limite, não a função de hash (o teste
de 30 threads com scrypt de verdade está em test_limitador_atomico.py)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import auth

SENHA = "senha-forte-1"
EMAIL = "dono@exemplo.test"


@pytest.fixture(autouse=True)
def _rapido(monkeypatch):
    monkeypatch.setattr(auth, "confere_senha", lambda senha, guardado: senha == SENHA)
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: None)


@pytest.fixture
def dono(api):
    http, _, banco = api
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', ?, 'Dono', 'x')", EMAIL)
    return http


def de(http, ip: str) -> TestClient:
    return TestClient(http.app, client=(ip, 50000))


def errar(cliente, vezes: int, email: str = EMAIL) -> list[int]:
    return [cliente.post("/auth/login", json={"email": email, "senha": "errada-123"}).status_code for _ in range(vezes)]


def entrar(cliente, email: str = EMAIL):
    return cliente.post("/auth/login", json={"email": email, "senha": SENHA})


def test_falhas_de_outro_ip_nao_bloqueiam_o_dono(dono):
    atacante, dono_ip = de(dono, "198.51.100.1"), de(dono, "203.0.113.10")
    assert errar(atacante, 10) == [401] * 10
    assert entrar(atacante).status_code == 429  # o IP do atacante continua bloqueado
    r = entrar(dono_ip)
    assert r.status_code == 202, (r.status_code, r.json())  # o dono, de outro IP, entra


def test_acima_do_teto_ip_limpo_ainda_entra(dono):
    """6 IPs x 10 senhas erradas (60 > teto de 50): o dono, de um IP que nunca falhou, ainda recebe o código."""
    for n in range(6):
        errar(de(dono, f"198.51.100.{n + 1}"), 10)
    r = entrar(de(dono, "203.0.113.10"))
    assert r.status_code == 202, (r.status_code, r.json())


def test_acima_do_teto_ip_sujo_recebe_429(dono):
    """Depois do teto por e-mail, só um IP que já falhou para aquele e-mail é recusado (mesmo abaixo dos 10 do par);
    um IP limpo continua sendo avaliado e entra com a senha certa."""
    sujo = de(dono, "203.0.113.99")
    assert errar(sujo, 1) == [401]  # 1 falha, longe dos 10 do par (e-mail, IP)
    for n in range(5):  # + 50 falhas de outros IPs: o teto por e-mail (50) fica cheio
        errar(de(dono, f"198.51.100.{n + 1}"), 10)
    r = entrar(sujo)
    assert r.status_code == 429 and r.json()["codigo"] == "muitas_tentativas", (r.status_code, r.json())
    assert entrar(de(dono, "203.0.113.10")).status_code == 202  # IP limpo, mesmo acima do teto


def test_mesmo_ip_continua_bloqueado_apos_10(dono):
    """Regressão do comportamento atual (test_auth.py::test_muitas_senhas_erradas_bloqueiam): mesmo IP, 10 erros, nem a
    senha certa passa."""
    cliente = de(dono, "198.51.100.1")
    assert errar(cliente, 10) == [401] * 10
    assert entrar(cliente).status_code == 429


def test_falhas_de_login_nao_contam_no_cadastro(api):
    """10 senhas erradas de um IP para um e-mail não gastam o limite de ENVIO de código do mesmo IP e e-mail."""
    http, *_ = api
    cliente = de(http, "198.51.100.1")
    assert errar(cliente, 10, "novo@exemplo.test") == [401] * 10
    r = cliente.post("/auth/cadastro", json={"nome": "Ana", "email": "novo@exemplo.test", "senha": SENHA})
    assert r.status_code == 202, (r.status_code, r.json())
