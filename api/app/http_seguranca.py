"""Middlewares de segurança HTTP usados pela API do cliente e pela API da equipe (processos separados)."""
from __future__ import annotations

import json

from starlette.exceptions import HTTPException as StarletteHTTPException

from app.erros import corpo_plano

_TEXTO_413 = "O pedido passou do tamanho permitido."


class _CorpoGrande(StarletteHTTPException):
    """Levantada por dentro do `receive` quando o corpo sem Content-Length passa do limite (ARES-QA-077).

    É uma `HTTPException`, e não uma `Exception` solta: o FastAPI relança a `HTTPException` que sai da leitura do corpo
    (uma `Exception` qualquer ali vira 400 `requisicao_invalida`), e o handler de `app.erros` a responde como 413."""

    def __init__(self) -> None:
        super().__init__(status_code=413, detail={"codigo": "pedido_grande", "mensagem": _TEXTO_413})


def _corpo(codigo: str, descricao: str) -> bytes:
    """Corpo JSON das recusas dos middlewares: chaves planas de sempre + `detail` (DN-01 aditivo)."""
    return json.dumps(corpo_plano(codigo, descricao), separators=(",", ":")).encode()


class LimiteDeCorpo:
    """Recusa com 413 o pedido cujo corpo passa do limite, pelo Content-Length ou contando o que chega aos pedaços."""

    def __init__(self, app, maximo: int):
        self.app, self.maximo = app, maximo

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for nome, valor in scope.get("headers", []):
            if nome == b"content-length" and valor.isdigit() and int(valor) > self.maximo:
                return await self._recusar(send)
        recebido = 0

        async def receber():
            nonlocal recebido
            msg = await receive()
            if msg["type"] == "http.request":
                recebido += len(msg.get("body", b""))
                if recebido > self.maximo:
                    raise _CorpoGrande()
            return msg

        try:
            await self.app(scope, receber, send)
        except _CorpoGrande:
            await self._recusar(send)

    @staticmethod
    async def _recusar(send):
        corpo = _corpo("pedido_grande", _TEXTO_413)
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(corpo)).encode())]})
        await send({"type": "http.response.body", "body": corpo})


class ConfereOrigem:
    """Risco S8 (CSRF): SameSite=Lax e o CORS fechado barram o ataque comum, mas um subdomínio comprometido do mesmo site
    ainda conseguiria mandar um POST com o cookie. Pedido que muda estado (POST, PUT, PATCH, DELETE) vindo de navegador
    traz o cabeçalho Origin; se ele não for o do site (SITE_URL), a API recusa com 403. Sem Origin (webhook do Asaas,
    servidor MCP, chamadas de servidor), segue como antes.

    `exigir_origem=True` (API da equipe, PLAN-010 F1-T6): só o navegador fala com ela, então a escrita SEM `Origin` também é
    recusada com 403. O padrão (`False`) é o da API do cliente e não muda."""

    MUDAM_ESTADO = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, app, permitidas: set[str], exigir_origem: bool = False):
        self.app, self.permitidas, self.exigir_origem = app, {o.rstrip("/").lower() for o in permitidas}, exigir_origem

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in self.MUDAM_ESTADO:
            origem = next((v.decode("latin-1") for n, v in scope.get("headers", []) if n == b"origin"), None)
            if (origem is None and self.exigir_origem) or (origem is not None and origem.rstrip("/").lower() not in self.permitidas):
                corpo = _corpo("origem_recusada", "Pedido de outro site recusado.")
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(corpo)).encode())]})
                await send({"type": "http.response.body", "body": corpo})
                return
        await self.app(scope, receive, send)


class CabecalhosDeSeguranca:
    """ARES-QA-004 (S7): cabeçalhos de segurança em toda resposta da API. A API só devolve JSON, então a CSP proíbe tudo;
    a exceção é a documentação de desenvolvimento (/docs e /redoc carregam o Swagger de um CDN). HSTS só com HTTPS."""

    BASE = [
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"strict-origin-when-cross-origin"),
    ]
    CSP = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    HSTS = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
    DOCS = ("/docs", "/redoc")

    def __init__(self, app, hsts: bool):
        self.app, self.hsts = app, hsts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        extras = list(self.BASE)
        if not scope.get("path", "").startswith(self.DOCS):
            extras.append(self.CSP)
        if self.hsts:
            extras.append(self.HSTS)

        async def enviar(msg):
            if msg["type"] == "http.response.start":
                ja = {n.lower() for n, _ in msg.get("headers", [])}
                msg["headers"] = list(msg.get("headers", [])) + [(n, v) for n, v in extras if n not in ja]
            await send(msg)

        await self.app(scope, receive, enviar)
