"""Duplo do Asaas para testes (PLAN-015 C3): um servidor falso em memória atrás de `httpx.MockTransport`. Nunca abre socket.

Implementado de forma INDEPENDENTE da simulação (`app/asaas_sim`): o formato das respostas vem de `asaas_contrato/*.json`
(formato documentado da API v3, NÃO gravado do Asaas real; conferir no sandbox, PLAN-016) e as regras são as documentadas.
`test_asaas_contrato.py` roda a mesma sequência nos dois e compara o que o contrato fixa.

Uso:
    d = DuploAsaas()
    asaas = d.cliente()                      # AsaasClient de produção falando com o duplo
    d.programar("POST", "/subscriptions", "timeout_depois")

Falhas programáveis (`programar(metodo, regex_do_caminho, tipo, vezes=1, **opcoes)`), na ordem em que foram programadas,
consumidas uma por requisição que casa (método + `re.fullmatch` no caminho sem o `/v3`):
- `timeout_antes`: `httpx.ConnectTimeout` ANTES de processar (o pedido não chegou; nada muda).
- `timeout_depois`: processa (o efeito acontece) e levanta `httpx.ReadTimeout` (o cliente não vê a resposta).
- `http` (`status=500`, `headers={}`, `erro="erro_interno"`, `corpo=bytes`, `efetivar=False`): responde erro HTTP; só processa
  antes se `efetivar=True`. `status=429` usa `limite_429`, 4xx/5xx comum `erro_interno`, salvo `erro=` (nome em `erros.json`).
- `nao_json`: processa e devolve 200 com corpo HTML.
- `campo_faltando` (`campo="id"` ou `"data.0.id"`): processa e remove o campo da resposta.
- `tipo_errado` (`campo=`, `valor=`): processa e troca o valor do campo na resposta.
"""
from __future__ import annotations

import copy
import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

import httpx

from app.asaas.client import AsaasClient

PASTA = Path(__file__).parent / "asaas_contrato"
CHAVE_DUPLO = "$aact_hmlg_duplo_de_teste_000000"
BASE_URL_DUPLO = "http://asaas.invalido/v3"
PREFIXO = "/v3"

FORMAS = {"CREDIT_CARD", "PIX", "BOLETO", "UNDEFINED"}
CICLOS = {"WEEKLY", "BIWEEKLY", "MONTHLY", "BIMONTHLY", "QUARTERLY", "SEMIANNUALLY", "YEARLY"}
CARTOES_RECUSADOS = {"5184019740373151", "4916561358240741"}  # cartões de teste recusados no sandbox do Asaas


def carregar(nome: str, chave: str = "objeto") -> Any:
    """Modelo do formato documentado (cópia nova a cada chamada; sem a `_nota`)."""
    return copy.deepcopy(json.loads((PASTA / f"{nome}.json").read_text(encoding="utf-8"))[chave])


def _erro_modelo(nome: str) -> dict:
    return copy.deepcopy(json.loads((PASTA / "erros.json").read_text(encoding="utf-8"))[nome])


class ErroDuplo(Exception):
    def __init__(self, status: int, modelo: str, code: str | None = None):
        self.status, self.corpo = status, _erro_modelo(modelo)
        if code:
            self.corpo["errors"][0]["code"] = code
        super().__init__(f"{status} {self.corpo['errors'][0]['code']}")


@dataclass
class Requisicao:
    metodo: str
    caminho: str
    parametros: dict
    corpo: dict
    cabecalhos: dict


@dataclass
class Falha:
    metodo: str
    padrao: re.Pattern
    tipo: str
    restantes: int
    opcoes: dict[str, Any]


REMOVER = object()


def _mutar(corpo: Any, caminho: str, valor: Any) -> Any:
    """Troca (ou remove, com `REMOVER`) o campo `a.b.0.c` dentro de um JSON já montado."""
    partes = caminho.split(".")
    alvo = corpo
    for p in partes[:-1]:
        alvo = alvo[int(p)] if isinstance(alvo, list) else alvo[p]
    ultimo = partes[-1]
    chave = int(ultimo) if isinstance(alvo, list) else ultimo
    if valor is REMOVER:
        del alvo[chave]
    else:
        alvo[chave] = valor
    return corpo


def _digitos(texto: Any) -> str:
    return "".join(c for c in str(texto) if c.isdigit())


class DuploAsaas:
    def __init__(self, chave: str = CHAVE_DUPLO):
        self.chave = chave
        self.clientes: dict[str, dict] = {}
        self.assinaturas: dict[str, dict] = {}
        self.cobrancas: dict[str, dict] = {}
        self.requisicoes: list[Requisicao] = []
        self._falhas: list[Falha] = []
        self._rotas: list[tuple[str, re.Pattern, Callable[..., tuple[int, Any]]]] = []
        for metodo, padrao, fn in [
            ("POST", r"/customers", self._criar_cliente),
            ("GET", r"/customers/(?P<id>[^/]+)", self._obter_cliente),
            ("PUT", r"/customers/(?P<id>[^/]+)", self._atualizar_cliente),
            ("POST", r"/subscriptions", self._criar_assinatura),
            ("GET", r"/subscriptions", self._listar_assinaturas),
            ("GET", r"/subscriptions/(?P<id>[^/]+)", self._obter_assinatura),
            ("PUT", r"/subscriptions/(?P<id>[^/]+)", self._atualizar_assinatura),
            ("DELETE", r"/subscriptions/(?P<id>[^/]+)", self._cancelar_assinatura),
            ("GET", r"/subscriptions/(?P<id>[^/]+)/payments", self._cobrancas_da_assinatura),
            ("GET", r"/payments/(?P<id>[^/]+)", self._obter_cobranca),
            ("GET", r"/payments/(?P<id>[^/]+)/pixQrCode", self._pix),
            ("GET", r"/payments/(?P<id>[^/]+)/identificationField", self._linha),
            ("POST", r"/payments/(?P<id>[^/]+)/refund", self._estornar),
            ("POST", r"/sandbox/payment/(?P<id>[^/]+)/confirm", self._confirmar),
        ]:
            self._rotas.append((metodo, re.compile(padrao), fn))
        self.transporte = httpx.MockTransport(self._atender)

    # ------------------------------------------------------------------------------------------------ uso nos testes
    def cliente(self, base_url: str = BASE_URL_DUPLO) -> AsaasClient:
        """O `AsaasClient` de produção, com a chave do duplo e o transporte falso."""
        return AsaasClient(base_url, self.chave, http=httpx.Client(transport=self.transporte))

    def programar(self, metodo: str, caminho: str, tipo: str, vezes: int = 1, **opcoes: Any) -> None:
        assert tipo in {"timeout_antes", "timeout_depois", "http", "nao_json", "campo_faltando", "tipo_errado"}, tipo
        self._falhas.append(Falha(metodo.upper(), re.compile(caminho), tipo, vezes, opcoes))

    # ----------------------------------------------------------------------------------------------------- transporte
    def _atender(self, request: httpx.Request) -> httpx.Response:
        caminho = request.url.path
        if not caminho.startswith(PREFIXO + "/"):
            return httpx.Response(404, json=_erro_modelo("nao_encontrado"))
        caminho = caminho[len(PREFIXO):]
        corpo = json.loads(request.content) if request.content else {}
        self.requisicoes.append(Requisicao(request.method, caminho, dict(request.url.params), corpo if isinstance(corpo, dict) else {}, dict(request.headers)))

        chave = request.headers.get("access_token")
        if not chave:
            return httpx.Response(401, json=_erro_modelo("sem_chave"))
        if not chave.startswith("$aact_"):
            return httpx.Response(401, json=_erro_modelo("chave_mal_formada"))
        if chave != self.chave:
            return httpx.Response(401, json=_erro_modelo("chave_errada"))

        falha = self._proxima_falha(request.method, caminho)
        if falha and falha.tipo == "timeout_antes":
            raise httpx.ConnectTimeout("duplo: o pedido nem chegou", request=request)
        if falha and falha.tipo == "http" and not falha.opcoes.get("efetivar"):
            return self._resposta_http(falha)

        status, saida = self._processar(request, caminho, corpo)
        if falha is None:
            return httpx.Response(status, json=saida)
        if falha.tipo == "timeout_depois":
            raise httpx.ReadTimeout("duplo: processou e não respondeu", request=request)
        if falha.tipo == "http":
            return self._resposta_http(falha)
        if falha.tipo == "nao_json":
            return httpx.Response(200, content=b"<html><body>Bad gateway (duplo)</body></html>", headers={"Content-Type": "text/html"})
        if falha.tipo == "campo_faltando":
            return httpx.Response(status, json=_mutar(saida, falha.opcoes["campo"], REMOVER))
        return httpx.Response(status, json=_mutar(saida, falha.opcoes["campo"], falha.opcoes["valor"]))  # tipo_errado

    def _proxima_falha(self, metodo: str, caminho: str) -> Falha | None:
        for f in self._falhas:
            if f.restantes > 0 and f.metodo == metodo and f.padrao.fullmatch(caminho):
                f.restantes -= 1
                return f
        return None

    @staticmethod
    def _resposta_http(falha: Falha) -> httpx.Response:
        status = falha.opcoes.get("status", 500)
        headers = falha.opcoes.get("headers", {})
        if "corpo" in falha.opcoes:
            return httpx.Response(status, content=falha.opcoes["corpo"], headers={"Content-Type": "text/html", **headers})
        modelo = falha.opcoes.get("erro") or ("limite_429" if status == 429 else "erro_interno")
        return httpx.Response(status, json=_erro_modelo(modelo), headers=headers)

    def _processar(self, request: httpx.Request, caminho: str, corpo: dict) -> tuple[int, Any]:
        for metodo, padrao, fn in self._rotas:
            achou = padrao.fullmatch(caminho)
            if metodo == request.method and achou:
                try:
                    return fn(corpo=corpo, params=dict(request.url.params), **achou.groupdict())
                except ErroDuplo as e:
                    return e.status, e.corpo
        return 404, _erro_modelo("nao_encontrado")

    # -------------------------------------------------------------------------------------------------------- recursos
    @staticmethod
    def _id(prefixo: str) -> str:
        return f"{prefixo}_{secrets.token_hex(6)}"

    @staticmethod
    def _lista(itens: list[dict], params: dict) -> dict:
        offset, limite = max(int(params.get("offset", 0)), 0), min(max(int(params.get("limit", 10)), 1), 100)
        saida = carregar("lista")
        saida.update(hasMore=offset + limite < len(itens), totalCount=len(itens), limit=limite, offset=offset, data=itens[offset:offset + limite])
        return saida

    def _criar_cliente(self, corpo, params):
        for campo in ("name", "cpfCnpj"):
            if corpo.get(campo) in (None, ""):
                raise ErroDuplo(400, "cpf_invalido", f"invalid_{campo}")
        doc = _digitos(corpo["cpfCnpj"])
        if len(doc) not in (11, 14):
            raise ErroDuplo(400, "cpf_invalido")
        c = carregar("customers")
        c.update(id=self._id("cus"), dateCreated=date.today().isoformat(), name=corpo["name"], email=corpo.get("email"), mobilePhone=corpo.get("mobilePhone"),
                 cpfCnpj=doc, personType="FISICA" if len(doc) == 11 else "JURIDICA", externalReference=corpo.get("externalReference"),
                 notificationDisabled=bool(corpo.get("notificationDisabled", False)))
        self.clientes[c["id"]] = c
        return 200, c

    def _cliente(self, cid: str) -> dict:
        if cid not in self.clientes:
            raise ErroDuplo(400, "cliente_invalido")
        return self.clientes[cid]

    def _obter_cliente(self, id, corpo, params):
        return 200, self._cliente(id)

    def _atualizar_cliente(self, id, corpo, params):
        c = self._cliente(id)
        if "cpfCnpj" in corpo:
            doc = _digitos(corpo["cpfCnpj"])
            if len(doc) not in (11, 14):
                raise ErroDuplo(400, "cpf_invalido")
            c.update(cpfCnpj=doc, personType="FISICA" if len(doc) == 11 else "JURIDICA")
        for campo in ("name", "email", "address", "addressNumber", "postalCode", "mobilePhone"):
            if campo in corpo:
                c[campo] = corpo[campo]
        return 200, c

    def _criar_assinatura(self, corpo, params):
        for campo in ("customer", "billingType", "value", "nextDueDate", "cycle"):
            if corpo.get(campo) in (None, ""):
                raise ErroDuplo(400, "acao_invalida", f"invalid_{campo}")
        self._cliente(corpo["customer"])
        if corpo["billingType"] not in FORMAS:
            raise ErroDuplo(400, "acao_invalida", "invalid_billingType")
        if corpo["cycle"] not in CICLOS:
            raise ErroDuplo(400, "acao_invalida", "invalid_cycle")
        valor = float(corpo["value"])
        if valor <= 0:
            raise ErroDuplo(400, "acao_invalida", "invalid_value")
        try:
            vencimento = date.fromisoformat(str(corpo["nextDueDate"])).isoformat()
        except ValueError:
            raise ErroDuplo(400, "acao_invalida", "invalid_nextDueDate")
        numero = self._validar_cartao(corpo) if corpo["billingType"] == "CREDIT_CARD" else ""

        s = carregar("subscriptions")
        s.update(id=self._id("sub"), dateCreated=date.today().isoformat(), customer=corpo["customer"], billingType=corpo["billingType"], cycle=corpo["cycle"],
                 value=round(valor, 2), nextDueDate=vencimento, endDate=corpo.get("endDate"), description=corpo.get("description"),
                 maxPayments=corpo.get("maxPayments"), externalReference=corpo.get("externalReference"))
        self.assinaturas[s["id"]] = s
        p = carregar("payments")
        p.update(id=self._id("pay"), dateCreated=date.today().isoformat(), customer=s["customer"], subscription=s["id"], value=s["value"], netValue=s["value"],
                 description=s["description"], billingType=s["billingType"], dueDate=vencimento, originalDueDate=vencimento,
                 invoiceNumber=str(len(self.cobrancas) + 1).zfill(8), externalReference=s["externalReference"])
        p["invoiceUrl"] = f"https://sandbox.asaas.invalid/i/{p['id']}"
        if s["billingType"] == "BOLETO":
            p.update(bankSlipUrl=f"https://sandbox.asaas.invalid/b/{p['id']}", nossoNumero=str(10_000_000 + len(self.cobrancas)))
        if s["billingType"] == "CREDIT_CARD":
            p["creditCard"] = {**carregar("payments", "cartao"), "creditCardNumber": numero[-4:] or "0000", "creditCardBrand": "MASTERCARD" if numero.startswith("5") else "VISA",
                               "creditCardToken": corpo.get("creditCardToken") or f"tok_{secrets.token_hex(8)}"}
            p.update(status="CONFIRMED", paymentDate=date.today().isoformat(), clientPaymentDate=date.today().isoformat())
        self.cobrancas[p["id"]] = p
        return 200, s

    @staticmethod
    def _validar_cartao(corpo: dict) -> str:
        cartao = corpo.get("creditCard") or {}
        numero = _digitos(cartao.get("number", ""))
        if not corpo.get("creditCardToken"):
            if not numero:
                raise ErroDuplo(400, "cartao_recusado", "invalid_creditCard")
            if not corpo.get("creditCardHolderInfo"):
                raise ErroDuplo(400, "cartao_recusado", "invalid_creditCardHolderInfo")
            if not corpo.get("remoteIp"):
                raise ErroDuplo(400, "cartao_recusado", "invalid_remoteIp")
        if numero in CARTOES_RECUSADOS:
            raise ErroDuplo(400, "cartao_recusado")
        return numero

    def _assinatura(self, sid: str) -> dict:
        s = self.assinaturas.get(sid)
        if not s or s["deleted"]:
            raise ErroDuplo(404, "nao_encontrado")
        return s

    def _obter_assinatura(self, id, corpo, params):
        return 200, self._assinatura(id)

    def _listar_assinaturas(self, corpo, params):
        itens = [s for s in self.assinaturas.values() if not s["deleted"]]
        for filtro in ("externalReference", "customer", "status"):
            if filtro in params:
                itens = [s for s in itens if s[filtro] == params[filtro]]
        return 200, self._lista(itens, params)

    def _atualizar_assinatura(self, id, corpo, params):
        s = self._assinatura(id)
        if "billingType" in corpo and corpo["billingType"] not in FORMAS:
            raise ErroDuplo(400, "acao_invalida", "invalid_billingType")
        if "status" in corpo and corpo["status"] not in ("ACTIVE", "INACTIVE"):
            raise ErroDuplo(400, "acao_invalida", "invalid_status")
        for campo in ("billingType", "value", "nextDueDate", "cycle", "description", "status", "endDate", "externalReference"):
            if campo in corpo:
                s[campo] = corpo[campo]
        if corpo.get("updatePendingPayments"):
            for p in self.cobrancas.values():
                if p["subscription"] == id and p["status"] == "PENDING" and not p["deleted"]:
                    p.update(billingType=s["billingType"], value=round(float(s["value"]), 2), netValue=round(float(s["value"]), 2))
        return 200, s

    def _cancelar_assinatura(self, id, corpo, params):
        s = self._assinatura(id)
        for p in self.cobrancas.values():
            if p["subscription"] == id and p["status"] in ("PENDING", "OVERDUE"):
                p["deleted"] = True
        s.update(deleted=True, status="INACTIVE")
        saida = carregar("subscriptions", "apagada")
        saida["id"] = id
        return 200, saida

    def _cobrancas_da_assinatura(self, id, corpo, params):
        self._assinatura(id)
        return 200, self._lista([p for p in self.cobrancas.values() if p["subscription"] == id and not p["deleted"]], params)

    def _cobranca(self, pid: str) -> dict:
        p = self.cobrancas.get(pid)
        if not p or p["deleted"]:
            raise ErroDuplo(404, "nao_encontrado")
        return p

    def _obter_cobranca(self, id, corpo, params):
        return 200, self._cobranca(id)

    def _pix(self, id, corpo, params):
        p = self._cobranca(id)
        if p["billingType"] not in ("PIX", "UNDEFINED"):
            raise ErroDuplo(400, "acao_invalida", "invalid_billingType")
        saida = carregar("pixQrCode")
        saida["expirationDate"] = f"{p['dueDate']} 23:59:59"
        return 200, saida

    def _linha(self, id, corpo, params):
        p = self._cobranca(id)
        if p["billingType"] != "BOLETO":
            raise ErroDuplo(400, "acao_invalida", "invalid_billingType")
        saida = carregar("identificationField")
        saida["nossoNumero"] = p["nossoNumero"]
        return 200, saida

    def _confirmar(self, id, corpo, params):
        p = self._cobranca(id)
        if p["billingType"] not in ("PIX", "BOLETO", "UNDEFINED") or p["status"] not in ("PENDING", "OVERDUE"):
            raise ErroDuplo(400, "acao_invalida")
        p.update(status="RECEIVED", paymentDate=date.today().isoformat(), clientPaymentDate=date.today().isoformat())
        return 200, p

    def _estornar(self, id, corpo, params):
        p = self._cobranca(id)
        if p["status"] not in ("CONFIRMED", "RECEIVED"):
            raise ErroDuplo(400, "acao_invalida")
        feitos = sum(r["value"] for r in p["refunds"] or [])
        resta = round(p["value"] - feitos, 2)
        valor = resta if corpo.get("value") is None else round(float(corpo["value"]), 2)
        if valor <= 0 or valor > resta:
            raise ErroDuplo(400, "acao_invalida", "invalid_value")
        item = carregar("refund", "estorno")
        item.update(dateCreated=date.today().isoformat() + " 10:00:00", value=valor, description=corpo.get("description"))
        p["refunds"] = (p["refunds"] or []) + [item]
        if round(feitos + valor, 2) >= p["value"]:
            p["status"] = "REFUNDED"
        return 200, p
