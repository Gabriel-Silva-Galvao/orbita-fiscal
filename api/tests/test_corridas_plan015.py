"""PLAN-015 corridas (`-m corridas`, 3 rodadas). ARES-SEC-051 (C1): a rotina `limpeza` e o "Sair" da aba ociosa ao mesmo tempo, em dois `Banco` do
MESMO arquivo (dois processos). Em qualquer intercalação a outra área do mesmo login nunca sobrevive ao "Sair", sem 500 nem "database is locked"."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import rotinas
from app.db import Banco
from app.equipe.main import create_equipe_app
from app.servicos import registro

from .conftest import EquipeSemeada
from .test_equipe_troca_area_d12 import DENTRO, bilhete_de, resgatar
from .test_equipe_v1 import EU, SESSAO, com_cookie, cookie_de

pytestmark = pytest.mark.corridas


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_ares_sec_051_limpeza_e_sair_ao_mesmo_tempo_a_outra_area_nunca_sobrevive(tmp_path, rodada):
    caminho = str(tmp_path / "identidade.db")
    eq = EquipeSemeada(Banco(caminho))
    app_a, app_b = create_equipe_app(eq.banco), create_equipe_app(Banco(caminho))
    outro = Banco(caminho)  # a rotina roda noutro "processo"
    http = TestClient(app_a, client=(DENTRO, 50000))
    _, tok_sup, bilhete = bilhete_de(app_a, eq)
    res = resgatar(TestClient(app_a, client=(DENTRO, 50000)), "admin", bilhete)
    assert res.status_code == 200, res.text
    tok_adm = cookie_de(res)[1]
    eq.banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ultimo_uso - 3600 WHERE area = 'suporte'")  # a aba do suporte parou
    barreira = threading.Barrier(2, timeout=30)

    def faz_limpeza():
        barreira.wait()
        try:
            return rotinas.limpeza(outro, time.time())
        except BaseException as e:  # noqa: BLE001 - `database is locked` etc. contam como falha do teste
            return f"{type(e).__name__}: {e}"

    def faz_sair():
        barreira.wait()
        try:
            cliente = TestClient(app_b if rodada % 2 else app_a, client=(DENTRO, 50001))
            return cliente.delete(SESSAO, headers=com_cookie("suporte", tok_sup)).status_code
        except BaseException as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as ex:
        f_limpeza, f_sair = ex.submit(faz_limpeza), ex.submit(faz_sair)
        r_limpeza, r_sair = f_limpeza.result(), f_sair.result()

    assert isinstance(r_limpeza, dict), r_limpeza  # nenhum 500 nem "database is locked"
    assert r_sair == 204, r_sair
    assert http.get(EU, headers=com_cookie("admin", tok_adm)).status_code == 401  # antes da correção: 200 (o admin. sobrevivia)
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes")["n"] == 0
    assert eq.banco.um("SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'saiu'")["n"] == 1  # só a viva
    assert registro.conferir_auditoria(eq.banco) is None
