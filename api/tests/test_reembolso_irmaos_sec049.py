"""PLAN-013 A1 / ARES-SEC-049: ao aprovar um pedido de reembolso, o outro pedido ABERTO do mesmo CPF/CNPJ (ou da mesma conta) passa a
`revisao_manual = 1` na mesma transação, para a fila, o filtro `revisao=1` e o detalhe mostrarem a faixa "Revisão manual".

Antes: o marcador só era gravado quando o pedido nascia (SEC-021) e na reconferência da rotina por prazo (SEC-038). Dois pedidos do mesmo
documento abertos ao mesmo tempo nascem os dois com `revisao_manual = 0`; aprovar um pela equipe, pela rotina ou pela reconciliação deixava o
outro sem faixa e a equipe o aprovava sem ver a reincidência. Também vale para o reembolso `externo` do webhook (Q-01).

Casos 1, 2, 3, 6 e 9 falham sem a correção; 4, 5, 7 e 8 são guardas (passam antes e depois). Dados fictícios, Asaas falso, banco temporário, sem rede."""
from __future__ import annotations

import time
import uuid
from datetime import date

import pytest

from app import rotinas
from app.asaas.client import AsaasError
from app.servicos import assinaturas, reembolsos_equipe

from .helpers_plan012 import P, novo_mundo, semear_cliente, semear_pedido

APROVAR = {"acao": "aprovar", "motivo": "Pagamento conferido no Asaas"}
RECUSAR = {"acao": "recusar", "motivo": "Pedido repetido da mesma conta", "motivoRecusa": "pedido_repetido"}
CAMPOS_DECISAO = ("decisao_pendente", "decisao_chave", "decisao_iniciada_em", "decisao_por_equipe", "decisao_estado")
CPF_PONTUADO = "529.982.247-25"
CPF_DIGITOS = "52998224725"


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: date(2026, 12, 7))


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def fin(m):
    h = m.http("financeiro", "suporte")
    m.reautenticar(h)
    return h


def _dupla(m, doc_a: str = CPF_PONTUADO, doc_b: str = CPF_DIGITOS, prazo_a: str = "2026-12-09", prazo_b: str = "2026-12-09") -> dict:
    """Duas contas com pedido em análise (acesso suspenso, como `reembolsar` deixa): ana (A) e bia (B). Os dois nascem com `revisao_manual = 0`."""
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc=doc_a)
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc=doc_b)
    for c in (a, b):
        m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    pa = semear_pedido(m, a, prazo=prazo_a)
    pb = semear_pedido(m, b, prazo=prazo_b)
    return {"a": a, "b": b, "pa": pa, "pb": pb}


def marcador(m, pid: int) -> int:
    return m.banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"]


def pedido(m, pid: int) -> dict:
    return m.banco.um("SELECT * FROM pedidos_reembolso WHERE id = ?", pid)


def decidir(http, pid: int, corpo: dict):
    return http.post(f"{P}/reembolsos/{pid}/decisao", json=corpo, headers={"Idempotency-Key": str(uuid.uuid4())})


def ids_da_fila(http, **params) -> list[int]:
    r = http.get(f"{P}/reembolsos", params={"aba": "para_decidir", **params})
    assert r.status_code == 200, r.text
    return [i["id"] for i in r.json()["itens"]]


def emails_para(m, destino: str) -> list[dict]:
    return m.banco.todos("SELECT destino, assunto FROM emails_saida WHERE destino = ? ORDER BY id", destino)


def sem_resposta() -> AsaasError:
    return AsaasError(504, [{"code": "asaas_sem_resposta", "description": "O Asaas não respondeu a tempo."}], ambiguo=True)


# ------------------------------------------------------------------------------------------------ 1: aprovação pela equipe

def test_ares_sec_049_aprovar_pela_equipe_marca_o_irmao_do_mesmo_documento(m, fin):
    d = _dupla(m)
    assert (marcador(m, d["pa"]), marcador(m, d["pb"])) == (0, 0)  # a premissa da falha: os dois nasceram limpos
    portal_antes = assinaturas.pedido_de_reembolso(m.banco, d["b"]["id"])
    emails_antes = emails_para(m, "bia@exemplo.com.br")

    r = decidir(fin, d["pa"], APROVAR)
    assert r.status_code == 200, r.text

    assert pedido(m, d["pb"])["revisao_manual"] == 1 and pedido(m, d["pb"])["situacao"] == "em_analise"
    assert marcador(m, d["pa"]) == 0  # o aprovado não ganha faixa
    detalhe = fin.get(f"{P}/reembolsos/{d['pb']}")
    assert detalhe.status_code == 200, detalhe.text
    assert detalhe.json()["revisaoManual"] is True
    assert detalhe.json()["revisao"] == {"tipo": "mesmo_documento", "outraContaId": d["a"]["id"]}
    assert d["pb"] in ids_da_fila(fin, revisao=1)
    # RNF-01: o cliente B não percebe nada (nenhum e-mail novo, a trilha do Portal igual)
    assert emails_para(m, "bia@exemplo.com.br") == emails_antes
    assert assinaturas.pedido_de_reembolso(m.banco, d["b"]["id"]) == portal_antes
    for doc in (CPF_PONTUADO, CPF_DIGITOS):
        assert doc not in detalhe.text


# ------------------------------------------------------------------------------------------------ 2: aprovação pela rotina por prazo

def test_ares_sec_049_aprovar_pela_rotina_marca_o_irmao_ainda_no_prazo(m):
    d = _dupla(m, prazo_a="2026-12-01", prazo_b="2026-12-20")
    assert (marcador(m, d["pa"]), marcador(m, d["pb"])) == (0, 0)

    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 7)) == {"aprovados": 1, "falhas": 0}  # só A venceu

    assert pedido(m, d["pa"])["situacao"] == "aprovado" and marcador(m, d["pa"]) == 0
    assert pedido(m, d["pb"])["situacao"] == "em_analise" and marcador(m, d["pb"]) == 1  # marcado já na aprovação de A, antes do prazo de B
    # depois do prazo de B, a rotina não o aprova: espera a equipe
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 25)) == {"aprovados": 0, "falhas": 0}
    assert pedido(m, d["pb"])["situacao"] == "em_analise" and marcador(m, d["pb"]) == 1


# ------------------------------------------------------------------------------------------------ 3: reconciliação

def test_ares_sec_049_reconciliar_um_nao_confirmado_marca_o_irmao(m, fin):
    d = _dupla(m)
    m.asaas.plano_estorno = [("depois", sem_resposta())]  # o Asaas estornou e a resposta se perdeu: A fica "não confirmado"
    assert decidir(fin, d["pa"], APROVAR).status_code == 202
    assert pedido(m, d["pa"])["situacao"] == "em_analise" and pedido(m, d["pa"])["decisao_estado"] == "nao_confirmado"
    assert marcador(m, d["pb"]) == 1  # SEC-050 (PLAN-014): o "não confirmado" de A já marca o irmão; antes da SEC-050 era 0
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", time.time() - 300, d["pa"])

    feito = rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas)

    assert feito == {"conferidos": 1, "concluidos": 1, "sem_efeito": 0, "pendentes": 0}
    assert pedido(m, d["pa"])["situacao"] == "aprovado"
    assert marcador(m, d["pb"]) == 1 and pedido(m, d["pb"])["situacao"] == "em_analise"
    assert marcador(m, d["pa"]) == 0


# ------------------------------------------------------------------------------------------------ 4: guarda, outro CPF

def test_ares_sec_049_guarda_documento_diferente_nao_marca(m, fin):
    d = _dupla(m, doc_a="52998224725", doc_b="11144477735")
    assert decidir(fin, d["pa"], APROVAR).status_code == 200
    assert marcador(m, d["pb"]) == 0
    detalhe = fin.get(f"{P}/reembolsos/{d['pb']}").json()
    assert detalhe["revisaoManual"] is False and detalhe["revisao"] is None
    assert d["pb"] not in ids_da_fila(fin, revisao=1)
    assert d["pb"] in ids_da_fila(fin, revisao=0)


# ------------------------------------------------------------------------------------------------ 5: guarda, documento vazio

@pytest.mark.parametrize("doc_a, doc_b", [("", ""), (".-/", "-"), ("", CPF_DIGITOS), (CPF_DIGITOS, "")])
def test_ares_sec_049_guarda_documento_vazio_nunca_marca(m, fin, doc_a, doc_b):
    """`assinantes.cpf_cnpj` é NOT NULL: o "nulo" do plano não existe no esquema; o vazio, e o que só tem pontuação, valem como vazio."""
    d = _dupla(m, doc_a=doc_a, doc_b=doc_b)
    assert decidir(fin, d["pa"], APROVAR).status_code == 200
    assert marcador(m, d["pb"]) == 0
    assert d["pb"] not in ids_da_fila(fin, revisao=1)


# ------------------------------------------------------------------------------------------------ 6: decisão em curso no irmão

@pytest.mark.parametrize("estado", ["em_curso", "nao_confirmado"])
def test_ares_sec_049_irmao_com_decisao_em_curso_tambem_e_marcado_sem_tocar_a_decisao(m, fin, estado):
    d = _dupla(m)
    m.banco.executar("DELETE FROM pedidos_reembolso WHERE id = ?", d["pb"])
    pb = semear_pedido(m, d["b"], prazo="2026-12-09", decisao_pendente="aprovar", decisao_estado=estado)
    antes = {c: pedido(m, pb)[c] for c in CAMPOS_DECISAO}
    assert antes["decisao_estado"] == estado and marcador(m, pb) == 0

    assert decidir(fin, d["pa"], APROVAR).status_code == 200

    assert marcador(m, pb) == 1
    assert {c: pedido(m, pb)[c] for c in CAMPOS_DECISAO} == antes  # o marcador é só sinal: a decisão dele segue intacta
    assert pedido(m, pb)["situacao"] == "em_analise"


def test_ares_sec_049_o_fechador_do_irmao_nao_confirmado_continua_funcionando_depois_de_marcado(m, fin):
    d = _dupla(m)
    m.banco.executar("DELETE FROM pedidos_reembolso WHERE id = ?", d["pb"])
    pb = semear_pedido(m, d["b"], prazo="2026-12-09", decisao_pendente="aprovar", decisao_estado="nao_confirmado")
    assert decidir(fin, d["pa"], APROVAR).status_code == 200
    assert marcador(m, pb) == 1
    m.asaas.pagas(1)  # a cobrança de B segue paga e nada foi estornado: a conferência devolve o pedido para "Para decidir"
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", time.time() - 300, pb)

    feito = rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas)

    assert feito == {"conferidos": 1, "concluidos": 0, "sem_efeito": 1, "pendentes": 0}
    p = pedido(m, pb)
    assert all(p[c] is None for c in CAMPOS_DECISAO) and p["situacao"] == "em_analise"
    assert p["revisao_manual"] == 1  # e a faixa continua


# ------------------------------------------------------------------------------------------------ 7: guardas, recusado e recusa

def test_ares_sec_049_guarda_irmao_ja_recusado_nao_muda(m, fin):
    d = _dupla(m)
    m.banco.executar("DELETE FROM pedidos_reembolso WHERE id = ?", d["pb"])
    pb = semear_pedido(m, d["b"], situacao="recusado", decidido_em="2026-12-06 11:00:00", decidido_por_tipo="equipe", decidido_por_id="m1",
                       motivo_recusa="pedido_repetido")
    antes = pedido(m, pb)
    assert decidir(fin, d["pa"], APROVAR).status_code == 200
    assert pedido(m, pb) == antes and marcador(m, pb) == 0


def test_ares_sec_049_guarda_recusar_nao_marca_o_irmao(m, fin):
    d = _dupla(m)
    assert decidir(fin, d["pa"], RECUSAR).status_code == 200
    assert pedido(m, d["pa"])["situacao"] == "recusado"
    assert marcador(m, d["pb"]) == 0
    assert d["pb"] not in ids_da_fila(fin, revisao=1)


# ------------------------------------------------------------------------------------------------ 8: guarda, Q-06 não bloqueia

def test_ares_sec_049_guarda_q06_o_irmao_marcado_ainda_pode_ser_aprovado(m, fin):
    d = _dupla(m)
    assert decidir(fin, d["pa"], APROVAR).status_code == 200
    m.asaas.pagas(1)  # a cobrança do segundo cliente (o falso é compartilhado): paga e ainda não estornada
    m.reautenticar(fin)
    r = decidir(fin, d["pb"], APROVAR)
    assert r.status_code == 200, r.text
    assert pedido(m, d["pb"])["situacao"] == "aprovado"


# ------------------------------------------------------------------------------------------------ 9: reembolso externo (Q-01)

def test_ares_sec_049_reembolso_externo_aprovado_marca_o_irmao_aberto(m):
    x = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc=CPF_PONTUADO)  # ativa, sem pedido: reembolsada direto no painel do Asaas
    y = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc=CPF_DIGITOS)
    m.banco.executar("UPDATE assinaturas SET status_acesso = ? WHERE usuario_id = ?", assinaturas.EM_ANALISE, y["id"])
    py = semear_pedido(m, y)
    assert marcador(m, py) == 0

    assinaturas.aplicar_evento(m.banco, "PAYMENT_REFUNDED", {"subscription": "sub_ana", "paymentDate": "2026-12-07"}, {})

    externo = m.banco.um("SELECT id, situacao, revisao_manual FROM pedidos_reembolso WHERE usuario_id = ? AND origem = 'externo'", x["id"])
    assert externo is not None and externo["situacao"] == "aprovado" and externo["revisao_manual"] == 0
    assert marcador(m, py) == 1 and pedido(m, py)["situacao"] == "em_analise"


def test_ares_sec_049_guarda_reembolso_externo_de_outro_documento_nao_marca(m):
    semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="52998224725")
    y = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="11144477735")
    m.banco.executar("UPDATE assinaturas SET status_acesso = ? WHERE usuario_id = ?", assinaturas.EM_ANALISE, y["id"])
    py = semear_pedido(m, y)
    assinaturas.aplicar_evento(m.banco, "PAYMENT_REFUNDED", {"subscription": "sub_ana", "paymentDate": "2026-12-07"}, {})
    assert m.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso WHERE origem = 'externo'")["n"] == 1
    assert marcador(m, py) == 0
