"""Formato único de erro das duas APIs (PLAN-010 / F0-T3, RF-03): `{"detail": {"codigo": str, "mensagem": str}}`.

`instalar_handlers(app)` troca três respostas:
- validação (`RequestValidationError`): 422 `entrada_invalida` com `campos` (caminhos), SEM `input` nem `ctx` (o valor enviado,
  por exemplo uma senha, nunca volta na resposta);
- `HTTPException` com `detail` em texto: vira `{codigo, mensagem}` (o `detail` que já é dict com codigo e mensagem fica como está;
  cabeçalhos como `WWW-Authenticate` e `Retry-After` são mantidos);
- erro inesperado: 500 `erro_interno`, sem pilha nem texto da exceção. O log leva só o tipo da exceção e o modelo da rota
  (método + caminho com `{parâmetros}`), nunca o corpo, a query string nem o valor dos parâmetros.

A simulação do Asaas (`/asaas-sim`) mantém o formato do Asaas: os pedidos dela seguem para os handlers padrão do FastAPI.

`corpo_plano` monta o corpo da API do cliente (DN-01 aditivo): as chaves planas `{codigo, descricao, ...}` que o site já lê
ficam como estão e ganham `detail`.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler as _http_padrao
from fastapi.exception_handlers import request_validation_exception_handler as _validacao_padrao
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("app.erros")

PREFIXO_ASAAS_SIM = "/asaas-sim"

# (codigo, mensagem) por status, para o `detail` em texto das HTTPException (ex.: 404 e 405 do próprio roteador).
_PADRAO: dict[int, tuple[str, str]] = {
    400: ("requisicao_invalida", "Pedido inválido."),
    401: ("nao_autenticado", "Entre na sua conta."),
    403: ("acesso_negado", "Você não tem permissão para isso."),
    404: ("nao_encontrado", "Não encontramos o que você pediu."),
    405: ("metodo_nao_permitido", "Este método não vale para este endereço."),
    409: ("conflito", "O pedido conflita com o estado atual."),
    410: ("indisponivel", "Isto não está mais disponível."),
    413: ("pedido_grande", "O pedido passou do tamanho permitido."),
    415: ("tipo_nao_suportado", "Formato de conteúdo não aceito."),
    422: ("entrada_invalida", "Confira os dados enviados."),
    429: ("muitas_tentativas", "Muitas tentativas. Tente de novo em instantes."),
    500: ("erro_interno", "Não conseguimos concluir agora. Tente de novo em instantes."),
    503: ("indisponivel", "Serviço indisponível no momento."),
}


def _padrao(status: int) -> tuple[str, str]:
    if status in _PADRAO:
        return _PADRAO[status]
    if status >= 500:
        return _PADRAO[500]
    return _PADRAO[400]


def corpo_plano(codigo: str, descricao: str, **extra) -> dict:
    """Corpo da API do cliente: chaves planas de sempre (`codigo`, `descricao`, extras) + `detail` (DN-01 aditivo)."""
    return {"codigo": codigo, "descricao": descricao, **extra, "detail": {"codigo": codigo, "mensagem": descricao}}


def _normalizar(status: int, detail) -> dict:
    codigo, mensagem = _padrao(status)
    if isinstance(detail, dict):
        if isinstance(detail.get("codigo"), str) and isinstance(detail.get("mensagem"), str):
            return detail
        return {**detail, "codigo": detail.get("codigo") if isinstance(detail.get("codigo"), str) else codigo,
                "mensagem": detail.get("mensagem") if isinstance(detail.get("mensagem"), str) else mensagem}
    return {"codigo": codigo, "mensagem": mensagem}


def _modelo_da_rota(request: Request) -> str:
    rota = request.scope.get("route")
    return getattr(rota, "path", None) or "(sem rota)"


def instalar_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validacao(request: Request, exc: RequestValidationError):
        if request.url.path.startswith(PREFIXO_ASAAS_SIM):
            return await _validacao_padrao(request, exc)
        campos = [".".join(str(p) for p in e.get("loc", ())) for e in exc.errors()]
        codigo, mensagem = _padrao(422)
        return JSONResponse({"detail": {"codigo": codigo, "mensagem": mensagem, "campos": campos}}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith(PREFIXO_ASAAS_SIM):
            return await _http_padrao(request, exc)
        headers = getattr(exc, "headers", None)
        body = None if exc.status_code in (204, 304) else {"detail": _normalizar(exc.status_code, exc.detail)}
        if body is None:
            from starlette.responses import Response

            return Response(status_code=exc.status_code, headers=headers)
        return JSONResponse(body, status_code=exc.status_code, headers=headers)

    @app.exception_handler(Exception)
    async def _inesperado(request: Request, exc: Exception):
        # Só o tipo e a rota (modelo do caminho). Nada de corpo, query string, valores de parâmetro, texto da exceção ou pilha.
        log.error("erro inesperado: %s em %s %s", type(exc).__name__, request.method, _modelo_da_rota(request))
        codigo, mensagem = _padrao(500)
        return JSONResponse({"detail": {"codigo": codigo, "mensagem": mensagem}}, status_code=500)
