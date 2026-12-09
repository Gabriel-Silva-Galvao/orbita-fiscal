"""PLAN-014 C1 / ARES-SEC-050: um estorno "não confirmado" (ou ainda "em curso") de um pedido A conta como reembolso anterior do mesmo CPF/CNPJ.

Antes: `_JA_TEVE_REEMBOLSO_APROVADO` (e `_tem_reembolso_aprovado`) só contava `situacao = 'aprovado'`, e `marcar_nao_confirmado` não marcava os irmãos.
Com o dinheiro de A possivelmente já fora (`em_analise`, `decisao_pendente = 'aprovar'`, `decisao_estado IN ('em_curso','nao_confirmado')`),
a rotina por prazo estornava e aprovava o pedido B do mesmo documento sem revisão manual, e a SEC-049 só marcava B quando A fosse concluído.

S50-1, S50-2 e S50-3 falham sem a correção; S50-4 e S50-5 são guardas (passam antes e depois). Dados fictícios, Asaas falso, banco temporário, sem rede."""
from __future__ import annotations

import email
import time
import uuid
from datetime import date

import pytest

from app import rotinas
from app.asaas.client import AsaasError
from app.servicos import assinaturas, decisao_reembolso, reembolsos_equipe
from app.servicos.base import Ator

from .helpers_plan012 import P, novo_mundo, semear_cliente, semear_pedido
from .test_corridas_plan013 import AsaasPorAssinatura

APROVAR = {"acao": "aprovar", "motivo": "Pagamento conferido no Asaas"}
CPF_PONTUADO = "529.982.247-25"
CPF_DIGITOS = "52998224725"
HOJE = date(2026, 12, 7)


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: HOJE)


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def fin(m):
    h = m.http("financeiro", "suporte")
    m.reautenticar(h)
    return h


def sem_resposta() -> AsaasError:
    return AsaasError(504, [{"code": "asaas_sem_resposta", "description": "O Asaas não respondeu a tempo."}], ambiguo=True)


def recusa_certa() -> AsaasError:
    return AsaasError(422, [{"code": "invalid_action", "description": "Cobrança não pode ser estornada."}], ambiguo=False)


def _dupla(m, doc_a: str = CPF_PONTUADO, doc_b: str = CPF_DIGITOS, prazo: str = "2026-12-01") -> dict:
    """Duas contas com pedido em análise (acesso suspenso, como `reembolsar` deixa), os dois vencidos e nascidos com `revisao_manual = 0`."""
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc=doc_a)
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc=doc_b)
    for c in (a, b):
        m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    pa = semear_pedido(m, a, prazo=prazo)
    pb = semear_pedido(m, b, prazo=prazo)
    return {"a": a, "b": b, "pa": pa, "pb": pb}


def marcador(m, pid: int) -> int:
    return m.banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"]


def pedido(m, pid: int) -> dict:
    return m.banco.um("SELECT * FROM pedidos_reembolso WHERE id = ?", pid)


def emails_para(m, destino: str) -> list[dict]:
    return m.banco.todos("SELECT destino, assunto FROM emails_saida WHERE destino = ? ORDER BY id", destino)


def corpo_do_ultimo_email(m, destino: str) -> tuple[str, str]:
    linha = m.banco.todos("SELECT assunto, mensagem FROM emails_saida WHERE destino = ? ORDER BY id DESC LIMIT 1", destino)[0]
    msg = email.message_from_bytes(bytes(linha["mensagem"]))
    return linha["assunto"], msg.get_payload(decode=True).decode("utf-8")


def _pedir_pelo_portal(m, cliente: dict) -> int:
    """O cliente pede o reembolso pelo serviço do Portal (`reembolsar`): conta ativa com a primeira cobrança paga hoje."""
    m.banco.executar("UPDATE assinaturas SET primeira_paga_em = ? WHERE usuario_id = ?", date.today().isoformat(), cliente["id"])
    assinaturas.reembolsar(m.banco, m.asaas, Ator.cliente(cliente["id"]), cliente["id"], motivo="caro")
    return m.banco.um("SELECT id FROM pedidos_reembolso WHERE usuario_id = ? ORDER BY id DESC LIMIT 1", cliente["id"])["id"]


# ------------------------------------------------------------------------------------------------ S50-1: pela rotina

def test_ares_sec_050_estorno_parcial_pela_rotina_nao_deixa_aprovar_o_irmao_do_mesmo_documento(m):
    d = _dupla(m)
    asaas = AsaasPorAssinatura()
    asaas.plano_estorno = [("depois", sem_resposta())]  # A: o Asaas estornou e a resposta se perdeu
    emails_b_antes = emails_para(m, "bia@exemplo.com.br")

    feito = assinaturas.aprovar_vencidos(m.banco, asaas, HOJE)  # A (id menor) é processado primeiro; B vence na mesma rodada

    assert pedido(m, d["pa"])["situacao"] == "em_analise" and pedido(m, d["pa"])["decisao_estado"] == "nao_confirmado"
    assert pedido(m, d["pb"])["situacao"] == "em_analise", "B foi aprovado pela rotina sem revisão manual (SEC-050)"
    assert marcador(m, d["pb"]) == 1
    assert feito["aprovados"] == 0
    assert asaas.tentativas_estorno == ["pay_ana_1"]  # nenhum estorno de B
    assert emails_para(m, "bia@exemplo.com.br") == emails_b_antes  # nenhum e-mail novo para B


# ------------------------------------------------------------------------------------------------ S50-2: pela rota da equipe

def test_ares_sec_050_nao_confirmado_pela_equipe_marca_o_irmao_e_o_detalhe_mostra_a_faixa(m, fin):
    d = _dupla(m)
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    r = fin.post(f"{P}/reembolsos/{d['pa']}/decisao", json=APROVAR, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 202, r.text
    assert pedido(m, d["pa"])["decisao_estado"] == "nao_confirmado"

    assert marcador(m, d["pb"]) == 1, "o irmão de um estorno não confirmado ficou sem a faixa (SEC-050)"
    detalhe = fin.get(f"{P}/reembolsos/{d['pb']}")
    assert detalhe.status_code == 200, detalhe.text
    assert detalhe.json()["revisaoManual"] is True
    assert detalhe.json()["revisao"]["tipo"] == "mesmo_documento"
    for doc in (CPF_PONTUADO, CPF_DIGITOS):
        assert doc not in detalhe.text


# ------------------------------------------------------------------------------------------------ S50-3: nascimento com A preso em curso

def test_ares_sec_050_pedido_novo_com_o_irmao_preso_em_curso_ja_nasce_com_a_faixa(m):
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc=CPF_PONTUADO)
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc=CPF_DIGITOS)
    c = semear_cliente(m, "caio", email="caio@exemplo.com.br", doc="11144477735")  # controle: pedido comum, sem irmão
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, a["id"])
    pa = semear_pedido(m, a, decisao_pendente="aprovar", decisao_estado="em_curso")  # o processo caiu depois de reservar a decisão

    pb = _pedir_pelo_portal(m, b)
    pc = _pedir_pelo_portal(m, c)

    assert marcador(m, pc) == 0
    assert marcador(m, pb) == 1, "B nasceu sem a faixa com o estorno de A em curso (SEC-050)"
    assert pedido(m, pa)["decisao_estado"] == "em_curso"  # A segue como estava
    # RNF-01: a resposta ao cliente é a mesma (trilha do Portal e e-mail), para não virar oráculo de "este CPF já teve reembolso"
    tb, tc = assinaturas.pedido_de_reembolso(m.banco, b["id"]), assinaturas.pedido_de_reembolso(m.banco, c["id"])
    assert set(tb) == set(tc) and tb["situacao"] == tc["situacao"] == "em_analise" and tb["prazo"] == tc["prazo"]
    assert corpo_do_ultimo_email(m, "bia@exemplo.com.br") == corpo_do_ultimo_email(m, "caio@exemplo.com.br")


# ------------------------------------------------------------------------------------------------ S50-4: guardas

@pytest.mark.parametrize("estado", ["em_curso", "nao_confirmado"])
def test_ares_sec_050_guarda_decisao_de_recusar_nao_conta_como_reembolso_anterior(m, estado):
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc=CPF_PONTUADO)
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc=CPF_DIGITOS)
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, a["id"])
    semear_pedido(m, a, decisao_pendente="recusar", decisao_estado=estado)
    assert assinaturas._tem_reembolso_aprovado(m.banco.con, b["id"]) is False
    assert marcador(m, _pedir_pelo_portal(m, b)) == 0


def test_ares_sec_050_guarda_outro_documento_nao_conta_nem_e_marcado(m, fin):
    d = _dupla(m, doc_a="52998224725", doc_b="11144477735")
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    r = fin.post(f"{P}/reembolsos/{d['pa']}/decisao", json=APROVAR, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 202, r.text
    assert pedido(m, d["pa"])["decisao_estado"] == "nao_confirmado"
    assert marcador(m, d["pb"]) == 0 and marcador(m, d["pa"]) == 0  # CPF diferente: ninguém é marcado
    assert assinaturas._tem_reembolso_aprovado(m.banco.con, d["b"]["id"]) is False


def test_ares_sec_050_guarda_decisao_liberada_por_falha_certa_nao_conta(m):
    d = _dupla(m)
    asaas = AsaasPorAssinatura()
    asaas.plano_estorno = [("antes", recusa_certa())]  # A: o Asaas recusou, nada mudou: volta para "Para decidir"

    feito = assinaturas.aprovar_vencidos(m.banco, asaas, HOJE)

    pa = pedido(m, d["pa"])
    assert pa["situacao"] == "em_analise" and pa["decisao_pendente"] is None and pa["decisao_estado"] is None
    assert feito == {"aprovados": 1, "falhas": 1}  # B (sem reincidência real) segue o fluxo comum da rotina
    assert pedido(m, d["pb"])["situacao"] == "aprovado" and marcador(m, d["pb"]) == 0


# ------------------------------------------------------------------------------------------------ S50-5: guarda, reconciliação concluída (SEC-049)

def test_ares_sec_050_guarda_a_concluido_pela_reconciliacao_continua_marcando_os_irmaos(m):
    d = _dupla(m)
    m.banco.executar("DELETE FROM pedidos_reembolso WHERE id = ?", d["pa"])
    # A já "não confirmado" (gravado direto, sem passar por `marcar_nao_confirmado`), e B ainda sem a faixa
    pa = semear_pedido(m, d["a"], prazo="2026-12-09", decisao_pendente="aprovar", decisao_estado="nao_confirmado")
    assert marcador(m, d["pb"]) == 0
    m.asaas.cobrancas = [{"id": "pay_1", "status": "REFUNDED", "value": 59.9, "dueDate": "2026-11-05", "paymentDate": "2026-11-05", "billingType": "PIX"}]
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", time.time() - 300, pa)

    feito = rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas)

    assert feito == {"conferidos": 1, "concluidos": 1, "sem_efeito": 0, "pendentes": 0}
    assert pedido(m, pa)["situacao"] == "aprovado"
    assert marcador(m, d["pb"]) == 1 and pedido(m, d["pb"])["situacao"] == "em_analise"
    assert decisao_reembolso.reconciliar(m.banco, m.asaas, pa) == "nada"
