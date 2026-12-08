"""PLAN-013 corridas (`-m corridas`). ARES-SEC-049: a equipe aprova, ao mesmo tempo, os dois pedidos abertos do mesmo CPF (duas pessoas, chaves
diferentes, dois `Banco` no MESMO arquivo como dois processos da API). Os dois dão 200 (Q-06: a faixa não bloqueia), nenhum 500 nem
"database is locked", cada cobrança é estornada uma vez, e o concluído por último fica com a faixa "Revisão manual" (a marcação roda na
transação da conclusão, então não importa quem conclui primeiro)."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import Banco
from app.servicos import assinaturas, decisao_reembolso, registro
from app.servicos.base import Ator, ErroDeNegocio

from .helpers_plan012 import AsaasFalso, novo_mundo, semear_cliente, semear_pedido

pytestmark = pytest.mark.corridas

APROVAR = {"acao": "aprovar", "motivo": "Pagamento conferido no Asaas"}


class AsaasPorAssinatura(AsaasFalso):
    """O falso comum devolve as mesmas cobranças para qualquer assinatura; aqui cada cobrança diz de qual assinatura é."""

    def __init__(self) -> None:
        super().__init__()
        self.cobrancas = [
            {"id": "pay_ana_1", "subscription": "sub_ana", "status": "RECEIVED", "value": 59.9, "dueDate": "2026-11-05", "paymentDate": "2026-11-05", "billingType": "PIX"},
            {"id": "pay_bia_1", "subscription": "sub_bia", "status": "RECEIVED", "value": 59.9, "dueDate": "2026-11-05", "paymentDate": "2026-11-05", "billingType": "PIX"},
        ]

    def cobrancas_da_assinatura(self, sid: str, offset: int = 0, limit: int = 100) -> list[dict]:
        return [c for c in super().cobrancas_da_assinatura(sid, offset, limit) if c.get("subscription") == sid]


def _decidir(banco, asaas, ator, pid, k):
    try:
        return decisao_reembolso.decidir(banco, asaas, ator, pid, APROVAR, k)
    except ErroDeNegocio as e:
        return e.status, e.codigo
    except BaseException as e:  # noqa: BLE001 - `database is locked` etc. contam como falha do teste
        return 599, f"{type(e).__name__}: {e}"


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_ares_sec_049_aprovar_os_dois_irmaos_ao_mesmo_tempo_deixa_o_ultimo_com_a_faixa(tmp_path, rodada):
    m = novo_mundo(tmp_path)
    asaas = AsaasPorAssinatura()
    asaas.pausa_estorno = 0.03  # alarga a janela
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="529.982.247-25")
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    for c in (a, b):
        m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    pa, pb = semear_pedido(m, a), semear_pedido(m, b)
    assert m.banco.um("SELECT revisao_manual AS n FROM pedidos_reembolso WHERE id = ?", pa)["n"] == 0
    assert m.banco.um("SELECT revisao_manual AS n FROM pedidos_reembolso WHERE id = ?", pb)["n"] == 0
    outro = Banco(str(tmp_path / "clientes.db"))
    atores = [Ator("equipe", m.http("financeiro", "suporte", novo=True).membro_id, papel="financeiro", area="suporte") for _ in range(2)]
    barreira = threading.Barrier(2, timeout=30)

    def trabalho(i: int):
        barreira.wait()
        return _decidir(outro if (i + rodada) % 2 else m.banco, asaas, atores[i], (pa, pb)[i], f"00000000-0000-4000-8000-00000000001{i}")

    with ThreadPoolExecutor(2) as ex:
        res = list(ex.map(trabalho, range(2)))

    assert [r[0] for r in res] == [200, 200], res  # nenhum 500 nem "database is locked"
    assert sorted(asaas.estornos) == ["pay_ana_1", "pay_bia_1"] == sorted(asaas.tentativas_estorno)  # cada cobrança estornada uma vez
    linhas = m.banco.todos("SELECT id, situacao, revisao_manual FROM pedidos_reembolso ORDER BY id")
    assert [l["situacao"] for l in linhas] == ["aprovado", "aprovado"]
    assert sorted(l["revisao_manual"] for l in linhas) == [0, 1], linhas  # o concluído por último fica marcado (antes da correção: [0, 0])
    assert len(m.auditoria("reembolso_aprovado")) == 2
    assert registro.conferir_auditoria(m.banco) is None
