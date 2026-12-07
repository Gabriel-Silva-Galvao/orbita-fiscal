"""PLAN-012 C6, correções da revisão (C6-1 e C6-4).

C6-1: quem fecha uma decisão (liberar, concluir, marcar "não confirmado") fica preso à decisão que VIU (estado, `decisao_iniciada_em` e chave):
um reconciliador atrasado nunca limpa nem conclui uma decisão mais nova. C6-4: um erro que não é do Asaas, num pedido, não derruba
`aprovar_vencidos` para os pedidos seguintes. Determinístico (sem threads): o ganho do Asaas falso (`ao_ler`) roda no meio da leitura."""
from __future__ import annotations

import logging
from datetime import date

import pytest

from app.db import Banco, transacao
from app.servicos import assinaturas, decisao_reembolso
from app.servicos.assinaturas import DecisaoFechada, Vinculo
from app.servicos.base import Ator

from .helpers_plan012 import novo_mundo, semear_cliente, semear_pedido
from .test_equipe_reembolsos_decisao import APROVAR, sem_resposta

K1 = "00000000-0000-4000-8000-000000000001"
K2 = "00000000-0000-4000-8000-000000000002"
ZERADA = ("decisao_pendente", "decisao_chave", "decisao_iniciada_em", "decisao_por_equipe", "decisao_estado")


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def ped(m):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    return {"cliente": c, "id": semear_pedido(m, c)}


def ator(m) -> Ator:
    return Ator("equipe", m.http("financeiro", "suporte", novo=True).membro_id, papel="financeiro", area="suporte")


def pedido(m, pid) -> dict:
    return m.banco.um("SELECT * FROM pedidos_reembolso WHERE id = ?", pid)


def nao_confirmado_com_k1(m, pid) -> Ator:
    """Decisão K1 da pessoa A: o Asaas não respondeu e não fez nada (a cobrança segue paga) -> 202 `nao_confirmado`."""
    m.asaas.pagas(1)
    m.asaas.plano_estorno = [("antes", sem_resposta())]
    a = ator(m)
    status, _ = decisao_reembolso.decidir(m.banco, m.asaas, a, pid, APROVAR, K1)
    assert status == 202 and pedido(m, pid)["decisao_estado"] == "nao_confirmado"
    return a


def reservar_k2(banco: Banco, b: Ator, pid: int):
    c = decisao_reembolso._validar_corpo(APROVAR)
    ini = decisao_reembolso._iniciar(banco, b, b.id, pid, c, K2, decisao_reembolso.hash_do_pedido(pid, c), None)
    assert ini["tipo"] == "aprovar"
    return c, ini


# ------------------------------------------------------------------------------------------------ C6-1

def test_reconciliador_atrasado_nao_limpa_a_decisao_nova_e_a_nova_conclui_normal(m, ped, tmp_path):
    nao_confirmado_com_k1(m, ped["id"])
    outro, b, saida = Banco(str(tmp_path / "clientes.db")), ator(m), {}

    def gancho():  # durante a leitura de R1: R2 libera o pedido e a pessoa B aprova com chave nova
        saida["r2"] = decisao_reembolso.reconciliar(outro, m.asaas, ped["id"])
        saida["k2"] = reservar_k2(outro, b, ped["id"])

    m.asaas.ao_ler = gancho  # R1 recebe a foto de ANTES (cobrança ainda paga)
    assert decisao_reembolso.reconciliar(m.banco, m.asaas, ped["id"]) == "nada"
    assert saida["r2"] == "sem_efeito"
    p = pedido(m, ped["id"])
    assert (p["decisao_pendente"], p["decisao_chave"], p["decisao_estado"], p["decisao_por_equipe"]) == ("aprovar", K2, "em_curso", b.id)
    assert len(m.auditoria("reembolso_estorno_falhou")) == 1  # só a do R2: R1 não gravou nada
    c, ini = saida["k2"]
    status, corpo = decisao_reembolso._aprovar(outro, m.asaas, b, b.id, ped["id"], c, K2, ini, None)
    assert (status, corpo) == (200, {"pedido": {"id": ped["id"], "situacao": "aprovado"}})
    assert pedido(m, ped["id"])["situacao"] == "aprovado" and m.asaas.estornos == ["pay_1"]


def test_reconciliador_atrasado_nao_conclui_a_decisao_nova_nem_a_credita_a_pessoa_antiga(m, ped, tmp_path):
    a = nao_confirmado_com_k1(m, ped["id"])
    outro, b = Banco(str(tmp_path / "clientes.db")), ator(m)

    def gancho():  # R2 libera, B reserva K2; R1 recebe uma foto em que tudo já aparece estornado
        decisao_reembolso.reconciliar(outro, m.asaas, ped["id"])
        reservar_k2(outro, b, ped["id"])
        return [{"id": "pay_1", "status": "REFUNDED", "value": 59.9, "dueDate": "2026-11-05", "billingType": "PIX"}]

    m.asaas.ao_ler = gancho
    assert decisao_reembolso.reconciliar(m.banco, m.asaas, ped["id"]) == "nada"
    p = pedido(m, ped["id"])
    assert p["situacao"] == "em_analise" and (p["decisao_chave"], p["decisao_estado"]) == (K2, "em_curso")
    assert p["decidido_por_tipo"] is None and p["decidido_por_id"] is None
    assert m.auditoria("reembolso_aprovado") == [] and m.banco.todos("SELECT id FROM historico_conta WHERE acao = 'reembolso_aprovado'") == []
    chave_a = m.banco.um("SELECT estado, status_http FROM equipe_idempotencia WHERE equipe_id = ? AND chave = ?", a.id, K1)
    assert chave_a == {"estado": "sem_efeito", "status_http": 502}  # a chave K1 não foi reescrita para "concluído"
    assert m.banco.um("SELECT status_acesso FROM assinaturas")["status_acesso"] == assinaturas.EM_ANALISE


def test_fechadores_do_dono_nao_tocam_decisao_com_outro_iniciada_em_estado_ou_chave(m, ped):
    pid, uid = ped["id"], ped["cliente"]["id"]
    with transacao(m.banco) as con:
        t = assinaturas.reservar_intencao(con, pid, "aprovar", "k", "m1")
    assert isinstance(t, float)  # devolve o `decisao_iniciada_em` que gravou
    antes = pedido(m, pid)
    assert antes["decisao_iniciada_em"] == t
    erradas = [Vinculo("em_curso", t - 1, "k"), Vinculo("em_curso", t + 1, "k"), Vinculo("nao_confirmado", t, "k"),
               Vinculo("em_curso", t, "outra"), Vinculo("em_curso", t, None)]
    for v in erradas:
        with transacao(m.banco) as con:
            assert assinaturas.liberar_intencao(con, pid, v) is False
            assert assinaturas.marcar_nao_confirmado(con, pid, v) is False
            with pytest.raises(DecisaoFechada):
                assinaturas.concluir_aprovacao(con, pid, uid, "equipe", "m1", v)
        assert pedido(m, pid) == antes, v
    ok = Vinculo("em_curso", t, "k")
    with transacao(m.banco) as con:
        assert assinaturas.marcar_nao_confirmado(con, pid, ok) is True
        assert assinaturas.liberar_intencao(con, pid, ok) is False  # agora é "nao_confirmado": o dono não fecha mais com o vínculo antigo
        assert assinaturas.liberar_intencao(con, pid, Vinculo("nao_confirmado", t, "k")) is True
    assert all(pedido(m, pid)[c] is None for c in ZERADA)


def test_vinculo_com_chave_nula_da_rotina_casa_com_is_null(m, ped):
    pid, uid = ped["id"], ped["cliente"]["id"]
    with transacao(m.banco) as con:
        t = assinaturas.reservar_intencao(con, pid, "aprovar", None, None)
    with transacao(m.banco) as con:
        assert assinaturas.liberar_intencao(con, pid, Vinculo("em_curso", t, "qualquer")) is False
    with transacao(m.banco) as con:
        assinaturas.concluir_aprovacao(con, pid, uid, "sistema", "aprovado por prazo", Vinculo("em_curso", t, None))
    assert pedido(m, pid)["situacao"] == "aprovado"


def test_dono_que_perdeu_a_decisao_nao_grava_nao_confirmado_nem_deixa_a_chave_responder_202(m, ped, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    real = assinaturas.executar_estorno

    def estorna_e_perde_a_decisao(asaas, sid):  # o estorno sai, mas a decisão em curso some (um fechador atrasado a limpou)
        r = real(asaas, sid)
        m.banco.executar("UPDATE pedidos_reembolso SET decisao_pendente = NULL, decisao_chave = NULL, decisao_iniciada_em = NULL,"
                         " decisao_por_equipe = NULL, decisao_estado = NULL WHERE id = ?", ped["id"])
        return r

    monkeypatch.setattr(assinaturas, "executar_estorno", estorna_e_perde_a_decisao)
    a = ator(m)
    status, corpo = decisao_reembolso.decidir(m.banco, m.asaas, a, ped["id"], APROVAR, K1)
    assert (status, corpo) == (202, {"codigo": "nao_confirmado"})  # a esta chamada: o dinheiro pode ter saído
    assert m.asaas.estornos == ["pay_1"]
    assert m.auditoria("reembolso_nao_confirmado") == []  # nada foi marcado: não há decisão para marcar
    chave = m.banco.um("SELECT estado, status_http FROM equipe_idempotencia WHERE equipe_id = ? AND chave = ?", a.id, K1)
    assert chave["estado"] == "em_curso" and chave["status_http"] is None  # não vira "nao_confirmado" (202 para sempre)
    with pytest.raises(Exception) as e:
        decisao_reembolso.decidir(m.banco, m.asaas, a, ped["id"], APROVAR, K1)
    assert getattr(e.value, "codigo", None) == "em_andamento"  # a repetição diz "em andamento", não 202
    erros = [r for r in caplog.records if r.levelno >= logging.ERROR and "decisão" in r.getMessage()]
    assert erros and str(ped["id"]) in erros[0].getMessage()
    assert "ana@" not in caplog.text and APROVAR["motivo"] not in caplog.text


# ------------------------------------------------------------------------------------------------ C6-4

def test_erro_que_nao_e_do_asaas_num_pedido_nao_derruba_os_seguintes(m):
    ana = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    bia = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="12345678901")
    ids = []
    for c in (ana, bia):
        m.banco.executar("UPDATE assinaturas SET status_acesso = ? WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
        ids.append(semear_pedido(m, c, prazo="2026-12-01"))
    m.asaas.falha_por_sid["sub_ana"] = TypeError("corpo 200 com formato torto")  # só a assinatura do primeiro pedido
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 7)) == {"aprovados": 1, "falhas": 1}
    p1, p2 = pedido(m, ids[0]), pedido(m, ids[1])
    assert p1["situacao"] == "em_analise" and all(p1[c] is None for c in ZERADA)  # o primeiro voltou para "Para decidir"
    assert p2["situacao"] == "aprovado" and m.asaas.estornos == ["pay_1"]


def test_o_log_do_erro_inesperado_leva_so_o_id_e_o_tipo(m, caplog):
    caplog.set_level(logging.DEBUG)
    ana = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    m.banco.executar("UPDATE assinaturas SET status_acesso = ? WHERE usuario_id = ?", assinaturas.EM_ANALISE, ana["id"])
    pid = semear_pedido(m, ana, prazo="2026-12-01")
    m.asaas.falha_por_sid["sub_ana"] = KeyError("ana@exemplo.com.br")
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 7)) == {"aprovados": 0, "falhas": 1}
    assert "ana@" not in caplog.text and any("KeyError" in r.getMessage() and str(pid) in r.getMessage() for r in caplog.records)
