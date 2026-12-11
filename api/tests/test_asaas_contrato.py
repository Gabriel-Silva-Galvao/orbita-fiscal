"""PLAN-015 C3 (A3-1..A3-3): contrato do Asaas, duplo de testes e guarda de rede. Sem nenhuma chamada de rede externa.

- A3-1: a MESMA sequência (cliente -> assinatura -> cobranças -> estorno -> cancelar) roda contra a simulação local e contra
  o duplo (`duplo_asaas.py`, `httpx.MockTransport`) e dá o mesmo resultado nos pontos que o contrato fixa (chaves, tipos de
  id, status, códigos de erro).
- A3-2: o duplo programa cada tipo de falha e o cliente real classifica falha certa x ambígua.
- A3-3: guarda de rede: falha se algum teste deste módulo abrir conexão fora de loopback/`testserver`, e varredura estática
  dos endereços de `AsaasClient(...)` em `api/tests`.

O formato das respostas (`asaas_contrato/*.json`) é o DOCUMENTADO da API v3, NÃO gravado do Asaas real: conferir no sandbox
(PLAN-016). Estes testes provam que a simulação e o duplo concordam entre si; não provam nada sobre o Asaas real.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.asaas.client import AsaasClient, AsaasError
from app.asaas_sim.store import Store
from app.config import get_settings
from app.db import Banco
from app.main import create_app

from tests.duplo_asaas import CHAVE_DUPLO, DuploAsaas, PASTA

CHAVE_SIM = get_settings().asaas_api_key
CARTAO_OK = {"holderName": "TESTE SILVA", "number": "4444 4444 4444 4444", "expiryMonth": "12", "expiryYear": "2030", "ccv": "123"}
CARTAO_RECUSADO = {**CARTAO_OK, "number": "5184 0197 4037 3151"}
TITULAR = {"name": "Teste Silva", "email": "teste@exemplo.com.br", "cpfCnpj": "52998224725", "postalCode": "30140000", "addressNumber": "1", "phone": "31999999999"}
HOSTS_PERMITIDOS = {"localhost", "127.0.0.1", "::1", "testserver"}


# --------------------------------------------------------------------------------------------------- guarda de rede (A3-3)
class RedeBloqueada(AssertionError):
    """Um teste tentou falar com fora de loopback. É AssertionError para não ser engolida como erro de conexão."""


class Guarda:
    def __init__(self) -> None:
        self.tentativas: list[str] = []
        self.esperadas = False


def _host_local(host: object) -> bool:
    if host in (None, "") or str(host).lower() in HOSTS_PERMITIDOS:
        return True
    try:
        return ipaddress.ip_address(str(host).strip("[]")).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def guarda_de_rede(monkeypatch):
    """Sem rede externa: DNS de nome que não seja local e `connect` para IP que não seja loopback levantam RedeBloqueada.
    No fim, qualquer tentativa registrada derruba o teste, mesmo que o código tenha engolido a exceção."""
    g = Guarda()
    getaddrinfo_original = socket.getaddrinfo
    connect_original, connect_ex_original = socket.socket.connect, socket.socket.connect_ex

    def getaddrinfo(host, *a, **k):
        if not _host_local(host):
            g.tentativas.append(f"dns:{host}")
            raise RedeBloqueada(f"consulta DNS externa bloqueada: {host!r}")
        return getaddrinfo_original(host, *a, **k)

    def checar(endereco):
        if isinstance(endereco, tuple) and endereco and not _host_local(endereco[0]):
            g.tentativas.append(f"connect:{endereco[0]}")
            raise RedeBloqueada(f"conexão externa bloqueada: {endereco[0]!r}")

    def connect(self, endereco):
        checar(endereco)
        return connect_original(self, endereco)

    def connect_ex(self, endereco):
        checar(endereco)
        return connect_ex_original(self, endereco)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    yield g
    if not g.esperadas:
        assert not g.tentativas, f"teste abriu conexão externa: {g.tentativas}"


def test_a3_3_guarda_bloqueia_dns_e_conexao_externa(guarda_de_rede):
    guarda_de_rede.esperadas = True
    with pytest.raises(RedeBloqueada):
        socket.getaddrinfo("api.asaas.com", 443)
    with pytest.raises(RedeBloqueada):
        socket.create_connection(("203.0.113.7", 80), timeout=1)  # TEST-NET-3: o bloqueio acontece antes de qualquer pacote
    with pytest.raises(RedeBloqueada):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect_ex(("198.51.100.9", 443))
    # `create_connection` resolve o IP literal antes de conectar: o bloqueio pega já na resolução; `connect_ex` direto pega no connect
    assert guarda_de_rede.tentativas == ["dns:api.asaas.com", "dns:203.0.113.7", "connect:198.51.100.9"]


def test_a3_3_guarda_pega_o_cliente_httpx_padrao_apontado_para_fora(guarda_de_rede):
    """O `AsaasClient` sem `http=` (cliente de produção) apontado para o sandbox ou a produção não chega à rede."""
    guarda_de_rede.esperadas = True
    for url in ("https://api-sandbox.asaas.com/v3", "https://api.asaas.com/v3", "http://203.0.113.7/v3"):
        with pytest.raises(RedeBloqueada):
            AsaasClient(url, "$aact_hmlg_falsa").obter_cobranca("pay_1")
    assert len(guarda_de_rede.tentativas) == 3


def test_a3_3_guarda_deixa_o_loopback_passar():
    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(1)
        cliente = socket.create_connection(("127.0.0.1", servidor.getsockname()[1]), timeout=2)
        cliente.close()
    finally:
        servidor.close()


_ENDERECO = re.compile(r"""AsaasClient\(\s*f?["']([^"']+)["']""")


def hosts_fora_da_lista(codigo: str) -> list[str]:
    """Hosts de `AsaasClient("<url>", ...)` que não são loopback, `testserver` nem reservados (.invalido/.invalid)."""
    achados = []
    for url in _ENDERECO.findall(codigo):
        host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
        if not (_host_local(host) or host.endswith((".invalido", ".invalid"))):
            achados.append(host)
    return achados


def test_a3_3_varredura_acha_endereco_externo():
    assert hosts_fora_da_lista('AsaasClient("https://api.asaas.com/v3", k)') == ["api.asaas.com"]
    assert hosts_fora_da_lista("AsaasClient('https://api-sandbox.asaas.com/v3', k)") == ["api-sandbox.asaas.com"]
    assert hosts_fora_da_lista('AsaasClient("http://127.0.0.1:1/v3", k)') == []
    assert hosts_fora_da_lista('AsaasClient("http://testserver/asaas-sim/v3", k)') == []
    assert hosts_fora_da_lista('AsaasClient("http://asaas.invalido/v3", k)') == []


def test_a3_3_nenhum_asaas_client_dos_testes_aponta_para_fora():
    pasta = Path(__file__).parent
    fora = {}
    for arq in sorted(pasta.glob("*.py")):
        if arq.name == Path(__file__).name:
            continue  # este módulo traz exemplos de endereços externos de propósito, no teste da varredura
        achados = hosts_fora_da_lista(arq.read_text(encoding="utf-8"))
        if achados:
            fora[arq.name] = achados
    assert not fora, f"AsaasClient de teste apontado para fora de loopback/testserver: {fora}"


# --------------------------------------------------------------------------------------------------------- os dois lados
def lado_simulacao(tmp_path) -> AsaasClient:
    store = Store(enviar=lambda url, corpo, headers: 200)
    http = TestClient(create_app(store, banco=Banco(str(tmp_path / "t.db"))))
    store.webhooks.clear()  # só a simulação: sem o webhook da Órbita cadastrado pela API
    return AsaasClient("http://testserver/asaas-sim/v3", CHAVE_SIM, http=http)


def lado_duplo() -> tuple[AsaasClient, DuploAsaas]:
    d = DuploAsaas()
    return d.cliente(), d


@pytest.fixture(params=["simulacao", "duplo"])
def lado(request, tmp_path) -> AsaasClient:
    return lado_simulacao(tmp_path) if request.param == "simulacao" else lado_duplo()[0]


def erro_de(fn) -> tuple[int, str, bool]:
    with pytest.raises(AsaasError) as e:
        fn()
    return e.value.status, e.value.codigo, e.value.ambiguo


def listar_assinaturas(asaas: AsaasClient, **filtros) -> dict:
    """Listagem `GET /subscriptions` (o cliente real ainda não tem `listar_assinaturas`: é do C5)."""
    return asaas._req("GET", "/subscriptions", params=filtros)


def corpo_assinatura(cliente: str, forma: str, **extra) -> dict:
    base = {"customer": cliente, "billingType": forma, "value": 50.0, "nextDueDate": "2026-12-30", "cycle": "MONTHLY", "description": "Órbita Pro"}
    if forma == "CREDIT_CARD":
        base |= {"creditCard": CARTAO_OK, "creditCardHolderInfo": TITULAR, "remoteIp": "127.0.0.1"}
    return base | extra


def prefixo(id_: str) -> str:
    return id_.split("_")[0]


def rodar_sequencia(asaas: AsaasClient, forma: str) -> dict:
    """A sequência de A3-1. Devolve só o que o CONTRATO fixa (chaves, prefixos de id, status, códigos), nunca id nem data."""
    p: dict = {}
    ref = "orbita:v1:u-1:a"

    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="529.982.247-25", email="teste@exemplo.com.br", externalReference="u-1")
    p["cliente.chaves"] = sorted(cli)
    p["cliente.id"] = prefixo(cli["id"])
    p["cliente.cpf"] = (cli["cpfCnpj"], cli["personType"], cli["deleted"], cli["externalReference"])
    p["cliente.cpf_invalido"] = erro_de(lambda: asaas.criar_cliente(name="Sem documento", cpfCnpj="123"))
    p["cliente.sem_documento"] = erro_de(lambda: asaas.criar_cliente(name="Sem documento"))

    p["assinatura.cliente_inexistente"] = erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura("cus_inexistente", forma)))
    p["assinatura.sem_valor"] = erro_de(lambda: asaas.criar_assinatura(**{k: v for k, v in corpo_assinatura(cli["id"], forma).items() if k != "value"}))
    p["assinatura.ciclo_invalido"] = erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], forma, cycle="DAILY")))
    p["assinatura.forma_invalida"] = erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], "DINHEIRO")))
    if forma == "CREDIT_CARD":
        p["assinatura.cartao_recusado"] = erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], forma, creditCard=CARTAO_RECUSADO, externalReference="recusada")))
        p["assinatura.cartao_recusado.nada_gravado"] = listar_assinaturas(asaas, externalReference="recusada")["totalCount"]
        p["assinatura.cartao_sem_titular"] = erro_de(lambda: asaas.criar_assinatura(**{k: v for k, v in corpo_assinatura(cli["id"], forma).items() if k != "creditCardHolderInfo"}))

    sub = asaas.criar_assinatura(**corpo_assinatura(cli["id"], forma, externalReference=ref))
    p["assinatura.chaves"] = sorted(sub)
    p["assinatura.id"] = prefixo(sub["id"])
    p["assinatura.valores"] = (sub["status"], sub["deleted"], sub["billingType"], sub["cycle"], sub["value"], sub["customer"] == cli["id"], sub["externalReference"])

    lista = listar_assinaturas(asaas, externalReference=ref)
    p["lista.envelope"] = sorted(lista)
    p["lista.valores"] = (lista["object"], lista["totalCount"], lista["hasMore"], len(lista["data"]))
    p["lista.item"] = sorted(lista["data"][0])
    p["lista.filtros"] = (
        listar_assinaturas(asaas, customer=cli["id"], status="ACTIVE")["totalCount"],
        listar_assinaturas(asaas, status="INACTIVE", externalReference=ref)["totalCount"],
        listar_assinaturas(asaas, externalReference="orbita:v1:u-9:z")["totalCount"],
    )
    p["assinatura.obter"] = sorted(asaas.obter_assinatura(sub["id"]))

    envelope = asaas._req("GET", f"/subscriptions/{sub['id']}/payments", params={"offset": 0, "limit": 100})
    p["cobrancas.envelope"] = (sorted(envelope), envelope["object"], envelope["totalCount"], envelope["hasMore"], envelope["limit"], envelope["offset"])
    [cob] = asaas.cobrancas_da_assinatura(sub["id"])
    p["cobranca.chaves"] = sorted(cob)
    p["cobranca.id"] = prefixo(cob["id"])
    p["cobranca.valores"] = (cob["status"], cob["billingType"], cob["value"], cob["subscription"] == sub["id"], cob["customer"] == cli["id"], cob["deleted"], cob["paymentDate"] is None)
    p["cobranca.obter"] = sorted(asaas.obter_cobranca(cob["id"]))
    p["cobranca.inexistente"] = erro_de(lambda: asaas.obter_cobranca("pay_inexistente"))

    if forma == "PIX":
        qr = asaas.pix_qrcode(cob["id"])
        p["pix"] = (sorted(qr), qr["payload"].startswith("000201"), bool(qr["encodedImage"]))
        p["boleto.em_pix"] = erro_de(lambda: asaas.linha_digitavel(cob["id"]))
    elif forma == "BOLETO":
        linha = asaas.linha_digitavel(cob["id"])
        p["boleto"] = (sorted(linha), len(linha["identificationField"]), len(linha["barCode"]), bool(cob["bankSlipUrl"]))
        p["pix.em_boleto"] = erro_de(lambda: asaas.pix_qrcode(cob["id"]))
    else:
        p["cartao.cobranca"] = sorted(cob["creditCard"])
        p["cartao.final"] = cob["creditCard"]["creditCardNumber"]
        p["pix.em_cartao"] = erro_de(lambda: asaas.pix_qrcode(cob["id"]))
        p["boleto.em_cartao"] = erro_de(lambda: asaas.linha_digitavel(cob["id"]))

    if forma == "CREDIT_CARD":
        p["cartao.confirmar_manual"] = erro_de(lambda: asaas.confirmar_no_sandbox(cob["id"]))
    else:
        p["estorno.pendente"] = erro_de(lambda: asaas.estornar(cob["id"]))
        pago = asaas.confirmar_no_sandbox(cob["id"])
        p["pagamento.confirmado"] = (sorted(pago), pago["status"], pago["paymentDate"] is not None)
        p["pagamento.confirmar_de_novo"] = erro_de(lambda: asaas.confirmar_no_sandbox(cob["id"]))

    estornada = asaas.estornar(cob["id"], descricao="Reembolso em até 7 dias (CDC, art. 49)")
    p["estorno.cobranca"] = (sorted(estornada), estornada["status"], len(estornada["refunds"]))
    p["estorno.item"] = (sorted(estornada["refunds"][0]), estornada["refunds"][0]["status"], estornada["refunds"][0]["value"], estornada["refunds"][0]["description"])
    p["estorno.de_novo"] = erro_de(lambda: asaas.estornar(cob["id"]))
    p["estorno.inexistente"] = erro_de(lambda: asaas.estornar("pay_inexistente"))

    apagada = asaas.cancelar_assinatura(sub["id"])
    p["cancelar"] = (sorted(apagada), apagada["deleted"], apagada["id"] == sub["id"])
    p["cancelar.obter"] = erro_de(lambda: asaas.obter_assinatura(sub["id"]))
    p["cancelar.de_novo"] = erro_de(lambda: asaas.cancelar_assinatura(sub["id"]))
    p["cancelar.cobrancas"] = erro_de(lambda: asaas.cobrancas_da_assinatura(sub["id"]))  # [a confirmar no sandbox: Q-S07, L-12]
    p["cancelar.lista"] = listar_assinaturas(asaas, externalReference=ref)["totalCount"]  # [a confirmar no sandbox: Q-S08]
    return p


@pytest.mark.parametrize("forma", ["PIX", "BOLETO", "CREDIT_CARD"])
def test_a3_1_a_mesma_sequencia_da_o_mesmo_resultado_na_simulacao_e_no_duplo(forma, tmp_path):
    sim = rodar_sequencia(lado_simulacao(tmp_path), forma)
    duplo = rodar_sequencia(lado_duplo()[0], forma)
    divergencias = {k: {"simulacao": sim.get(k), "duplo": duplo.get(k)} for k in sorted(set(sim) | set(duplo)) if sim.get(k) != duplo.get(k)}
    assert not divergencias, json.dumps(divergencias, ensure_ascii=False, indent=2, default=str)
    # Não vazio: a igualdade acima só vale se os pontos têm o resultado que o contrato diz.
    assert sim["estorno.cobranca"][1] == "REFUNDED" and sim["estorno.item"][2] == 50.0
    assert sim["cliente.cpf"] == ("52998224725", "FISICA", False, "u-1") and sim["cliente.cpf_invalido"][:2] == (400, "invalid_cpfCnpj")
    assert sim["cobranca.valores"][0] == ("CONFIRMED" if forma == "CREDIT_CARD" else "PENDING")
    assert sim["cancelar.obter"] == (404, "not_found", False) and sim["lista.valores"] == ("list", 1, False, 1)
    assert len(sim) >= 35


def test_a3_1_estorno_parcial_e_completo_na_simulacao_e_no_duplo(tmp_path):
    def parcial(asaas):
        cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
        sub = asaas.criar_assinatura(**corpo_assinatura(cli["id"], "CREDIT_CARD"))
        [cob] = asaas.cobrancas_da_assinatura(sub["id"])
        p1 = asaas.estornar(cob["id"], valor=10.0)
        excedente = erro_de(lambda: asaas.estornar(cob["id"], valor=100.0))
        zero = erro_de(lambda: asaas.estornar(cob["id"], valor=-1.0))
        resto = asaas.estornar(cob["id"])
        return (p1["status"], [r["value"] for r in p1["refunds"]], excedente, zero, resto["status"], [r["value"] for r in resto["refunds"]])

    sim, duplo = parcial(lado_simulacao(tmp_path)), parcial(lado_duplo()[0])
    assert sim == duplo
    assert duplo == ("CONFIRMED", [10.0], (400, "invalid_value", False), (400, "invalid_value", False), "REFUNDED", [10.0, 40.0])


def test_a3_1_divergencia_conhecida_estorno_com_valor_zero(tmp_path):
    """DIVERGÊNCIA achada pelo contrato: `value: 0` num estorno. O duplo (formato documentado: valor > 0) recusa com 400
    `invalid_value`; a simulação (`store.py:327`, `float(corpo.get("value") or resta)`) trata 0 como "sem valor" e estorna TUDO.
    O código de produção nunca manda `value` (`assinaturas.py:649`), então não há efeito hoje; o que o Asaas real faz: PLAN-016."""
    def estornar_com_zero(asaas):
        cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
        sub = asaas.criar_assinatura(**corpo_assinatura(cli["id"], "CREDIT_CARD"))
        [cob] = asaas.cobrancas_da_assinatura(sub["id"])
        try:
            return ("aceitou", asaas.estornar(cob["id"], valor=0.0)["status"])
        except AsaasError as e:
            return ("recusou", e.status, e.codigo)

    assert estornar_com_zero(lado_duplo()[0]) == ("recusou", 400, "invalid_value")
    assert estornar_com_zero(lado_simulacao(tmp_path)) == ("aceitou", "REFUNDED")  # fixa a divergência até alguém decidir qual lado segue


def test_a3_1_autenticacao_igual_nos_dois_lados(tmp_path):
    def pontos(asaas, chave):
        url = f"{asaas.base_url}/customers/cus_1"
        r = {}
        for nome, cab in {"sem": {}, "formato": {"access_token": "abc"}, "errada": {"access_token": "$aact_hmlg_outra"}}.items():
            resp = asaas.http.get(url, headers=cab)
            r[nome] = (resp.status_code, sorted(resp.json()), resp.json()["errors"][0]["code"])
        ok = asaas.http.get(url, headers={"access_token": chave})
        r["certa"] = (ok.status_code, ok.json()["errors"][0]["code"])  # chave certa, cliente que não existe
        return r

    sim, duplo = pontos(lado_simulacao(tmp_path), CHAVE_SIM), pontos(lado_duplo()[0], CHAVE_DUPLO)
    assert sim == duplo
    assert duplo["sem"] == (401, ["errors"], "access_token_not_found") and duplo["formato"][2] == "invalid_access_token_format"
    assert duplo["errada"][2] == "invalid_access_token" and duplo["certa"] == (400, "invalid_customer")


# ----------------------------------------------- listagem de assinaturas (C3 só a listagem; o cliente real a usa no C5)
def test_listagem_de_assinaturas_por_external_reference_customer_e_status(lado):
    asaas = lado
    c1 = asaas.criar_cliente(name="Um", cpfCnpj="52998224725")
    c2 = asaas.criar_cliente(name="Dois", cpfCnpj="11222333000181")
    a = asaas.criar_assinatura(**corpo_assinatura(c1["id"], "PIX", externalReference="orbita:v1:u1:a"))
    b = asaas.criar_assinatura(**corpo_assinatura(c2["id"], "PIX", externalReference="orbita:v1:u2:b"))
    assert listar_assinaturas(asaas)["totalCount"] == 2
    assert [s["id"] for s in listar_assinaturas(asaas, externalReference="orbita:v1:u1:a")["data"]] == [a["id"]]
    assert [s["id"] for s in listar_assinaturas(asaas, customer=c2["id"])["data"]] == [b["id"]]
    assert listar_assinaturas(asaas, status="ACTIVE")["totalCount"] == 2
    assert listar_assinaturas(asaas, status="INACTIVE")["totalCount"] == 0
    assert listar_assinaturas(asaas, customer=c1["id"], externalReference="orbita:v1:u2:b")["totalCount"] == 0  # filtros se combinam (E)
    asaas.atualizar_assinatura(a["id"], status="INACTIVE")
    assert [s["id"] for s in listar_assinaturas(asaas, status="INACTIVE")["data"]] == [a["id"]]
    asaas.cancelar_assinatura(b["id"])  # apagada não aparece na listagem
    assert [s["id"] for s in listar_assinaturas(asaas)["data"]] == [a["id"]]


def test_listagem_de_assinaturas_pagina(lado):
    asaas = lado
    cli = asaas.criar_cliente(name="Um", cpfCnpj="52998224725")
    for i in range(3):
        asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX", externalReference=f"orbita:v1:u1:{i}"))
    p1 = listar_assinaturas(asaas, limit=2, offset=0)
    p2 = listar_assinaturas(asaas, limit=2, offset=2)
    assert (p1["totalCount"], p1["hasMore"], len(p1["data"]), p1["limit"], p1["offset"]) == (3, True, 2, 2, 0)
    assert (p2["hasMore"], len(p2["data"]), p2["offset"]) == (False, 1, 2)
    assert {s["id"] for s in p1["data"]}.isdisjoint(s["id"] for s in p2["data"])


# ------------------------------------------------------------------------------------ fixtures do contrato e do duplo
ARQUIVOS = ["customers", "subscriptions", "payments", "pixQrCode", "identificationField", "refund", "lista", "erros"]


@pytest.mark.parametrize("nome", ARQUIVOS)
def test_fixture_do_contrato_diz_que_e_formato_documentado_e_nao_gravado(nome):
    dados = json.loads((PASTA / f"{nome}.json").read_text(encoding="utf-8"))
    nota = dados["_nota"].lower()
    assert "formato documentado" in nota and "não gravado do asaas real" in nota and "plan-016" in nota and "fictícios" in nota


def test_fixtures_trazem_as_chaves_que_o_codigo_de_producao_le():
    """Chaves lidas em `servicos/assinaturas.py` (`:131-148`, `:240-285`) e nas leituras da equipe: o duplo as devolve."""
    cobranca = json.loads((PASTA / "payments.json").read_text(encoding="utf-8"))["objeto"]
    assert {"id", "status", "value", "dueDate", "paymentDate", "billingType", "invoiceUrl", "bankSlipUrl", "subscription", "refunds"} <= set(cobranca)
    assert {"id", "cpfCnpj"} <= set(json.loads((PASTA / "customers.json").read_text(encoding="utf-8"))["objeto"])
    assert {"id", "status", "externalReference", "customer"} <= set(json.loads((PASTA / "subscriptions.json").read_text(encoding="utf-8"))["objeto"])
    assert {"payload", "encodedImage", "expirationDate"} == set(json.loads((PASTA / "pixQrCode.json").read_text(encoding="utf-8"))["objeto"])
    assert {"identificationField", "barCode", "nossoNumero"} == set(json.loads((PASTA / "identificationField.json").read_text(encoding="utf-8"))["objeto"])
    lista = json.loads((PASTA / "lista.json").read_text(encoding="utf-8"))["objeto"]
    assert {"object", "hasMore", "totalCount", "limit", "offset", "data"} == set(lista)
    erros = json.loads((PASTA / "erros.json").read_text(encoding="utf-8"))
    assert all(list(v) == ["errors"] and {"code", "description"} <= set(v["errors"][0]) for k, v in erros.items() if k != "_nota")


# ---------------------------------------------------------------------------------- A3-2: falhas programadas no duplo
def assinar_pelo_duplo(d: DuploAsaas, asaas: AsaasClient, ref: str = "orbita:v1:u-1:a") -> dict:
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    return asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX", externalReference=ref))


def test_a3_2_timeout_antes_de_enviar_e_falha_certa_e_nada_foi_criado():
    asaas, d = lado_duplo()
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    d.programar("POST", "/subscriptions", "timeout_antes")
    status, codigo, ambiguo = erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX")))
    assert (status, codigo, ambiguo) == (503, "asaas_indisponivel", False)
    assert d.assinaturas == {}


def test_a3_2_timeout_depois_de_enviar_e_ambiguo_e_a_assinatura_existe():
    asaas, d = lado_duplo()
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    d.programar("POST", "/subscriptions", "timeout_depois")
    assert erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX", externalReference="orbita:v1:u-1:a"))) == (504, "asaas_sem_resposta", True)
    assert [s["externalReference"] for s in listar_assinaturas(asaas, externalReference="orbita:v1:u-1:a")["data"]] == ["orbita:v1:u-1:a"]
    # a falha foi de uma vez só: a repetição passa (e criaria a segunda; por isso a escrita ambígua nunca é repetida às cegas)
    asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX", externalReference="orbita:v1:u-1:b"))
    assert len(d.assinaturas) == 2


def test_a3_2_timeout_depois_numa_leitura_e_falha_certa():
    asaas, d = lado_duplo()
    sub = assinar_pelo_duplo(d, asaas)
    d.programar("GET", rf"/subscriptions/{sub['id']}/payments", "timeout_depois")
    assert erro_de(lambda: asaas.cobrancas_da_assinatura(sub["id"])) == (504, "asaas_sem_resposta", False)


@pytest.mark.parametrize("status", [500, 502, 503])
def test_a3_2_5xx_escrita_ambigua_leitura_certa(status):
    asaas, d = lado_duplo()
    sub = assinar_pelo_duplo(d, asaas)
    [cob] = asaas.cobrancas_da_assinatura(sub["id"])
    d.programar("POST", r"/payments/[^/]+/refund", "http", status=status)
    d.programar("GET", r"/payments/[^/]+", "http", status=status)
    assert erro_de(lambda: asaas.estornar(cob["id"])) == (status, "internal_error", True)
    assert erro_de(lambda: asaas.obter_cobranca(cob["id"])) == (status, "internal_error", False)


def test_a3_2_5xx_efetivado_o_asaas_executou_e_respondeu_erro():
    asaas, d = lado_duplo()
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    d.programar("POST", "/subscriptions", "http", status=500, efetivar=True)
    assert erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX")))[2] is True
    assert len(d.assinaturas) == 1  # o motivo de nunca repetir escrita sem conferir


def test_a3_2_429_com_retry_after_escrita_ambigua_leitura_certa():
    asaas, d = lado_duplo()
    sub = assinar_pelo_duplo(d, asaas)
    d.programar("PUT", r"/subscriptions/[^/]+", "http", status=429, headers={"Retry-After": "7"})
    d.programar("GET", r"/subscriptions/[^/]+", "http", status=429, headers={"Retry-After": "7"})
    assert erro_de(lambda: asaas.atualizar_assinatura(sub["id"], value=60.0))[0::2] == (429, True)
    assert erro_de(lambda: asaas.obter_assinatura(sub["id"]))[0::2] == (429, False)
    assert d.assinaturas[sub["id"]]["value"] == 50.0
    d.programar("GET", r"/payments/[^/]+", "http", status=429, headers={"Retry-After": "7"})
    resposta = asaas.http.get(f"{asaas.base_url}/payments/pay_1", headers=asaas.headers)
    assert resposta.status_code == 429 and resposta.headers["Retry-After"] == "7"  # o C4 (D-C) lê este cabeçalho


def test_a3_2_4xx_e_falha_certa_mesmo_na_escrita():
    asaas, d = lado_duplo()
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    d.programar("POST", "/subscriptions", "http", status=400, erro="cpf_invalido")
    assert erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX"))) == (400, "invalid_cpfCnpj", False)


def test_a3_2_corpo_nao_json_numa_escrita_e_ambiguo_e_o_efeito_aconteceu():
    asaas, d = lado_duplo()
    cli = asaas.criar_cliente(name="Teste Silva", cpfCnpj="52998224725")
    d.programar("POST", "/subscriptions", "nao_json")
    assert erro_de(lambda: asaas.criar_assinatura(**corpo_assinatura(cli["id"], "PIX"))) == (502, "asaas_resposta_invalida", True)
    assert len(d.assinaturas) == 1
    d.programar("GET", "/subscriptions", "nao_json")
    assert erro_de(lambda: listar_assinaturas(asaas)) == (502, "asaas_resposta_invalida", False)


def test_a3_2_erro_nao_json_com_texto_marcado_o_duplo_devolve_o_texto_cru():
    """Entrada do A4-5: o duplo entrega um 4xx/5xx HTML com texto marcado; hoje o cliente copia até 200 caracteres para `descricao`."""
    asaas, d = lado_duplo()
    d.programar("GET", r"/payments/[^/]+", "http", status=502, corpo=b"<html>MARCA-DE-TESTE-123</html>")
    status, codigo, ambiguo = erro_de(lambda: asaas.obter_cobranca("pay_1"))
    assert (status, codigo, ambiguo) == (502, "http_502", False)


def test_a3_2_campo_faltando_e_tipo_errado_chegam_ao_cliente_como_o_duplo_programou():
    asaas, d = lado_duplo()
    d.programar("POST", "/customers", "campo_faltando", campo="id")
    d.programar("POST", "/customers", "tipo_errado", campo="id", valor=12345)
    sem_id = asaas.criar_cliente(name="Um", cpfCnpj="52998224725")
    id_numero = asaas.criar_cliente(name="Dois", cpfCnpj="11222333000181")
    assert "id" not in sem_id and id_numero["id"] == 12345 and len(d.clientes) == 2  # efeito feito, resposta adulterada
    d.programar("GET", r"/subscriptions/[^/]+/payments", "campo_faltando", campo="data")
    d.programar("GET", r"/subscriptions/[^/]+/payments", "tipo_errado", campo="data", valor="nao-e-lista")
    sub = assinar_pelo_duplo(d, asaas)
    bruto = asaas.http.get(f"{asaas.base_url}/subscriptions/{sub['id']}/payments", headers=asaas.headers).json()
    assert "data" not in bruto and sorted(bruto) == ["hasMore", "limit", "object", "offset", "totalCount"]
    assert asaas.http.get(f"{asaas.base_url}/subscriptions/{sub['id']}/payments", headers=asaas.headers).json()["data"] == "nao-e-lista"


@pytest.mark.xfail(strict=False, reason="C4 (A4-4): o cliente de hoje devolve a lista sem `data` como KeyError e o id numérico como se fosse texto; "
                                         "o C4 valida tipos e levanta AsaasError (leitura = certa, escrita = ambígua)")
def test_a3_2_cliente_classifica_resposta_fora_do_formato_como_asaas_error():
    asaas, d = lado_duplo()
    sub = assinar_pelo_duplo(d, asaas)
    d.programar("GET", r"/subscriptions/[^/]+/payments", "campo_faltando", campo="data")
    assert erro_de(lambda: asaas.cobrancas_da_assinatura(sub["id"])) == (502, "asaas_resposta_invalida", False)
    d.programar("POST", "/customers", "tipo_errado", campo="id", valor=12345)
    assert erro_de(lambda: asaas.criar_cliente(name="Dois", cpfCnpj="11222333000181"))[2] is True


def test_a3_2_o_duplo_conta_as_requisicoes_e_nao_toca_na_rede(guarda_de_rede):
    asaas, d = lado_duplo()
    sub = assinar_pelo_duplo(d, asaas)
    asaas.obter_assinatura(sub["id"])
    assert [(r.metodo, r.caminho) for r in d.requisicoes] == [("POST", "/customers"), ("POST", "/subscriptions"), ("GET", f"/subscriptions/{sub['id']}")]
    assert all(r.cabecalhos["access_token"] == CHAVE_DUPLO for r in d.requisicoes)
    assert guarda_de_rede.tentativas == []


@pytest.mark.sandbox
@pytest.mark.skip(reason="Reservado ao PLAN-016: a mesma sequência contra o sandbox do Asaas exige a chave do dono; aqui não há chave nem rede.")
def test_sandbox_a_mesma_sequencia_contra_o_asaas_real():
    raise AssertionError("não roda no PLAN-015")
