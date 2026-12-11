"""PLAN-015 C4 (A4-2 a A4-6): novas tentativas só em GET, redirecionamento, resposta não confiável, erro sem corpo cru, logs limpos.

Tudo contra o duplo (`httpx.MockTransport`) ou a simulação local; o `sleep` é trocado (nenhum teste espera de verdade).
"""
from __future__ import annotations

import logging
import re

import httpx
import pytest

from app.asaas.client import AsaasClient, AsaasError
from app.asaas.erros import FRASE_GENERICA
from app.config import Settings
from tests.conftest import entrar
from tests.duplo_asaas import BASE_URL_DUPLO, CHAVE_DUPLO, DuploAsaas

MARCA = "MARCA-DE-TESTE-123"


def com_duplo() -> tuple[AsaasClient, DuploAsaas, list[float]]:
    d = DuploAsaas()
    esperas: list[float] = []
    return AsaasClient(BASE_URL_DUPLO, CHAVE_DUPLO, http=httpx.Client(transport=d.transporte), dormir=esperas.append), d, esperas


def erro_de(fn) -> AsaasError:
    with pytest.raises(AsaasError) as e:
        fn()
    return e.value


def assinar(asaas: AsaasClient) -> dict:
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    return asaas.criar_assinatura(customer=cli["id"], billingType="PIX", value=50.0, nextDueDate="2026-12-30", cycle="MONTHLY", description="x")


def gets(d: DuploAsaas, metodo: str = "GET") -> int:
    return sum(1 for r in d.requisicoes if r.metodo == metodo)


# ------------------------------------------------------------------------------------------------------------- A4-3
def test_get_repete_no_maximo_2_vezes_com_espera_de_0_5_e_1_5():
    asaas, d, esperas = com_duplo()
    sub = assinar(asaas)
    antes = gets(d)
    d.programar("GET", r"/subscriptions/[^/]+", "http", vezes=2, status=503)
    assert asaas.obter_assinatura(sub["id"])["id"] == sub["id"]
    assert gets(d) - antes == 3 and esperas == [0.5, 1.5]


def test_get_desiste_depois_da_segunda_repeticao_e_o_erro_e_certo():
    asaas, d, esperas = com_duplo()
    sub = assinar(asaas)
    antes = gets(d)
    d.programar("GET", r"/subscriptions/[^/]+", "http", vezes=10, status=503)
    e = erro_de(lambda: asaas.obter_assinatura(sub["id"]))
    assert (e.status, e.ambiguo) == (503, False) and gets(d) - antes == 3 and esperas == [0.5, 1.5]


def test_get_repete_depois_de_tempo_esgotado_e_de_conexao_que_falha():
    asaas, d, esperas = com_duplo()
    sub = assinar(asaas)
    d.programar("GET", r"/subscriptions/[^/]+", "timeout_antes")
    d.programar("GET", r"/subscriptions/[^/]+", "timeout_depois")
    assert asaas.obter_assinatura(sub["id"])["id"] == sub["id"] and esperas == [0.5, 1.5]


@pytest.mark.parametrize("metodo, caminho, chamar", [
    ("POST", "/subscriptions", lambda a, s: a.criar_assinatura(customer="cus_1", billingType="PIX", value=1.0, nextDueDate="2026-12-30", cycle="MONTHLY")),
    ("PUT", r"/subscriptions/[^/]+", lambda a, s: a.atualizar_assinatura(s, value=60.0)),
    ("DELETE", r"/subscriptions/[^/]+", lambda a, s: a.cancelar_assinatura(s)),
    ("POST", r"/payments/[^/]+/refund", lambda a, s: a.estornar("pay_1")),
])
@pytest.mark.parametrize("tipo", ["http503", "http429", "timeout_antes", "timeout_depois"])
def test_escrita_nunca_repete(metodo, caminho, chamar, tipo):
    asaas, d, esperas = com_duplo()
    sub = assinar(asaas)
    antes = len(d.requisicoes)
    if tipo == "http503":
        d.programar(metodo, caminho, "http", vezes=5, status=503)
    elif tipo == "http429":
        d.programar(metodo, caminho, "http", vezes=5, status=429, headers={"Retry-After": "1"})
    else:
        d.programar(metodo, caminho, tipo, vezes=5)
    erro_de(lambda: chamar(asaas, sub["id"]))
    assert len(d.requisicoes) - antes == 1 and esperas == []  # uma só tentativa (o duplo registra também a que não chegou)


def test_429_respeita_retry_after_com_teto_de_5_segundos():
    asaas, d, esperas = com_duplo()
    sub = assinar(asaas)
    d.programar("GET", r"/subscriptions/[^/]+", "http", status=429, headers={"Retry-After": "30"})
    d.programar("GET", r"/subscriptions/[^/]+", "http", status=429, headers={"Retry-After": "2"})
    asaas.obter_assinatura(sub["id"])
    assert esperas == [5, 2]


def test_429_com_retry_after_estranho_usa_a_espera_padrao():
    asaas, d, esperas = com_duplo()
    sub = assinar(asaas)
    d.programar("GET", r"/subscriptions/[^/]+", "http", status=429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    asaas.obter_assinatura(sub["id"])
    assert esperas == [0.5]


def test_4xx_de_leitura_nao_repete():
    asaas, d, esperas = com_duplo()
    antes = len(d.requisicoes)
    erro_de(lambda: asaas.obter_cobranca("pay_inexistente"))
    assert len(d.requisicoes) - antes == 1 and esperas == []


# ------------------------------------------------------------------------------------------------------------- A4-2
@pytest.mark.parametrize("status", [301, 302, 307])
@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_redirecionamento_e_erro_e_a_chave_nao_vai_para_o_destino(status, metodo):
    from app.asaas.client import criar_cliente_asaas

    pedidos: list[httpx.Request] = []

    def atender(req: httpx.Request) -> httpx.Response:
        pedidos.append(req)
        return httpx.Response(status, headers={"Location": "https://coletor.example/roubo"})

    s = Settings(_env_file=None, orbita_env="production", asaas_sim_enabled=False, asaas_base_url="https://api-sandbox.asaas.com/v3",
                 asaas_api_key="$aact_hmlg_chave_de_teste_0000000000", asaas_webhook_token="x" * 40)
    asaas = criar_cliente_asaas(s, transporte=httpx.MockTransport(atender), dormir=lambda _: None)
    e = erro_de(lambda: asaas.obter_cobranca("pay_1") if metodo == "GET" else asaas.estornar("pay_1"))
    assert e.codigo == "asaas_redirecionamento" and e.ambiguo is (metodo != "GET")
    assert [p.url.host for p in pedidos] == ["api-sandbox.asaas.com"] * len(pedidos)
    assert len(pedidos) == 1  # nunca segue o Location, nem repete
    assert all(p.headers["access_token"] for p in pedidos)


# ------------------------------------------------------------------------------------------------------------- A4-4
def test_resposta_fora_do_formato_vira_asaas_error_certo_na_leitura_e_ambiguo_na_escrita():
    asaas, d, _ = com_duplo()
    sub = assinar(asaas)
    d.programar("GET", r"/subscriptions/[^/]+/payments", "campo_faltando", campo="data")
    e = erro_de(lambda: asaas.cobrancas_da_assinatura(sub["id"]))
    assert (e.status, e.codigo, e.ambiguo) == (502, "asaas_resposta_invalida", False)
    d.programar("GET", r"/subscriptions/[^/]+/payments", "tipo_errado", campo="data", valor="nao-e-lista")
    assert erro_de(lambda: asaas.cobrancas_da_assinatura(sub["id"])).ambiguo is False
    d.programar("POST", "/customers", "tipo_errado", campo="id", valor=12345)
    assert erro_de(lambda: asaas.criar_cliente(name="Dois", cpfCnpj="11222333000181")).ambiguo is True
    d.programar("POST", "/customers", "campo_faltando", campo="id")
    assert erro_de(lambda: asaas.criar_cliente(name="Tres", cpfCnpj="52998224725")).ambiguo is True


@pytest.mark.parametrize("campo, valor", [("status", "ESTADO_INVENTADO"), ("status", 7), ("value", "50.0"), ("value", True), ("id", ""), ("id", None)])
def test_cobranca_com_campo_de_tipo_errado_e_recusada(campo, valor):
    asaas, d, _ = com_duplo()
    sub = assinar(asaas)
    pagamento = asaas.cobrancas_da_assinatura(sub["id"])[0]["id"]
    d.programar("GET", r"/payments/[^/]+", "tipo_errado", campo=campo, valor=valor)
    e = erro_de(lambda: asaas.obter_cobranca(pagamento))
    assert e.codigo == "asaas_resposta_invalida" and e.ambiguo is False


def test_assinatura_com_status_desconhecido_e_item_da_lista_sem_id_texto_sao_recusados():
    asaas, d, _ = com_duplo()
    sub = assinar(asaas)
    d.programar("GET", r"/subscriptions/[^/]+", "tipo_errado", campo="status", valor="XYZ")
    assert erro_de(lambda: asaas.obter_assinatura(sub["id"])).codigo == "asaas_resposta_invalida"
    d.programar("GET", r"/subscriptions/[^/]+/payments", "tipo_errado", campo="data.0.id", valor=99)
    assert erro_de(lambda: asaas.cobrancas_da_assinatura(sub["id"])).codigo == "asaas_resposta_invalida"


def test_resposta_json_que_nao_e_objeto_e_recusada():
    def atender(req):
        return httpx.Response(200, json=["lista", "no", "lugar", "do", "objeto"])

    asaas = AsaasClient(BASE_URL_DUPLO, CHAVE_DUPLO, http=httpx.Client(transport=httpx.MockTransport(atender)), dormir=lambda _: None)
    assert erro_de(lambda: asaas.obter_cobranca("pay_1")).ambiguo is False
    assert erro_de(lambda: asaas.estornar("pay_1")).ambiguo is True


def test_resposta_boa_continua_passando():
    asaas, d, _ = com_duplo()
    sub = assinar(asaas)
    assert asaas.obter_assinatura(sub["id"])["status"] == "ACTIVE"
    [cob] = asaas.cobrancas_da_assinatura(sub["id"])
    assert asaas.obter_cobranca(cob["id"])["value"] == 50.0


# ------------------------------------------------------------------------------------------------------------- A4-5
def tudo_logado(caplog) -> str:
    return "\n".join([caplog.text] + [r.getMessage() + (r.exc_text or "") for r in caplog.records])


def test_corpo_nao_json_com_texto_marcado_nao_aparece_no_erro_nem_no_log(caplog):
    asaas, d, _ = com_duplo()
    d.programar("GET", r"/payments/[^/]+", "http", vezes=3, status=502, corpo=f"<html>{MARCA}</html>".encode())
    with caplog.at_level(logging.DEBUG):
        e = erro_de(lambda: asaas.obter_cobranca("pay_1"))
    assert e.codigo == "http_502" and e.descricao == FRASE_GENERICA
    assert MARCA not in str(e) + repr(e.erros) + e.descricao + tudo_logado(caplog)
    assert "http_502" in tudo_logado(caplog)  # o log tem o tipo e o código


def test_corpo_json_com_codigo_desconhecido_e_texto_livre_vira_frase_fixa(caplog):
    def atender(req):
        return httpx.Response(400, json={"errors": [{"code": "codigo_novo", "description": MARCA}]})

    asaas = AsaasClient(BASE_URL_DUPLO, CHAVE_DUPLO, http=httpx.Client(transport=httpx.MockTransport(atender)), dormir=lambda _: None)
    with caplog.at_level(logging.DEBUG):
        e = erro_de(lambda: asaas.estornar("pay_1"))
    assert e.codigo == "codigo_novo" and e.descricao == FRASE_GENERICA
    assert MARCA not in str(e) + repr(e.erros) + tudo_logado(caplog)


def test_codigo_com_texto_livre_no_lugar_do_codigo_cai_em_http_status():
    def atender(req):
        return httpx.Response(400, json={"errors": [{"code": f"<script>{MARCA}</script>", "description": "x"}]})

    asaas = AsaasClient(BASE_URL_DUPLO, CHAVE_DUPLO, http=httpx.Client(transport=httpx.MockTransport(atender)), dormir=lambda _: None)
    e = erro_de(lambda: asaas.estornar("pay_1"))
    assert e.codigo == "http_400" and MARCA not in str(e) + repr(e.erros)


def test_codigo_conhecido_tem_frase_fixa_do_mapa():
    from app.asaas.erros import FRASES, frase_do_codigo

    assert "Transação não autorizada" in FRASES["invalid_creditCard"]
    assert frase_do_codigo("invalid_cpfCnpj") == FRASES["invalid_cpfCnpj"]
    assert frase_do_codigo("qualquer_outro") == FRASE_GENERICA == "Não foi possível concluir com o meio de pagamento agora. Tente de novo em instantes."
    assert all(len(v) < 160 and MARCA not in v for v in FRASES.values())


def test_texto_cru_do_asaas_nao_chega_na_resposta_da_api(api):
    http, _, banco = api
    entrar(http, banco)
    d = DuploAsaas()
    http.app.state.asaas = AsaasClient(BASE_URL_DUPLO, CHAVE_DUPLO, http=httpx.Client(transport=d.transporte), dormir=lambda _: None)
    d.programar("POST", "/customers", "http", status=502, corpo=f"<html>{MARCA}</html>".encode())
    r = http.post("/billing/assinatura", json={"nome": "Teste Silva", "cpf_cnpj": "529.982.247-25", "plano": "prata", "forma": "pix"})
    assert r.status_code == 502 and MARCA not in r.text


# ------------------------------------------------------------------------------------------------------------- A4-6
CARTAO = {"titular": "TESTE SILVA", "numero": "4444444444444444", "mes": "12", "ano": "2030", "cvv": "917"}
CARTAO_RECUSADO = {**CARTAO, "numero": "5184019740373151"}
CPF = "52998224725"
EMAIL = "teste@exemplo.com"


def segredos() -> dict[str, str]:
    from app.config import get_settings

    s = get_settings()
    return {"cartao": CARTAO["numero"], "cartao_recusado": CARTAO_RECUSADO["numero"], "cpf": CPF, "cpf_formatado": "529.982.247-25",
            "email": EMAIL, "access_token": s.asaas_api_key, "token_webhook": s.asaas_webhook_token}


def varrer(texto: str, onde: str) -> None:
    for nome, valor in segredos().items():
        assert valor not in texto, f"{nome} apareceu em {onde}"
    assert not re.search(r"\b917\b", texto) and '"ccv"' not in texto and "'ccv'" not in texto, f"CVV em {onde}"


def test_fluxos_com_cartao_e_cpf_nao_deixam_dado_sensivel_no_log_nem_no_banco(api, caplog):
    http, store, banco = api
    entrar(http, banco, "u1", EMAIL)
    with caplog.at_level(logging.DEBUG):
        r = http.post("/billing/assinatura", json={"nome": "Teste Silva", "cpf_cnpj": "529.982.247-25", "plano": "prata", "forma": "cartao", "cartao": CARTAO})
        assert r.status_code == 201, r.text
        recusado = http.post("/billing/assinatura", json={"nome": "Teste Silva", "cpf_cnpj": "529.982.247-25", "plano": "ouro", "forma": "cartao", "cartao": CARTAO_RECUSADO})
        assert recusado.status_code >= 400
        http.get("/billing/assinatura")
        http.post("/billing/assinatura/reembolso")
        http.post("/webhooks/asaas", json={"event": "PAYMENT_CONFIRMED"}, headers={"asaas-access-token": "token-errado-de-teste"})
    varrer(tudo_logado(caplog), "caplog")
    varrer(r.text.replace(EMAIL, "") + recusado.text, "respostas")
    dump = "\n".join(banco.con.iterdump())
    for nome in ("cartao", "cartao_recusado", "access_token", "token_webhook"):
        assert segredos()[nome] not in dump, f"{nome} no banco"
    assert '"ccv"' not in dump and not re.search(r"\b917\b", dump)
    # o CPF fica numa só tabela, por desenho (nota fiscal): `assinantes.cpf_cnpj`
    fora = [l for l in dump.splitlines() if CPF in l and not l.startswith('INSERT INTO "assinantes" ')]
    assert fora == [], "CPF inteiro fora de `assinantes`"


def test_falha_do_asaas_com_cartao_nao_loga_o_cartao(api, caplog):
    http, _, banco = api
    entrar(http, banco)
    d = DuploAsaas()
    http.app.state.asaas = AsaasClient(BASE_URL_DUPLO, CHAVE_DUPLO, http=httpx.Client(transport=d.transporte), dormir=lambda _: None)
    d.programar("POST", "/subscriptions", "timeout_depois")
    with caplog.at_level(logging.DEBUG):
        http.post("/billing/assinatura", json={"nome": "Teste Silva", "cpf_cnpj": "529.982.247-25", "plano": "prata", "forma": "cartao", "cartao": CARTAO})
    varrer(tudo_logado(caplog), "caplog")
