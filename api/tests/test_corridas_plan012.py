"""PLAN-012 corridas (`-m corridas`). C3: leituras e negativas simultâneas da equipe mantêm a cadeia da auditoria e o dedupe do 403."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import Banco
from app.servicos import negativas, registro
from app.servicos.base import Ator
from app.servicos.clientes_equipe import buscar

from .helpers_plan012 import novo_mundo, semear_cliente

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
