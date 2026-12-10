"""Rotas de Reembolsos da API da equipe, `/equipe/v1/reembolsos` (PLAN-012 C5 leitura e C6 decisão; contrato na seção 6).

Rotas finas: validam a entrada (lista fechada de parâmetros, id numérico, corpo com `extra="forbid"`) e chamam `servicos/reembolsos_equipe.py`
(leitura) e `servicos/decisao_reembolso.py` (decisão). A autorização é `exige_auditado(acao)` (= `exige` da sessão da equipe, com 403 auditado,
Q-14); o `Ator` vem da sessão, nunca do corpo. A decisão (`POST /reembolsos/{id}/decisao`) pede o cabeçalho `Idempotency-Key` (UUID v4).
"""
from __future__ import annotations

from typing import Literal

from fastapi import Depends, FastAPI, Header, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.auth import ip_do_cliente
from app.equipe.acesso import exige_auditado
from app.equipe.rotas_clientes import Confirmacao, confirmar_na_rota
from app.servicos import decisao_reembolso, reembolsos_equipe
from app.servicos.base import Ator, ErroDeNegocio

P = "/equipe/v1"
PARAMETROS_DA_FILA = frozenset({"aba", "revisao", "vencido", "limite", "cursor"})


class EntradaDecisao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acao: Literal["aprovar", "recusar"]
    motivo: str = Field(max_length=2000)  # 3 a 300 DEPOIS de normalizar espaços: confere o serviço
    motivoRecusa: str | None = Field(default=None, max_length=100)  # obrigatório só na recusa e da lista: confere o serviço
    confirmacao: Confirmacao | None = None  # D-15: obrigatória (sem ela, 403 `reautenticar`); sai do corpo ANTES do serviço (D-E: fora do hash da chave)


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

    @r.post(P + "/reembolsos/{pedido_id}/decisao")
    def decisao(req: Request, corpo: EntradaDecisao, pedido_id: str = Path(pattern=r"^[0-9]{1,12}$"),
                idempotency_key: str | None = Header(default=None),
                ator: Ator = Depends(exige_auditado("decidir_reembolso", confirmacao_na_rota=True))):
        # 200 `{pedido}`, 202 `{"codigo": "nao_confirmado"}` ou 502 `asaas_recusou`; 404/409/422/429 saem como `ErroDeNegocio`.
        # D-15: confirmação (senha + código do app) na própria decisão. Validação barata (chave, corpo) ANTES de gastar o código; o serviço recebe o
        # corpo SEM `confirmacao`, então a senha e o código nunca entram no hash da chave de idempotência, na tabela nem na auditoria (D-E).
        dados = corpo.model_dump(exclude={"confirmacao"})

        def validar() -> None:
            decisao_reembolso.normalizar_chave(idempotency_key)
            decisao_reembolso._validar_corpo(dados)

        confirmar_na_rota(req, ator, "decidir_reembolso", corpo.confirmacao, validar)
        status, saida = decisao_reembolso.decidir(req.app.state.banco, req.app.state.asaas, ator, int(pedido_id), dados,
                                                  idempotency_key, ip=ip_do_cliente(req))
        return JSONResponse(saida, status_code=status)
