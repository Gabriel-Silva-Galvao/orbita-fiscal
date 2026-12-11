"""PLAN-002 / T9 (ARES-QA-013 e ARES-QA-020): o webhook do Asaas nunca responde 500 a entrada inesperada.

Token com bytes fora do ASCII -> 401 (antes: TypeError em hmac.compare_digest); corpo que não é JSON, que não é objeto,
ou com tipos errados em `id`, `event`, `payment`, `subscription` e `payment.subscription` -> 400 `evento_invalido`.
Um evento recusado por formato NÃO pode queimar o id em `eventos_webhook` (o Asaas reenvia o evento certo depois).
"""
from __future__ import annotations

import json

import pytest

from app.config import get_settings
from app.servicos import assinaturas
from tests.conftest import entrar
from tests.test_billing import assinar

TOKEN = get_settings().asaas_webhook_token
JSON_CT = {"content-type": "application/json"}


def _post(http, corpo: bytes | dict, token: str | bytes | None = TOKEN):
    headers = dict(JSON_CT)
    if token is not None:
        headers["asaas-access-token"] = token
    conteudo = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode()
    return http.post("/webhooks/asaas", content=conteudo, headers=headers)


def _codigo(r) -> str:
    return r.json()["detail"]["codigo"]


# ---------- QA-013: token e corpo ----------
def test_ares_qa_013_token_com_bytes_nao_ascii_responde_401(api):
    http, *_ = api
    r = _post(http, {"id": "e1", "event": "PAYMENT_RECEIVED"}, token=b"\xe9" * 40)
    assert r.status_code == 401 and _codigo(r) == "token_invalido"


def test_ares_qa_013_token_nao_ascii_de_tamanho_igual_ao_esperado_tambem_responde_401(api):
    http, *_ = api
    r = _post(http, {"id": "e1", "event": "PAYMENT_RECEIVED"}, token=b"\xc3\xa9" * (len(TOKEN) // 2) + b"x" * (len(TOKEN) % 2))
    assert r.status_code == 401


@pytest.mark.parametrize("corpo", [b"[1,2]", b"nao-e-json", b'"s"', b"", b"null", b"123", b"\xff\xfe\x00", b'{"id": '])
def test_ares_qa_013_corpo_que_nao_e_objeto_json_responde_400(api, corpo):
    http, *_ = api
    r = _post(http, corpo)
    assert r.status_code == 400, r.text
    assert _codigo(r) == "evento_invalido"


@pytest.mark.parametrize("campos", [
    {"id": [1], "event": "PAYMENT_RECEIVED"},
    {"id": {"a": 1}, "event": "PAYMENT_RECEIVED"},
    {"id": 7, "event": "PAYMENT_RECEIVED"},
    {"id": "e1", "event": ["PAYMENT_RECEIVED"]},
    {"id": "e1", "event": {"a": 1}},
    {"id": "e1", "event": 5},
])
def test_ares_qa_013_id_e_evento_precisam_ser_texto(api, campos):
    http, *_ = api
    r = _post(http, campos)
    assert r.status_code == 400, r.text
    assert _codigo(r) == "evento_invalido"


# ---------- QA-020: tipos de payment / subscription ----------
@pytest.mark.parametrize("payment", [[1], "texto", 5, True, []])
def test_ares_qa_020_payment_que_nao_e_objeto_responde_400(api, payment):
    http, *_ = api
    r = _post(http, {"id": "e1", "event": "PAYMENT_CONFIRMED", "payment": payment})
    assert r.status_code == 400, r.text
    assert _codigo(r) == "evento_invalido"


@pytest.mark.parametrize("assinatura", [[1], "texto", 5, True, []])
def test_ares_qa_020_subscription_que_nao_e_objeto_responde_400(api, assinatura):
    http, *_ = api
    r = _post(http, {"id": "e1", "event": "SUBSCRIPTION_DELETED", "subscription": assinatura})
    assert r.status_code == 400, r.text
    assert _codigo(r) == "evento_invalido"


@pytest.mark.parametrize("sid", [[1], {"a": 1}, 5, True, ["sub_1"]])
def test_ares_qa_020_payment_subscription_que_nao_e_texto_responde_400(api, sid):
    http, *_ = api
    r = _post(http, {"id": "e1", "event": "PAYMENT_CONFIRMED", "payment": {"subscription": sid}})
    assert r.status_code == 400, r.text
    assert _codigo(r) == "evento_invalido"


def test_ares_qa_020_subscription_id_que_nao_e_texto_responde_400(api):
    http, *_ = api
    r = _post(http, {"id": "e1", "event": "SUBSCRIPTION_DELETED", "subscription": {"id": ["sub_1"]}})
    assert r.status_code == 400, r.text


def test_ares_qa_020_aplicar_evento_ignora_tipos_errados_sem_levantar_excecao(api):
    """Defesa em profundidade: mesmo chamado direto (sem a rota), o serviço não quebra com `subscription` não-texto."""
    _, _, banco = api
    for sid in ([1], {"a": 1}, 5, True):
        assinaturas.aplicar_evento(banco, "PAYMENT_CONFIRMED", {"subscription": sid}, {})
        assinaturas.aplicar_evento(banco, "SUBSCRIPTION_DELETED", {}, {"id": sid})


@pytest.mark.parametrize("data", [[1], {"a": 1}, 5, True, "isto-nao-e-data", "2026-13-45"])
def test_ares_qa_020_payment_date_que_nao_e_data_responde_400_e_nao_grava_lixo(api, data):
    """`paymentDate` vira `primeira_paga_em`; um valor que não é data iria quebrar o reembolso da conta depois (500)."""
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "pix").json()["assinatura_id"]
    r = _post(http, {"id": "e-data", "event": "PAYMENT_RECEIVED", "payment": {"subscription": sid, "paymentDate": data}})
    assert r.status_code == 400, r.text
    assert banco.um("SELECT primeira_paga_em FROM assinaturas")["primeira_paga_em"] is None
    assert banco.um("SELECT COUNT(*) AS n FROM eventos_webhook WHERE id = 'e-data'")["n"] == 0


# ---------- o que não pode mudar ----------
def test_evento_recusado_por_formato_nao_queima_o_id(api):
    http, _, banco = api
    ruim = _post(http, {"id": "e-queimado", "event": "PAYMENT_CONFIRMED", "payment": [1]})
    assert ruim.status_code == 400
    assert banco.um("SELECT COUNT(*) AS n FROM eventos_webhook WHERE id = 'e-queimado'")["n"] == 0
    certo = _post(http, {"id": "e-queimado", "event": "PAYMENT_CONFIRMED", "payment": {"subscription": "sub_que_nao_existe"}})
    assert certo.status_code == 200 and certo.json().get("duplicado") is None


def test_evento_valido_continua_liberando_o_acesso_e_repetido_e_duplicado(api):
    http, store, banco = api
    entrar(http, banco)
    dados = assinar(http, "pix").json()
    sid = dados["assinatura_id"]
    # PLAN-015 C6 (Q-02 b): o pagamento tem de estar confirmado NO ASAAS; a simulação não entrega o webhook, o evento é só o postado aqui.
    store.enviar = lambda *a: 200
    r0 = http.post(f"/asaas-sim/v3/sandbox/payment/{dados['cobrancas'][0]['id']}/confirm", headers={"access_token": get_settings().asaas_api_key})
    assert r0.status_code == 200, r0.text
    corpo = {"id": "evt_ok", "event": "PAYMENT_RECEIVED", "payment": {"subscription": sid, "paymentDate": "2026-11-30"}}
    r = _post(http, corpo)
    assert r.status_code == 200 and r.json()["evento"] == "PAYMENT_RECEIVED"
    assert http.get("/billing/assinatura").json()["status_acesso"] == "ativo"
    assert _post(http, corpo).json() == {"ok": True, "duplicado": True}


def test_evento_sem_payment_nem_subscription_continua_aceito(api):
    http, *_ = api
    assert _post(http, {"id": "e-vazio", "event": "PAYMENT_CREATED"}).status_code == 200
    assert _post(http, {"id": "e-nulos", "event": "PAYMENT_CREATED", "payment": None, "subscription": None}).status_code == 200
