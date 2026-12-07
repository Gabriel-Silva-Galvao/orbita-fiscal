"""Rotas de leitura de Reembolsos da API da equipe, `/equipe/v1/reembolsos` (PLAN-012 C5; contrato na seção 6).

Rotas finas: validam a entrada (lista fechada de parâmetros, id numérico) e chamam `servicos/reembolsos_equipe.py`. A autorização é
`exige_auditado("ver_reembolsos")` (= `exige` da sessão da equipe, com 403 auditado, Q-14); o `Ator` vem da sessão. Só GET: a decisão
(`POST /reembolsos/{id}/decisao`, `Idempotency-Key`) é do C6.
"""
from __future__ import annotations

from typing import Literal

from fastapi import Depends, FastAPI, Path, Query, Request

from app.auth import ip_do_cliente
from app.equipe.acesso import exige_auditado
from app.servicos import reembolsos_equipe
from app.servicos.base import Ator, ErroDeNegocio

P = "/equipe/v1"
PARAMETROS_DA_FILA = frozenset({"aba", "revisao", "vencido", "limite", "cursor"})


def instalar_rotas_reembolsos(app: FastAPI) -> None:
    """Direto no app (sem `include_router`), como `rotas.py` e `rotas_clientes.py`: as varreduras dos testes enxergam as rotas."""
    r = app

    @r.get(P + "/reembolsos")
    def fila(req: Request, aba: Literal["para_decidir", "em_analise", "decididos"] = "para_decidir",
             revisao: int | None = Query(default=None, ge=0, le=1), vencido: int | None = Query(default=None, ge=0, le=1),
             limite: int = Query(default=reembolsos_equipe.LIMITE_PADRAO, ge=1, le=reembolsos_equipe.LIMITE_MAX),
             cursor: str | None = Query(default=None),  # tamanho e assinatura: o serviço responde 422 `cursor_invalido`
             ator: Ator = Depends(exige_auditado("ver_reembolsos"))):
        if set(req.query_params) - PARAMETROS_DA_FILA:  # lista fechada: parâmetro desconhecido não é ignorado em silêncio
            raise ErroDeNegocio(422, "parametro_invalido", "Parâmetro de consulta não aceito.")
        return reembolsos_equipe.fila(req.app.state.banco, ator, aba=aba, revisao=revisao, vencido=vencido, limite=limite, cursor=cursor,
                                      ip=ip_do_cliente(req))

    @r.get(P + "/reembolsos/{pedido_id}")
    def detalhe(req: Request, pedido_id: str = Path(pattern=r"^[0-9]{1,12}$"), ator: Ator = Depends(exige_auditado("ver_reembolsos"))):
        return reembolsos_equipe.detalhe(req.app.state.banco, req.app.state.asaas, ator, int(pedido_id), ip=ip_do_cliente(req))
