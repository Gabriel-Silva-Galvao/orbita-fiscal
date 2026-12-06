"""Cliente do Asaas (API v3).

Fala do mesmo jeito com a simulação local, com o sandbox e com a produção do Asaas:
só mudam ASAAS_BASE_URL e ASAAS_API_KEY. Erros do Asaas viram AsaasError com os códigos originais.
"""
from __future__ import annotations

from typing import Any

import httpx

USER_AGENT = "Orbita/0.1"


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
        bons = [
            {"code": i["code"], "description": i["description"] if isinstance(i.get("description"), str) else "Sem detalhes."}
            for i in itens if isinstance(i, dict) and isinstance(i.get("code"), str) and i["code"]
        ]
        if bons:
            return bons
    return [{"code": f"http_{r.status_code}", "description": r.text[:200] or "Sem detalhes."}]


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
    def __init__(self, base_url: str, api_key: str, http: httpx.Client | None = None):
        self.base_url = base_url.rstrip("/")
        self.headers = {"access_token": api_key, "User-Agent": USER_AGENT, "Content-Type": "application/json"}
        self.http = http or httpx.Client(timeout=20)

    def _req(self, metodo: str, caminho: str, json: dict | None = None, params: dict | None = None) -> Any:
        escrita = metodo.upper() != "GET"  # leitura nunca tem efeito: falha de GET é sempre certa (ambiguo=False)
        try:
            r = self.http.request(metodo, f"{self.base_url}{caminho}", json=json, params=params, headers=self.headers)
        except _NAO_CHEGOU as e:
            # Asaas fora do ar ou endereço errado, antes de enviar: certo que nada foi feito.
            raise AsaasError(503, [{"code": "asaas_indisponivel", "description": f"Não foi possível falar com o Asaas agora ({type(e).__name__}). Tente de novo em instantes."}], ambiguo=False)
        except httpx.HTTPError as e:
            # Pode ter chegado (tempo esgotado depois de enviar, conexão caída): ambíguo. Só o TIPO do erro vai na mensagem.
            raise AsaasError(504, [{"code": "asaas_sem_resposta", "description": f"O Asaas não respondeu a tempo ({type(e).__name__}). O pedido pode ter sido feito."}], ambiguo=escrita)
        if r.status_code >= 400:
            # 4xx comum: o Asaas recusou, sem efeito. 5xx e 408/409/423/425/429 numa escrita: pode ter executado (ambíguo).
            raise AsaasError(r.status_code, _erros_do_corpo(r), ambiguo=escrita and (r.status_code >= 500 or r.status_code in _AMBIGUOS_4XX))
        try:
            return r.json()
        except ValueError:
            # A resposta chegou mas não é JSON: numa escrita não dá para saber o que o Asaas fez.
            raise AsaasError(502, [{"code": "asaas_resposta_invalida", "description": "O Asaas respondeu de um jeito inesperado."}], ambiguo=escrita)

    # Clientes
    def criar_cliente(self, **dados: Any) -> dict:
        return self._req("POST", "/customers", dados)

    def atualizar_cliente(self, cid: str, **dados: Any) -> dict:
        return self._req("PUT", f"/customers/{cid}", dados)

    # Assinaturas
    def criar_assinatura(self, **dados: Any) -> dict:
        return self._req("POST", "/subscriptions", dados)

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
