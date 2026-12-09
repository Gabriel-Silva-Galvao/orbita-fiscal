"""PLAN-014 corridas (`-m corridas`). ARES-SEC-050: a decisão de A (mesmo CPF/CNPJ de B) está em curso e o processo que a abriu a encerra como
"não confirmado" (dois `Banco` no MESMO arquivo como dois processos da API) enquanto a rotina por prazo roda sobre B vencido. Em qualquer
intercalação B nunca é estornado nem aprovado pela rotina (A em curso já conta como reembolso anterior, e `nao_confirmado` marca B na mesma
transação), nenhum 500 nem "database is locked", e B termina com a faixa "Revisão manual"."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app.asaas.client import AsaasError
from app.db import Banco
from app.servicos import assinaturas, registro

from .helpers_plan012 import DOCUMENTO_CHAVE, novo_mundo, semear_cliente, semear_pedido
from .test_corridas_plan013 import AsaasPorAssinatura

pytestmark = pytest.mark.corridas

INICIADA = 1_796_000_000.0  # o `decisao_iniciada_em` que `semear_pedido` grava com decisão pendente


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_ares_sec_050_rotina_e_nao_confirmado_de_a_em_paralelo_nunca_aprovam_b(tmp_path, rodada):
    m = novo_mundo(tmp_path)
    asaas = AsaasPorAssinatura()
    asaas.pausa_estorno = 0.03
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="529.982.247-25")
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    for c in (a, b):
        m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    pa = semear_pedido(m, a, prazo="2026-12-09", decisao_pendente="aprovar", decisao_estado="em_curso")  # A: estorno em curso, resposta ainda não veio
    pb = semear_pedido(m, b, prazo="2026-12-01")  # B: vencido, nasceu sem faixa
    assert m.banco.um("SELECT revisao_manual AS n FROM pedidos_reembolso WHERE id = ?", pb)["n"] == 0
    outro = Banco(str(tmp_path / "clientes.db"))
    vinculo = assinaturas.Vinculo("em_curso", INICIADA, DOCUMENTO_CHAVE)
    resultado = assinaturas.ResultadoEstorno(["pay_ana_1"], AsaasError(504, [{"code": "asaas_sem_resposta", "description": "x"}], ambiguo=True), certo=False)
    barreira = threading.Barrier(2, timeout=30)

    def rotina_por_prazo():
        barreira.wait()
        try:
            return assinaturas.aprovar_vencidos(outro if rodada % 2 else m.banco, asaas, date(2026, 12, 7))
        except BaseException as e:  # noqa: BLE001 - `database is locked` etc. contam como falha do teste
            return f"{type(e).__name__}: {e}"

    def a_nao_confirmado():
        barreira.wait()
        try:
            assinaturas.encerrar_falha_do_estorno(m.banco if rodada % 2 else outro, pa, resultado, vinculo)
            return "ok"
        except BaseException as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as ex:
        f_rotina, f_marca = ex.submit(rotina_por_prazo), ex.submit(a_nao_confirmado)
        r_rotina, r_marca = f_rotina.result(), f_marca.result()

    assert r_marca == "ok", r_marca
    assert isinstance(r_rotina, dict), r_rotina  # nenhum 500 nem "database is locked"
    assert r_rotina["aprovados"] == 0, r_rotina  # antes da correção: B era estornado e aprovado
    assert asaas.tentativas_estorno == [] and asaas.estornos == [], asaas.tentativas_estorno
    linha_b = m.banco.um("SELECT situacao, revisao_manual FROM pedidos_reembolso WHERE id = ?", pb)
    assert (linha_b["situacao"], linha_b["revisao_manual"]) == ("em_analise", 1), linha_b
    linha_a = m.banco.um("SELECT situacao, decisao_pendente, decisao_estado FROM pedidos_reembolso WHERE id = ?", pa)
    assert (linha_a["situacao"], linha_a["decisao_pendente"], linha_a["decisao_estado"]) == ("em_analise", "aprovar", "nao_confirmado"), linha_a
    assert m.auditoria("reembolso_aprovado") == []
    assert registro.conferir_auditoria(m.banco) is None
