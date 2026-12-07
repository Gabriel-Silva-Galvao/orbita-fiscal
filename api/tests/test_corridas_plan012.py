"""PLAN-012 corridas (`-m corridas`). C3: leituras e negativas simultâneas da equipe mantêm a cadeia da auditoria e o dedupe do 403.
C6: decisões de reembolso simultâneas (threads e dois `Banco` no MESMO arquivo, como dois processos da API): nunca estorno em dobro."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app.db import Banco
from app.servicos import assinaturas, decisao_reembolso, negativas, reembolsos_equipe, registro
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.clientes_equipe import buscar

from .helpers_plan012 import novo_mundo, semear_cliente, semear_pedido, semear_varios

pytestmark = pytest.mark.corridas


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_buscas_simultaneas_de_pessoas_diferentes_mantem_a_cadeia(tmp_path, rodada):
    m = novo_mundo(tmp_path)
    c = semear_cliente(m, "ana")
    pessoas = [m.http("suporte", "suporte", novo=True) for _ in range(4)]
    # um segundo `Banco` no MESMO arquivo, como o segundo processo da API
    outro = Banco(str(tmp_path / "clientes.db"))

    def trabalho(i: int) -> str:
        banco = outro if i % 2 else m.banco
        p = pessoas[i % 4]
        return buscar(banco, Ator("equipe", p.membro_id, papel="suporte", area="suporte"), c["email"])["cliente"]["id"]

    with ThreadPoolExecutor(8) as ex:
        ids = list(ex.map(trabalho, range(32)))
    assert set(ids) == {c["id"]}
    assert len(m.auditoria("buscar_cliente")) == 32
    assert registro.conferir_auditoria(m.banco) is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_negativas_simultaneas_da_mesma_pessoa_gravam_uma_linha_so(tmp_path, rodada):
    m = novo_mundo(tmp_path)
    outro = Banco(str(tmp_path / "clientes.db"))

    def trabalho(i: int) -> bool:
        banco = outro if i % 2 else m.banco
        return negativas.auditar_negativa(banco, equipe_id="m1", papel="suporte", acao="acesso_negado", motivo="ver_documento_inteiro:papel")

    with ThreadPoolExecutor(8) as ex:
        gravou = list(ex.map(trabalho, range(24)))
    assert sum(gravou) == 1 and len(m.auditoria("acesso_negado")) == 1
    assert registro.conferir_auditoria(m.banco) is None


# ------------------------------------------------------------------------------------------------ C6: decisão de reembolso

APROVAR = {"acao": "aprovar", "motivo": "Pagamento conferido no Asaas"}
RECUSAR = {"acao": "recusar", "motivo": "Pedido repetido da mesma conta", "motivoRecusa": "pedido_repetido"}
PAGAS = 2


def _cenario(tmp_path, n: int = 1, prazo: str = "2026-12-09"):
    """`n` pedidos em análise (acesso suspenso), `PAGAS` cobranças pagas, estorno lento (alarga a janela), um segundo `Banco` no mesmo arquivo
    e 4 pessoas do Financeiro."""
    m = novo_mundo(tmp_path)
    m.asaas.pagas(PAGAS)
    m.asaas.pausa_estorno = 0.03
    cs = semear_varios(m, n)
    for c in cs:
        m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    pids = [semear_pedido(m, c, prazo=prazo) for c in cs]
    outro = Banco(str(tmp_path / "clientes.db"))
    atores = [Ator("equipe", m.http("financeiro", "suporte", novo=True).membro_id, papel="financeiro", area="suporte") for _ in range(4)]
    return m, outro, pids, atores


def _decidir(banco, m, ator, pid, corpo, k):
    """`(status, codigo ou resposta)` sem levantar: o teste olha o conjunto dos resultados."""
    try:
        status, corpo_resposta = decisao_reembolso.decidir(banco, m.asaas, ator, pid, corpo, k)
        return status, corpo_resposta
    except ErroDeNegocio as e:
        return e.status, e.codigo
    except BaseException as e:  # noqa: BLE001 - `database is locked` etc. contam como falha do teste
        return 599, f"{type(e).__name__}: {e}"


def _largada(n: int) -> threading.Barrier:
    return threading.Barrier(n, timeout=30)


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_duas_chaves_diferentes_no_mesmo_pedido_um_200_e_o_resto_409_e_estorno_so_uma_vez_por_cobranca(tmp_path, rodada):
    m, outro, [pid], atores = _cenario(tmp_path)
    barreira = _largada(4)

    def trabalho(i: int):
        barreira.wait()
        return _decidir(outro if i % 2 else m.banco, m, atores[i], pid, APROVAR, f"00000000-0000-4000-8000-00000000000{i}")

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(trabalho, range(4)))
    assert sorted(r[0] for r in res) == [200, 409, 409, 409], res
    assert {r[1] for r in res if r[0] == 409} <= {"ja_decidido", "em_andamento"}
    assert len(m.asaas.tentativas_estorno) == len(m.asaas.estornos) == PAGAS  # N cobranças pagas, N estornos, nunca 2N
    assert sorted(m.asaas.estornos) == [f"pay_{i}" for i in range(1, PAGAS + 1)]
    p = m.banco.um("SELECT situacao, decisao_pendente FROM pedidos_reembolso WHERE id = ?", pid)
    assert p == {"situacao": "aprovado", "decisao_pendente": None}
    assert len(m.auditoria("reembolso_aprovado")) == 1 and len(m.auditoria("reembolso_decisao_iniciada")) == 1
    assert registro.conferir_auditoria(m.banco) is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_mesma_chave_em_paralelo_executa_uma_vez_so(tmp_path, rodada):
    m, outro, [pid], atores = _cenario(tmp_path)
    barreira = _largada(4)
    k = "00000000-0000-4000-8000-0000000000aa"

    def trabalho(i: int):
        barreira.wait()
        return _decidir(outro if i % 2 else m.banco, m, atores[0], pid, APROVAR, k)  # a mesma pessoa, a mesma chave, 4 pedidos ao mesmo tempo

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(trabalho, range(4)))
    assert 200 in {r[0] for r in res} and {r[0] for r in res} <= {200, 409}, res
    assert {r[1] for r in res if r[0] == 409} <= {"em_andamento"}  # quem chegou durante o estorno
    assert [r[1] for r in res if r[0] == 200] == [{"pedido": {"id": pid, "situacao": "aprovado"}}] * sum(1 for r in res if r[0] == 200)
    assert m.asaas.tentativas_estorno == [f"pay_{i}" for i in range(1, PAGAS + 1)] and len(m.asaas.estornos) == PAGAS
    assert len(m.auditoria("reembolso_aprovado")) == 1
    assert m.banco.um("SELECT COUNT(*) AS n FROM equipe_idempotencia")["n"] == 1


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_decisao_da_equipe_contra_aprovar_vencidos_so_um_estorna(tmp_path, rodada):
    m, outro, [pid], atores = _cenario(tmp_path, prazo="2026-12-01")
    barreira = _largada(2)
    saidas: dict = {}

    def equipe():
        barreira.wait()
        saidas["equipe"] = _decidir(m.banco if rodada % 2 else outro, m, atores[0], pid, APROVAR, "00000000-0000-4000-8000-0000000000bb")

    def rotina():
        barreira.wait()
        saidas["rotina"] = assinaturas.aprovar_vencidos(outro if rodada % 2 else m.banco, m.asaas, date(2026, 12, 7))

    ts = [threading.Thread(target=equipe), threading.Thread(target=rotina)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    equipe_ok = saidas["equipe"][0] == 200
    assert equipe_ok + saidas["rotina"]["aprovados"] == 1, saidas  # exatamente um dos dois decidiu
    assert saidas["equipe"][0] in (200, 409) and saidas["rotina"]["aprovados"] + saidas["rotina"]["falhas"] <= 1
    assert len(m.asaas.tentativas_estorno) == len(m.asaas.estornos) == PAGAS
    p = m.banco.um("SELECT situacao, decidido_por_tipo, decisao_pendente FROM pedidos_reembolso WHERE id = ?", pid)
    assert p["situacao"] == "aprovado" and p["decidido_por_tipo"] == ("equipe" if equipe_ok else "sistema") and p["decisao_pendente"] is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_decisao_contra_webhook_de_estorno_nao_cria_pedido_externo(tmp_path, rodada):
    m, outro, [pid], atores = _cenario(tmp_path)
    sid = m.banco.um("SELECT subscription_id FROM assinaturas")["subscription_id"]
    barreira = _largada(2)
    feito: dict = {}

    def decisao():
        barreira.wait()
        feito["d"] = _decidir(m.banco, m, atores[0], pid, APROVAR, "00000000-0000-4000-8000-0000000000cc")

    def webhooks():
        barreira.wait()
        for _ in range(25):
            assinaturas.aplicar_evento(outro, "PAYMENT_REFUNDED", {"subscription": sid, "paymentDate": "2026-12-07"}, {})

    ts = [threading.Thread(target=decisao), threading.Thread(target=webhooks)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert feito["d"][0] == 200
    assert m.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 1
    assert m.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso WHERE origem = 'externo'")["n"] == 0
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", pid)["situacao"] == "aprovado"
    assert len(m.asaas.estornos) == PAGAS and registro.conferir_auditoria(m.banco) is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_aprovar_contra_recusar_so_um_vence_e_o_estado_fica_coerente(tmp_path, rodada):
    m, outro, [pid], atores = _cenario(tmp_path)
    barreira = _largada(2)

    def trabalho(i: int):
        barreira.wait()
        corpo = APROVAR if i == 0 else RECUSAR
        return _decidir(m.banco if (i + rodada) % 2 else outro, m, atores[i], pid, corpo, f"00000000-0000-4000-8000-00000000000{i}")

    with ThreadPoolExecutor(2) as ex:
        res = list(ex.map(trabalho, range(2)))
    assert sorted(r[0] for r in res) == [200, 409], res
    p = m.banco.um("SELECT situacao, decisao_pendente FROM pedidos_reembolso WHERE id = ?", pid)
    a = m.banco.um("SELECT status_acesso FROM assinaturas")["status_acesso"]
    if res[0][0] == 200:  # aprovar ganhou
        assert (p["situacao"], a, len(m.asaas.estornos)) == ("aprovado", "reembolsado", PAGAS)
    else:  # recusar ganhou: nada estornado, acesso de volta como estava
        assert (p["situacao"], a, m.asaas.tentativas_estorno, m.asaas.cancelamentos) == ("recusado", "ativo", [], [])
    assert p["decisao_pendente"] is None and registro.conferir_auditoria(m.banco) is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_decisoes_e_leituras_simultaneas_mantem_a_cadeia_da_auditoria(tmp_path, rodada):
    m, outro, pids, atores = _cenario(tmp_path, n=8)
    barreira = _largada(4)

    def trabalho(i: int):
        barreira.wait()
        banco = outro if i % 2 else m.banco
        saidas = []
        for j, pid in enumerate(pids[i * 2:i * 2 + 2]):
            saidas.append(_decidir(banco, m, atores[i], pid, RECUSAR, f"00000000-0000-4000-8000-00000{i}{j}00000"))
            reembolsos_equipe.fila(banco, atores[i], aba="decididos")
        return saidas

    with ThreadPoolExecutor(4) as ex:
        res = [s for grupo in ex.map(trabalho, range(4)) for s in grupo]
    assert [r[0] for r in res] == [200] * 8, res
    assert len(m.auditoria("reembolso_decisao_iniciada")) == len(m.auditoria("reembolso_recusado")) == 8
    assert len(m.auditoria("ver_fila_reembolsos")) == 8
    assert registro.conferir_auditoria(m.banco) is None
    assert m.asaas.chamadas == 0
