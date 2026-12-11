"""PLAN-002 / T7 (ARES-SEC-021, parte que não depende da política; ARES-QA-022): o histórico de reembolsos não se perde.

- Assinar de novo (depois de cancelar ou de um reembolso) substitui a linha de `assinaturas` (PK `usuario_id`); a linha
  anterior vai para `assinaturas_anteriores` na mesma transação, com o `reembolso_em` e o `subscription_id`.
- O pedido de reembolso guarda o `subscription_id` da assinatura a que se refere.
- `PAYMENT_REFUNDED` vindo do Asaas sem pedido nosso (reembolso feito pelo painel do Asaas) grava um pedido
  `origem='externo'`, aprovado, para o histórico ficar completo.

Não muda quem pode pedir reembolso (a política é a T8, bloqueada até a decisão do dono).
"""
from __future__ import annotations

import itertools

from app.config import get_settings
from app.servicos import assinaturas
from app.servicos.base import Ator
from tests.conftest import entrar
from tests.test_billing import CARTAO, assinar

TOKEN = get_settings().asaas_webhook_token
FIN = Ator("equipe", "e1", papel="financeiro", motivo="conferido")
_ids = itertools.count(1)


def _estornar_no_asaas(http, nome: str, sid: str) -> None:
    """PLAN-015 C6 (Q-02 b): o corpo do evento só dispara a leitura; o reembolso tem de existir NO ASAAS (na simulação) para mudar o acesso."""
    if nome != "PAYMENT_REFUNDED":
        return
    asaas = http.app.state.asaas
    try:
        cobrancas = asaas.cobrancas_da_assinatura(sid)
    except Exception:  # assinatura que não existe no Asaas: o evento fica sem efeito
        return
    for cob in cobrancas:
        if cob["status"] in ("CONFIRMED", "RECEIVED"):
            asaas.estornar(cob["id"])


def _evento(http, nome: str, sid: str):
    _estornar_no_asaas(http, nome, sid)
    return http.post(
        "/webhooks/asaas",
        json={"id": f"evt_hist_{next(_ids)}", "event": nome, "payment": {"subscription": sid, "paymentDate": "2026-11-30"}},
        headers={"asaas-access-token": TOKEN},
    )


def _assinatura_reembolsada(api):
    """Assina no cartão, pede o reembolso e a equipe aprova. Devolve (http, banco, subscription_id, pedido_id)."""
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    assert http.post("/billing/assinatura/reembolso", json={"motivo": "caro"}).status_code == 202
    pid = banco.um("SELECT id FROM pedidos_reembolso")["id"]
    assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pid, aprovar=True)
    assert http.get("/billing/assinatura").json()["status_acesso"] == "reembolsado"
    return http, banco, sid, pid


# ---------- SEC-021: o histórico não é apagado ao assinar de novo ----------
def test_assinar_de_novo_nao_apaga_a_assinatura_reembolsada(api):
    http, banco, sid_antiga, pid = _assinatura_reembolsada(api)
    nova = assinar(http, "pix", plano="ouro")
    assert nova.status_code == 201, nova.text
    sid_nova = nova.json()["assinatura_id"]
    assert sid_nova != sid_antiga

    # a linha viva é a nova ...
    assert banco.um("SELECT subscription_id, plano, reembolso_em FROM assinaturas WHERE usuario_id = 'u1'") == {
        "subscription_id": sid_nova, "plano": "ouro", "reembolso_em": None}
    # ... e a antiga continua consultável, com o reembolso
    [antiga] = banco.todos("SELECT * FROM assinaturas_anteriores WHERE usuario_id = 'u1'")
    assert antiga["subscription_id"] == sid_antiga
    assert antiga["plano"] == "prata" and antiga["forma"] == "cartao" and antiga["status_acesso"] == "reembolsado"
    assert antiga["reembolso_em"] and antiga["primeira_paga_em"] and antiga["criada_em"] and antiga["final_cartao"] == "4444"
    assert antiga["arquivada_em"]
    # o pedido aprovado continua em pedidos_reembolso, ligado à assinatura antiga
    [pedido] = banco.todos("SELECT id, situacao, subscription_id, origem FROM pedidos_reembolso WHERE usuario_id = 'u1'")
    assert pedido == {"id": pid, "situacao": "aprovado", "subscription_id": sid_antiga, "origem": "cliente"}


def test_assinar_de_novo_arquiva_tambem_uma_assinatura_cancelada(api):
    http, _, banco = api
    entrar(http, banco)
    sid_antiga = assinar(http, "pix").json()["assinatura_id"]
    assert http.delete("/billing/assinatura").status_code == 200  # nunca paga: encerra na hora
    assert banco.um("SELECT status_acesso FROM assinaturas")["status_acesso"] == "cancelado"
    sid_nova = assinar(http, "boleto").json()["assinatura_id"]
    [antiga] = banco.todos("SELECT subscription_id, status_acesso, cancelada_em, forma FROM assinaturas_anteriores")
    assert antiga["subscription_id"] == sid_antiga and antiga["status_acesso"] == "cancelado" and antiga["cancelada_em"]
    assert antiga["forma"] == "pix"
    assert banco.um("SELECT subscription_id FROM assinaturas")["subscription_id"] == sid_nova


def test_cada_assinatura_substituida_vira_uma_linha_do_historico(api):
    http, _, banco = api
    entrar(http, banco)
    sids = []
    for forma in ("pix", "boleto", "pix"):
        sids.append(assinar(http, forma).json()["assinatura_id"])
        assert http.delete("/billing/assinatura").status_code == 200
    assinar(http, "pix")
    arquivadas = [r["subscription_id"] for r in banco.todos("SELECT subscription_id FROM assinaturas_anteriores ORDER BY id")]
    assert arquivadas == sids


def test_primeira_assinatura_nao_arquiva_nada(api):
    http, _, banco = api
    entrar(http, banco)
    assert assinar(http, "pix").status_code == 201
    assert banco.todos("SELECT * FROM assinaturas_anteriores") == []


def test_assinar_recusado_nao_arquiva_a_assinatura_anterior(api):
    """Se a nova contratação falha (cartão recusado), a linha antiga fica onde está e nada é arquivado."""
    http, banco, sid_antiga, _ = _assinatura_reembolsada(api)
    r = assinar(http, "cartao", cartao={**CARTAO, "numero": "5184019740373151"})
    assert r.status_code == 400
    assert banco.um("SELECT subscription_id FROM assinaturas")["subscription_id"] == sid_antiga
    assert banco.todos("SELECT * FROM assinaturas_anteriores") == []


def test_assinante_ativo_continua_sem_poder_assinar_de_novo(api):
    """Regressão do comportamento atual: o histórico não abre a porta para duas assinaturas vivas."""
    http, _, banco = api
    entrar(http, banco)
    assinar(http, "pix")
    r = assinar(http, "boleto")
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "ja_assinante"
    assert banco.todos("SELECT * FROM assinaturas_anteriores") == []


def test_pedido_de_reembolso_guarda_a_assinatura_a_que_se_refere(api):
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    assert http.post("/billing/assinatura/reembolso").status_code == 202
    assert banco.um("SELECT subscription_id, origem, situacao FROM pedidos_reembolso") == {
        "subscription_id": sid, "origem": "cliente", "situacao": "em_analise"}


# ---------- QA-022: reembolso feito pelo painel do Asaas ----------
def test_reembolso_pelo_painel_do_asaas_entra_no_historico(api):
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    assert _evento(http, "PAYMENT_REFUNDED", sid).status_code == 200
    # o comportamento atual continua: o acesso é encerrado
    assert http.get("/billing/assinatura").json()["status_acesso"] == "reembolsado"
    [p] = banco.todos("SELECT * FROM pedidos_reembolso WHERE usuario_id = 'u1'")
    assert p["origem"] == "externo" and p["situacao"] == "aprovado" and p["subscription_id"] == sid
    assert p["status_anterior"] == "ativo" and p["decidido_em"]
    assert (p["decidido_por_tipo"], p["decidido_por_id"]) == ("sistema", "webhook_asaas")
    assert banco.um("SELECT COUNT(*) AS n FROM historico_conta WHERE usuario_id = 'u1' AND acao = 'reembolso_externo'")["n"] == 1


def test_reembolso_externo_repetido_nao_duplica_o_pedido(api):
    """O Asaas manda um PAYMENT_REFUNDED por cobrança estornada: duas cobrancas, um só pedido externo."""
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    assert _evento(http, "PAYMENT_REFUNDED", sid).status_code == 200
    assert _evento(http, "PAYMENT_REFUNDED", sid).status_code == 200
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 1


def test_reembolso_aprovado_por_nos_nao_gera_pedido_externo(api):
    """Depois de aprovar, o estorno volta do Asaas como PAYMENT_REFUNDED: é o nosso, não um reembolso externo."""
    http, banco, sid, pid = _assinatura_reembolsada(api)
    assert _evento(http, "PAYMENT_REFUNDED", sid).status_code == 200
    assert banco.todos("SELECT id, origem, situacao FROM pedidos_reembolso") == [{"id": pid, "origem": "cliente", "situacao": "aprovado"}]


def test_reembolso_externo_durante_a_analise_nao_mexe_no_pedido_aberto(api):
    """Não piora o que já existe: com pedido em análise, o evento segue sendo ignorado (acesso suspenso, pedido aberto)."""
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    assert http.post("/billing/assinatura/reembolso").status_code == 202
    assert _evento(http, "PAYMENT_REFUNDED", sid).status_code == 200
    assert banco.todos("SELECT situacao, origem FROM pedidos_reembolso") == [{"situacao": "em_analise", "origem": "cliente"}]
    assert banco.um("SELECT status_acesso FROM assinaturas")["status_acesso"] == "reembolso_em_analise"


def test_evento_de_reembolso_para_assinatura_desconhecida_nao_grava_nada(api):
    http, _, banco = api
    assert _evento(http, "PAYMENT_REFUNDED", "sub_que_nao_existe").status_code == 200
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 0


def test_outros_eventos_nao_geram_pedido_externo(api):
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    for nome in ("PAYMENT_CONFIRMED", "PAYMENT_OVERDUE", "SUBSCRIPTION_DELETED"):
        assert _evento(http, nome, sid).status_code == 200
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 0


def test_reembolso_externo_e_depois_assinar_de_novo_preserva_os_dois_registros(api):
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "cartao", cartao=CARTAO).json()["assinatura_id"]
    _evento(http, "PAYMENT_REFUNDED", sid)
    sid2 = assinar(http, "pix").json()["assinatura_id"]
    assert [r["subscription_id"] for r in banco.todos("SELECT subscription_id FROM assinaturas_anteriores")] == [sid]
    assert banco.um("SELECT subscription_id, origem FROM pedidos_reembolso") == {"subscription_id": sid, "origem": "externo"}
    assert sid2 != sid
