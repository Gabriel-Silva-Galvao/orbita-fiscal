"""PLAN-012 C2 (QA-095): o cliente do Asaas separa a falha CERTA (o pedido não chegou ao Asaas) da AMBÍGUA (pode ter sido
executado). Para um estorno, a segunda não pode ser tratada como "não aconteceu". Sem rede: `httpx.MockTransport`."""
from __future__ import annotations

import httpx
import pytest

from app.asaas.client import AsaasClient, AsaasError


def cliente(handler) -> AsaasClient:
    return AsaasClient("http://asaas.invalido/v3", "chave-falsa-de-teste", http=httpx.Client(transport=httpx.MockTransport(handler)))


def levanta(exc: Exception):
    def handler(request: httpx.Request):
        raise exc

    return handler


@pytest.mark.parametrize("exc", [httpx.ConnectError("recusada"), httpx.ConnectTimeout("sem rota"), httpx.PoolTimeout("sem conexao livre")])
def test_nao_conectou_e_falha_certa_503(exc):
    with pytest.raises(AsaasError) as e:
        cliente(levanta(exc)).estornar("pay_1")
    assert e.value.status == 503 and e.value.codigo == "asaas_indisponivel"
    assert e.value.ambiguo is False


@pytest.mark.parametrize("exc", [
    httpx.ReadTimeout("sem resposta"), httpx.WriteTimeout("parou ao enviar"), httpx.ReadError("caiu"),
    httpx.RemoteProtocolError("fechou sem responder"), httpx.WriteError("parou ao enviar"),
])
def test_sem_resposta_depois_de_enviar_e_ambiguo_504(exc):
    with pytest.raises(AsaasError) as e:
        cliente(levanta(exc)).estornar("pay_1")
    assert e.value.status == 504 and e.value.codigo == "asaas_sem_resposta"
    assert e.value.ambiguo is True


def test_4xx_e_falha_certa_com_o_codigo_original():
    c = cliente(lambda r: httpx.Response(400, json={"errors": [{"code": "invalid_action", "description": "Cobrança não estornável."}]}))
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")
    assert e.value.status == 400 and e.value.codigo == "invalid_action" and e.value.ambiguo is False


def test_5xx_numa_escrita_e_ambiguo_mas_numa_leitura_nao():
    c = cliente(lambda r: httpx.Response(500, json={"errors": [{"code": "x", "description": "falhou"}]}))
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")  # POST: o Asaas pode ter estornado e falhado ao responder
    assert e.value.status == 500 and e.value.ambiguo is True
    with pytest.raises(AsaasError) as e:
        c.obter_cobranca("pay_1")  # GET: sem efeito
    assert e.value.status == 500 and e.value.ambiguo is False


def test_o_erro_certo_de_leitura_por_falta_de_conexao_nao_vaza_detalhe_alem_do_tipo():
    with pytest.raises(AsaasError) as e:
        cliente(levanta(httpx.ConnectError("http://10.0.0.1:9/segredo"))).obter_cobranca("pay_1")
    assert "10.0.0.1" not in e.value.descricao


def test_sucesso_continua_igual():
    assert cliente(lambda r: httpx.Response(200, json={"id": "pay_1", "status": "REFUNDED"})).estornar("pay_1")["status"] == "REFUNDED"


# --- Decisão do dono (06/12/2026): numa escrita, 408/409/423/425/429 também são ambíguos; outros 4xx continuam certos.
@pytest.mark.parametrize("status", [408, 409, 423, 425, 429])
def test_4xx_ambiguos_numa_escrita(status):
    c = cliente(lambda r: httpx.Response(status, json={"errors": [{"code": "x", "description": "d"}]}))
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")
    assert e.value.status == status and e.value.ambiguo is True
    with pytest.raises(AsaasError) as e:
        c.obter_cobranca("pay_1")  # leitura: sempre certa
    assert e.value.ambiguo is False


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 405, 410, 422])
def test_outros_4xx_continuam_certos_numa_escrita(status):
    c = cliente(lambda r: httpx.Response(status, json={"errors": [{"code": "x", "description": "d"}]}))
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")
    assert e.value.ambiguo is False


# --- Resposta que chegou mas não dá para ler: nunca uma exceção solta; numa escrita é ambígua.
FORMAS_ERRO = {
    "nao_json": httpx.Response(400, text="<html>oops</html>"),
    "lista": httpx.Response(400, json=[1, 2]),
    "escalar": httpx.Response(400, json="erro"),
    "errors_nao_lista": httpx.Response(400, json={"errors": "x"}),
    "item_sem_code": httpx.Response(400, json={"errors": [{"description": "sem codigo"}]}),
    "item_nao_dict": httpx.Response(400, json={"errors": ["x"]}),
    "item_sem_description": httpx.Response(400, json={"errors": [{"code": "c1"}]}),
}


@pytest.mark.parametrize("forma", sorted(FORMAS_ERRO))
def test_corpo_de_erro_estranho_vira_asaas_error(forma):
    resp = FORMAS_ERRO[forma]
    c = cliente(lambda r: resp)
    with pytest.raises(AsaasError) as e:
        c.obter_cobranca("pay_1")
    assert e.value.status == 400 and e.value.ambiguo is False and e.value.codigo
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")
    assert e.value.status == 400 and e.value.codigo


def test_corpo_de_erro_estranho_com_4xx_comum_numa_escrita_segue_certo():
    c = cliente(lambda r: httpx.Response(400, json=[1]))
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")
    assert e.value.codigo == "http_400" and e.value.ambiguo is False


def test_2xx_que_nao_e_json_numa_escrita_e_ambiguo_e_na_leitura_certo():
    c = cliente(lambda r: httpx.Response(200, text="ok sem json"))
    with pytest.raises(AsaasError) as e:
        c.estornar("pay_1")
    assert e.value.ambiguo is True and e.value.status == 502
    with pytest.raises(AsaasError) as e:
        c.obter_cobranca("pay_1")
    assert e.value.ambiguo is False and e.value.status == 502


def test_ambiguo_e_o_padrao_do_construtor():
    assert AsaasError(500, [{"code": "c", "description": "d"}]).ambiguo is True


# --- Nada de URL, chave ou descrição crua do Asaas na mensagem (QA-041), também no caminho do tempo esgotado.
def test_mensagem_do_timeout_nao_vaza_url_nem_chave():
    exc = httpx.ReadTimeout("timeout em http://asaas.invalido/v3/payments/pay_1/refund com chave-falsa-de-teste")
    with pytest.raises(AsaasError) as e:
        cliente(levanta(exc)).estornar("pay_1")
    texto = str(e.value) + e.value.descricao + repr(e.value.erros)
    for proibido in ("asaas.invalido", "chave-falsa-de-teste", "pay_1", "http://"):
        assert proibido not in texto
    assert "ReadTimeout" in e.value.descricao


def test_resposta_ilegivel_nao_vaza_o_corpo():
    with pytest.raises(AsaasError) as e:
        cliente(lambda r: httpx.Response(200, text="SEGREDO-DO-CORPO")).estornar("pay_1")
    assert "SEGREDO" not in str(e.value)


# Regressão do lado do cliente: a API do cliente trata os dois como falha do Asaas (502), como antes.
@pytest.mark.parametrize("exc", [httpx.ConnectError("x"), httpx.ReadTimeout("x")])
def test_erro_asaas_do_cliente_continua_502(exc):
    from app.servicos.assinaturas import erro_asaas

    with pytest.raises(AsaasError) as e:
        cliente(levanta(exc)).obter_assinatura("sub_1")
    erro = erro_asaas(e.value)
    assert erro.status == 502
