"""Rotas de Clientes da API da equipe, `/equipe/v1/clientes` (PLAN-012 C3; contrato na seção 6).

Rotas finas: validam a entrada (pydantic `extra="forbid"`, id no formato uuid4) e chamam `servicos/clientes_equipe.py`. A autorização é
`exige_auditado(acao)` (= `exige` da sessão da equipe, com 403 auditado, Q-14); o `Ator` vem da sessão, nunca do corpo. A busca é POST
com o termo no corpo: e-mail nunca vai em URL, query ou log.
"""
from __future__ import annotations

from fastapi import Depends, FastAPI, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from app.auth import ip_do_cliente
from app.equipe.acesso import exige_auditado
from app.servicos import clientes_equipe
from app.servicos.base import Ator

P = "/equipe/v1"
UUID_PADRAO = r"(?i)^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"


class EntradaBusca(BaseModel):
    model_config = ConfigDict(extra="forbid")

    termo: str = Field(max_length=2000)  # acima de 254 o serviço responde 422 `termo_invalido`


class EntradaMotivo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: str = Field(max_length=2000)  # 3 a 300 DEPOIS de normalizar espaços: confere o serviço


def instalar_rotas_clientes(app: FastAPI) -> None:
    """Direto no app (sem `include_router`), como `rotas.py`: as varreduras dos testes enxergam as rotas."""
    r = app

    @r.post(P + "/clientes/busca")
    def buscar(req: Request, corpo: EntradaBusca, ator: Ator = Depends(exige_auditado("buscar_cliente"))):
        return clientes_equipe.buscar(req.app.state.banco, ator, corpo.termo, ip=ip_do_cliente(req))

    @r.get(P + "/clientes/{cliente_id}")
    def ficha(req: Request, cliente_id: str = Path(pattern=UUID_PADRAO), ator: Ator = Depends(exige_auditado("ver_ficha_resumida"))):
        return clientes_equipe.ficha(req.app.state.banco, req.app.state.asaas, ator, cliente_id, ip=ip_do_cliente(req))

    @r.post(P + "/clientes/{cliente_id}/documento")
    def documento(req: Request, corpo: EntradaMotivo, cliente_id: str = Path(pattern=UUID_PADRAO),
                  ator: Ator = Depends(exige_auditado("ver_documento_inteiro"))):
        return clientes_equipe.revelar_documento(req.app.state.banco, ator, cliente_id, corpo.motivo, ip=ip_do_cliente(req))

    @r.post(P + "/clientes/{cliente_id}/sessoes/encerrar")
    def encerrar(req: Request, corpo: EntradaMotivo, cliente_id: str = Path(pattern=UUID_PADRAO),
                 ator: Ator = Depends(exige_auditado("encerrar_sessoes_cliente"))):
        return clientes_equipe.encerrar_sessoes(req.app.state.banco, ator, cliente_id, corpo.motivo, ip=ip_do_cliente(req))
