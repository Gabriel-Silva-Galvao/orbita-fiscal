"""Passo 6 da preparação: o reembolso vira pedido em análise, decidido pela equipe ou aprovado por prazo."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import rotinas
from app.servicos import assinaturas
from app.servicos.base import Ator, ErroDeNegocio
from tests.conftest import entrar
from tests.test_billing import CARTAO, assinar

FIN = Ator("equipe", "e1", papel="financeiro", motivo="conferido")


def _pedido(api):
    http, _, banco = api
    entrar(http, banco)
    dados = assinar(http, "cartao", cartao=CARTAO).json()
    assert http.post("/billing/assinatura/reembolso", json={"motivo": "caro"}).status_code == 202
    return http, banco, dados, http.get("/billing/assinatura").json()["reembolso_pedido"]["id"]


def test_prazo_de_analise_em_dias_uteis():
    sexta = date(2026, 11, 27)
    assert assinaturas.dias_uteis_depois(sexta, 2) == date(2026, 12, 1)  # segunda e terça
    assert assinaturas.dias_uteis_depois(date(2026, 11, 30), 2) == date(2026, 12, 2)


def test_em_analise_trava_cancelar_trocar_forma_e_pedir_de_novo(api):
    http, banco, _, _ = _pedido(api)
    assert http.delete("/billing/assinatura").json()["detail"]["codigo"] == "reembolso_em_analise"
    assert http.put("/billing/assinatura/forma", json={"forma": "pix"}).json()["detail"]["codigo"] == "reembolso_em_analise"
    assert http.post("/billing/assinatura/reembolso").json()["detail"]["codigo"] == "reembolso_em_analise"
    # evento atrasado do Asaas não devolve o acesso durante a análise
    a = banco.um("SELECT subscription_id FROM assinaturas")
    assinaturas.mudar_status(banco, a["subscription_id"], "ativo")
    assert banco.um("SELECT status_acesso FROM assinaturas")["status_acesso"] == "reembolso_em_analise"


def test_aprovar_estorna_e_encerra(api):
    http, banco, dados, pid = _pedido(api)
    r = assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pid, aprovar=True)
    assert r["cobrancas_estornadas"] == [dados["cobrancas"][0]["id"]]
    a = http.get("/billing/assinatura").json()
    assert a["status_acesso"] == "reembolsado" and a["reembolso_pedido"]["situacao"] == "aprovado"
    linha = banco.um("SELECT acao FROM auditoria ORDER BY id DESC LIMIT 1")
    assert linha["acao"] == "reembolso_aprovado"
    assert banco.um("SELECT COUNT(*) AS n FROM emails_saida WHERE tipo='reembolso'")["n"] == 2  # recebido e aprovado


def test_recusar_exige_motivo_da_lista_e_devolve_o_acesso(api):
    http, banco, _, pid = _pedido(api)
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pid, aprovar=False, motivo_recusa="usou demais")
    assert e.value.codigo == "motivo_recusa"
    assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pid, aprovar=False, motivo_recusa="indicio_de_fraude")
    a = http.get("/billing/assinatura").json()
    assert a["status_acesso"] == "ativo" and a["tem_acesso"] is True
    assert a["reembolso_pedido"]["motivo_recusa_texto"].startswith("O pagamento tem indício")
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pid, aprovar=True)
    assert e.value.codigo == "ja_decidido"


def test_cliente_nao_decide_e_equipe_precisa_de_motivo(api):
    http, banco, _, pid = _pedido(api)
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(banco, http.app.state.asaas, Ator.cliente("u1"), pid, aprovar=True)
    assert e.value.codigo == "so_equipe"
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(banco, http.app.state.asaas, Ator("equipe", "e1", papel="financeiro"), pid, aprovar=True)
    assert e.value.codigo == "motivo_obrigatorio"
    assert banco.um("SELECT situacao FROM pedidos_reembolso")["situacao"] == "em_analise"


def test_rotina_aprova_por_prazo(api):
    http, banco, _, pid = _pedido(api)
    asaas = http.app.state.asaas
    prazo = date.fromisoformat(banco.um("SELECT prazo FROM pedidos_reembolso")["prazo"])
    assert assinaturas.aprovar_vencidos(banco, asaas, prazo) == {"aprovados": 0, "falhas": 0}  # no dia do prazo, ainda não
    assert assinaturas.aprovar_vencidos(banco, asaas, prazo + timedelta(days=1)) == {"aprovados": 1, "falhas": 0}
    p = banco.um("SELECT situacao, decidido_por_tipo, decidido_por_id FROM pedidos_reembolso")
    assert p == {"situacao": "aprovado", "decidido_por_tipo": "sistema", "decidido_por_id": "aprovado por prazo"}
    # pela rotina agendada também (sem nada vencido, não faz nada)
    assert rotinas.reembolsos_vencidos(banco, 0, asaas=asaas) == {"aprovados": 0, "falhas": 0}
