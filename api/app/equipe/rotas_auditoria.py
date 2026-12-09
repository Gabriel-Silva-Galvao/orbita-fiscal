"""Rotas de Auditoria da API da equipe, `/equipe/v1/auditoria` (PLAN-014 C4, D-16; contrato na seção 6 do plano).

Rotas finas: validam a entrada (lista fechada de parâmetros, sem repetição; formatos conferidos pelo serviço) e chamam
`servicos/auditoria_equipe.py`. A autorização é `exige_auditado(acao)` (= `exige` da sessão da equipe, com 403 auditado, Q-14): só Admin no
`admin.`, com `ADMIN_IPS` conferido a cada pedido. O `Ator` vem da sessão, nunca do corpo. A conferência da cadeia é POST por ter efeito
(grava uma linha e custa leitura da tabela); o corpo é `{}`.
"""
from __future__ import annotations

from fastapi import Depends, FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict

from app.auth import ip_do_cliente
from app.equipe.acesso import exige_auditado
from app.servicos import auditoria_equipe
from app.servicos.base import Ator, ErroDeNegocio

P = "/equipe/v1"
PARAMETROS_DA_LISTA = frozenset({"pessoa", "acao", "cliente", "pedido", "de", "ate", "limite", "antes"})


class EntradaCadeia(BaseModel):
    model_config = ConfigDict(extra="forbid")  # sem corpo útil: `{}`


def instalar_rotas_auditoria(app: FastAPI) -> None:
    """Direto no app (sem `include_router`), como as outras: as varreduras dos testes enxergam as rotas."""
    r = app

    @r.get(P + "/auditoria")
    def lista(req: Request, pessoa: str | None = Query(default=None, max_length=64), acao: str | None = Query(default=None, max_length=64),
              cliente: str | None = Query(default=None, max_length=64), pedido: str | None = Query(default=None, max_length=16),
              de: str | None = Query(default=None, max_length=16), ate: str | None = Query(default=None, max_length=16),
              limite: int = Query(default=auditoria_equipe.LIMITE_PADRAO, ge=1, le=auditoria_equipe.LIMITE_MAX),
              antes: int | None = Query(default=None, ge=1, le=2 ** 62),
              ator: Ator = Depends(exige_auditado("ver_auditoria"))):
        chaves = [k for k, _ in req.query_params.multi_items()]
        if set(chaves) - PARAMETROS_DA_LISTA or len(chaves) != len(set(chaves)):  # lista fechada; repetido não vale (nada é ignorado em silêncio)
            raise ErroDeNegocio(422, "parametro_invalido", "Parâmetro de consulta não aceito.")
        filtros = {"pessoa": pessoa, "acao": acao, "cliente": cliente, "pedido": pedido, "de": de, "ate": ate}
        return auditoria_equipe.listar(req.app.state.banco, ator, filtros, limite, antes, ip=ip_do_cliente(req))

    @r.get(P + "/auditoria/opcoes")
    def opcoes(req: Request, ator: Ator = Depends(exige_auditado("ver_auditoria"))):
        if req.query_params:
            raise ErroDeNegocio(422, "parametro_invalido", "Parâmetro de consulta não aceito.")
        return auditoria_equipe.opcoes(req.app.state.banco, ator)

    @r.post(P + "/auditoria/cadeia")
    def cadeia(req: Request, corpo: EntradaCadeia, ator: Ator = Depends(exige_auditado("conferir_cadeia_auditoria"))):
        return auditoria_equipe.conferir_cadeia(req.app.state.banco, ator, ip=ip_do_cliente(req))
