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


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_plan015_c5c_duas_abas_assinando_com_o_duplo_lento_uma_assinatura_no_asaas(tmp_path, rodada):
    """C5-C: duas abas assinam ao mesmo tempo e o Asaas demora. Um 201, um 409 (`em_andamento`), uma assinatura no Asaas, uma intenção
    `concluida` e a reserva liberada."""
    import httpx

    from app import migracoes
    from app.asaas.client import AsaasClient
    from app.servicos import assinaturas as servico
    from app.servicos.base import Ator, ErroDeNegocio
    from tests.duplo_asaas import BASE_URL_DUPLO, DuploAsaas

    duplo = DuploAsaas()

    def lento(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/subscriptions"):
            time.sleep(0.4)
        return duplo.transporte.handle_request(request)

    asaas = AsaasClient(BASE_URL_DUPLO, duplo.chave, http=httpx.Client(transport=httpx.MockTransport(lento)))
    banco = Banco(str(tmp_path / "c5c.db"))
    migracoes.aplicar(banco.con)
    barreira = threading.Barrier(2)

    def aba():
        barreira.wait()
        try:
            servico.assinar(banco, asaas, Ator.cliente("u1"), "u1", "u1@exemplo.com", nome="Fulana de Teste",
                            cpf_cnpj="52998224725", plano="bronze", forma="pix")
            return 201
        except ErroDeNegocio as e:
            return e.status

    with ThreadPoolExecutor(2) as ex:
        resultados = sorted(f.result() for f in [ex.submit(aba), ex.submit(aba)])
    assert resultados == [201, 409]
    assert len([s for s in duplo.assinaturas.values() if not s["deleted"]]) == 1
    assert [i["estado"] for i in banco.todos("SELECT estado FROM cobranca_intencoes WHERE usuario_id = 'u1'")] == ["concluida"]
    assert banco.um("SELECT * FROM operacoes_cobranca WHERE usuario_id = 'u1'") is None
