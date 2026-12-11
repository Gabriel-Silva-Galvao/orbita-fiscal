"""Cliente do Asaas (API v3).

Fala do mesmo jeito com a simulação local, com o sandbox e com a produção do Asaas:
só mudam ASAAS_BASE_URL e ASAAS_API_KEY. Erros do Asaas viram AsaasError com os códigos originais.
"""
from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING, Any, Callable

import httpx

from app.asaas.erros import FRASE_GENERICA, codigo_valido, frase_do_codigo

if TYPE_CHECKING:
    from app.config import Settings

USER_AGENT = "Orbita/0.1"
log = logging.getLogger("app.asaas")

# PLAN-015 C4: tempos curtos, TLS conferido, sem redirecionamento e sem proxy do ambiente (L-10).
TEMPOS = httpx.Timeout(connect=5, read=15, write=10, pool=5)
# Novas tentativas (D-C): só GET, até 2, com estas esperas (s); o Retry-After do 429 vale até o teto.
ESPERAS = (0.5, 1.5)
TETO_RETRY_AFTER = 5.0


def _dormir(segundos: float) -> None:
    time.sleep(segundos)  # o conftest troca esta função: nenhum teste espera de verdade


class ConfiguracaoAsaasInvalida(RuntimeError):
    """A configuração do Asaas está fora da lista (falha fechada, L-01): nenhum cliente é criado."""


def _http_seguro(transporte: httpx.BaseTransport | None = None) -> httpx.Client:
    extra: dict[str, Any] = {"transport": transporte} if transporte is not None else {}
    return httpx.Client(timeout=TEMPOS, verify=True, follow_redirects=False, trust_env=False, **extra)


STATUS_ASSINATURA = frozenset({"ACTIVE", "INACTIVE", "EXPIRED"})
STATUS_COBRANCA = frozenset({
    "PENDING", "RECEIVED", "CONFIRMED", "OVERDUE", "REFUNDED", "RECEIVED_IN_CASH", "REFUND_REQUESTED", "REFUND_IN_PROGRESS",
    "CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE", "AWAITING_CHARGEBACK_REVERSAL", "DUNNING_REQUESTED", "DUNNING_RECEIVED",
    "AWAITING_RISK_ANALYSIS",
})
_P_ASS = re.compile(r"/subscriptions/[^/]+")
_P_COB = re.compile(r"/payments/[^/]+(/refund)?|/sandbox/payment/[^/]+/confirm")


def _objeto_bom(o: Any, exige_id: bool, status: frozenset[str] | None) -> bool:
    """`id` texto não vazio, `status` da lista conhecida (texto) e `value` número (nunca bool), só quando presentes (o `id` quando exigido)."""
    if not isinstance(o, dict):
        return False
    if exige_id or "id" in o:
        if not isinstance(o.get("id"), str) or not o["id"]:
            return False
    if status is not None and "status" in o and not (isinstance(o["status"], str) and o["status"] in status):
        return False
    if "value" in o and (isinstance(o["value"], bool) or not isinstance(o["value"], (int, float))):
        return False
    return True


def _resposta_bem_formada(metodo: str, caminho: str, dados: Any) -> bool:
    """A resposta do Asaas é não confiável: confere o formato antes de qualquer uso (PLAN-015 C4, A4-4)."""
    if not isinstance(dados, dict):
        return False
    if caminho == "/subscriptions" and metodo == "GET":
        status, lista = STATUS_ASSINATURA, True
    elif caminho.endswith("/payments") and caminho.startswith("/subscriptions/"):
        status, lista = STATUS_COBRANCA, True
    else:
        lista = False
    if lista:
        itens = dados.get("data")
        return isinstance(itens, list) and all(_objeto_bom(i, True, status) for i in itens)
    if caminho == "/customers" or caminho.startswith("/customers/"):
        return _objeto_bom(dados, True, None)
    if caminho == "/subscriptions":
        return _objeto_bom(dados, True, STATUS_ASSINATURA)
    if _P_ASS.fullmatch(caminho):
        return _objeto_bom(dados, metodo != "DELETE", STATUS_ASSINATURA)
    if _P_COB.fullmatch(caminho):
        return _objeto_bom(dados, True, STATUS_COBRANCA)
    return _objeto_bom(dados, False, None)


# PLAN-012 (QA-095): falha CERTA = o pedido não chegou ao Asaas (não conectou); nada foi executado.
_NAO_CHEGOU = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)


# 4xx que, numa escrita, não provam que nada foi feito (decisão do dono, 06/12/2026): tempo, conflito, trava, cedo demais, limite.
_AMBIGUOS_4XX = frozenset({408, 409, 423, 425, 429})


def _erros_do_corpo(r: httpx.Response) -> list[dict[str, str]]:
    """Lista de erros de uma resposta >= 400, sempre bem formada. Qualquer forma estranha (não JSON, lista, escalar, item sem
    `code`) cai no erro genérico `http_<status>`."""
    try:
        corpo = r.json()
    except ValueError:
        corpo = None
    itens = corpo.get("errors") if isinstance(corpo, dict) else None
    if isinstance(itens, list):
        # D-F: o texto do Asaas nunca passa; só o código (com cara de código) e a frase fixa dele.
        bons = [{"code": i["code"], "description": frase_do_codigo(i["code"])} for i in itens if isinstance(i, dict) and codigo_valido(i.get("code"))]
        if bons:
            return bons
    return [{"code": f"http_{r.status_code}", "description": FRASE_GENERICA}]


class AsaasError(Exception):
    """`ambiguo=True` (padrão, falha segura): o Asaas pode ter executado o pedido (tempo esgotado depois de enviar, conexão caída,
    5xx e 408/409/423/425/429 numa escrita, resposta ilegível). Para um estorno, quem chama NÃO trata como "não aconteceu" nem
    repete sozinho: confere o estado antes (reconciliação).
    `ambiguo=False`: certo de que não houve efeito (não conectou, outro 4xx, qualquer erro de leitura)."""

    def __init__(self, status: int, erros: list[dict[str, str]], ambiguo: bool = True):
        self.status = status
        self.ambiguo = ambiguo
        self.erros = erros
        self.codigo = erros[0]["code"] if erros else "unknown"
        self.descricao = erros[0]["description"] if erros else "Erro desconhecido no Asaas."
        super().__init__(f"{status} {self.codigo}: {self.descricao}")


class AsaasClient:
    def __init__(self, base_url: str, api_key: str, http: httpx.Client | None = None, dormir: Callable[[float], None] | None = None):
        self.base_url = base_url.rstrip("/")
        self.headers = {"access_token": api_key, "User-Agent": USER_AGENT, "Content-Type": "application/json"}
        self.http = http or _http_seguro()
        self._dormir = dormir

    def _esperar(self, tentativa: int, r: httpx.Response | None) -> None:
        """Espera antes da nova tentativa de um GET: 0,5 s e 1,5 s; num 429 com `Retry-After` numérico, ele (no máximo 5 s)."""
        espera = ESPERAS[tentativa]
        if r is not None and r.status_code == 429:
            try:
                pedido = float(r.headers.get("Retry-After", ""))
                if pedido >= 0:
                    espera = min(pedido, TETO_RETRY_AFTER)
            except ValueError:
                pass
        (self._dormir or _dormir)(espera)

    def _req(self, metodo: str, caminho: str, json: dict | None = None, params: dict | None = None) -> Any:
        metodo = metodo.upper()
        escrita = metodo != "GET"  # leitura nunca tem efeito: falha de GET é sempre certa (ambiguo=False)
        repeticoes = 0 if escrita else len(ESPERAS)  # D-C: só GET repete (até 2 vezes); escrita nunca
        n = 0
        while True:
            try:
                r = self.http.request(metodo, f"{self.base_url}{caminho}", json=json, params=params, headers=self.headers)
            except _NAO_CHEGOU as e:
                if n < repeticoes:
                    self._esperar(n, None)
                    n += 1
                    continue
                # Asaas fora do ar ou endereço errado, antes de enviar: certo que nada foi feito.
                log.warning("asaas: não conectou (%s)", type(e).__name__)
                raise AsaasError(503, [{"code": "asaas_indisponivel", "description": f"Não foi possível falar com o Asaas agora ({type(e).__name__}). Tente de novo em instantes."}], ambiguo=False)
            except httpx.HTTPError as e:
                if n < repeticoes:
                    self._esperar(n, None)
                    n += 1
                    continue
                # Pode ter chegado (tempo esgotado depois de enviar, conexão caída): ambíguo. Só o TIPO do erro vai na mensagem.
                log.warning("asaas: sem resposta (%s)", type(e).__name__)
                raise AsaasError(504, [{"code": "asaas_sem_resposta", "description": f"O Asaas não respondeu a tempo ({type(e).__name__}). O pedido pode ter sido feito."}], ambiguo=escrita)
            if n < repeticoes and (r.status_code >= 500 or r.status_code == 429):
                self._esperar(n, r)
                n += 1
                continue
            break
        if 300 <= r.status_code < 400:
            # Nunca segue redirecionamento (a chave iria para outro lugar): erro, numa escrita ambíguo (não se sabe se executou).
            log.warning("asaas: redirecionamento recusado (status %s)", r.status_code)
            raise AsaasError(502, [{"code": "asaas_redirecionamento", "description": FRASE_GENERICA}], ambiguo=escrita)
        if r.status_code >= 400:
            # 4xx comum: o Asaas recusou, sem efeito. 5xx e 408/409/423/425/429 numa escrita: pode ter executado (ambíguo).
            erros = _erros_do_corpo(r)
            log.warning("asaas: erro %s código %s", r.status_code, erros[0]["code"])  # só tipo e código, nunca o corpo
            raise AsaasError(r.status_code, erros, ambiguo=escrita and (r.status_code >= 500 or r.status_code in _AMBIGUOS_4XX))
        try:
            dados = r.json()
        except ValueError:
            dados = None
        if dados is None or not _resposta_bem_formada(metodo, caminho, dados):
            # A resposta chegou mas não é JSON (ou está fora do formato): numa escrita não dá para saber o que o Asaas fez.
            log.warning("asaas: resposta fora do formato (status %s)", r.status_code)
            raise AsaasError(502, [{"code": "asaas_resposta_invalida", "description": "O Asaas respondeu de um jeito inesperado."}], ambiguo=escrita)
        return dados

    # Clientes
    def criar_cliente(self, **dados: Any) -> dict:
        return self._req("POST", "/customers", dados)

    def atualizar_cliente(self, cid: str, **dados: Any) -> dict:
        return self._req("PUT", f"/customers/{cid}", dados)

    # Assinaturas
    def criar_assinatura(self, **dados: Any) -> dict:
        return self._req("POST", "/subscriptions", dados)

    def listar_assinaturas(self, external_reference: str | None = None, customer: str | None = None, status: str | None = None,
                           offset: int = 0, limit: int = 100) -> list[dict]:
        """PLAN-015 C5: lista com os filtros `externalReference`, `customer` e `status` (formato documentado; conferir no sandbox, PLAN-016)."""
        filtros = {"externalReference": external_reference, "customer": customer, "status": status}
        params = {k: v for k, v in filtros.items() if v is not None}
        return self._req("GET", "/subscriptions", params={**params, "offset": offset, "limit": limit})["data"]

    def obter_assinatura(self, sid: str) -> dict:
        return self._req("GET", f"/subscriptions/{sid}")

    def atualizar_assinatura(self, sid: str, **dados: Any) -> dict:
        return self._req("PUT", f"/subscriptions/{sid}", dados)

    def cancelar_assinatura(self, sid: str) -> dict:
        return self._req("DELETE", f"/subscriptions/{sid}")

    def cobrancas_da_assinatura(self, sid: str, offset: int = 0, limit: int = 100) -> list[dict]:
        return self._req("GET", f"/subscriptions/{sid}/payments", params={"offset": offset, "limit": limit})["data"]

    # Cobranças
    def obter_cobranca(self, pid: str) -> dict:
        return self._req("GET", f"/payments/{pid}")

    def pix_qrcode(self, pid: str) -> dict:
        return self._req("GET", f"/payments/{pid}/pixQrCode")

    def linha_digitavel(self, pid: str) -> dict:
        return self._req("GET", f"/payments/{pid}/identificationField")

    def estornar(self, pid: str, valor: float | None = None, descricao: str | None = None) -> dict:
        corpo = {k: v for k, v in {"value": valor, "description": descricao}.items() if v is not None}
        return self._req("POST", f"/payments/{pid}/refund", corpo)

    def confirmar_no_sandbox(self, pid: str) -> dict:
        """Só existe no sandbox (e na simulação): dá um Pix ou boleto como pago."""
        return self._req("POST", f"/sandbox/payment/{pid}/confirm")

    # Webhooks
    def cadastrar_webhook(self, **dados: Any) -> dict:
        return self._req("POST", "/webhooks", dados)


def criar_cliente_asaas(settings: "Settings", *, transporte: httpx.BaseTransport | None = None, dormir: Callable[[float], None] | None = None) -> AsaasClient:
    """A ÚNICA porta de criação do cliente do Asaas nos três processos (API do cliente, API da equipe e rotinas). Falha fechada (L-01):
    configuração fora da lista => `ConfiguracaoAsaasInvalida`, nenhum cliente. Tempos curtos, TLS conferido, sem redirecionamento
    e sem proxy do ambiente (L-10). `transporte` e `dormir` existem para os testes."""
    from app.config import avisos_do_asaas, problemas_do_asaas

    problemas = problemas_do_asaas(settings)
    if problemas:
        raise ConfiguracaoAsaasInvalida("Configuração do Asaas recusada:\n- " + "\n- ".join(problemas))
    for aviso in avisos_do_asaas(settings):
        log.warning(aviso)
    return AsaasClient(settings.asaas_base_url, settings.asaas_api_key, http=_http_seguro(transporte), dormir=dormir)
