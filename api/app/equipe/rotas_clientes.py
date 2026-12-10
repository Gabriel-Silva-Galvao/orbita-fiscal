"""Rotas de Clientes da API da equipe, `/equipe/v1/clientes` (PLAN-012 C3; contrato na seção 6).

Rotas finas: validam a entrada (pydantic `extra="forbid"`, id no formato uuid4) e chamam `servicos/clientes_equipe.py`. A autorização é
`exige_auditado(acao)` (= `exige` da sessão da equipe, com 403 auditado, Q-14); o `Ator` vem da sessão, nunca do corpo. A busca é POST
com o termo no corpo: e-mail nunca vai em URL, query ou log.
"""
from __future__ import annotations

from typing import Callable

from fastapi import Depends, FastAPI, Path, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth import aparelho, ip_do_cliente
from app.equipe.acesso import exige_auditado
from app.equipe.rotas import _utf8
from app.equipe.sessao import COOKIE
from app.servicos import clientes_equipe, confirmacao_equipe
from app.servicos.base import Ator

P = "/equipe/v1"
UUID_PADRAO = r"(?i)^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"


class EntradaBusca(BaseModel):
    model_config = ConfigDict(extra="forbid")

    termo: str = Field(max_length=2000)  # acima de 254 o serviço responde 422 `termo_invalido`


class Confirmacao(BaseModel):
    """PLAN-014 C6 (D-15): senha e código do app, no corpo da própria ação. O `codigo` NÃO tem `pattern` de propósito: formato errado é
    o mesmo 403 `confirmacao_recusada` de código errado (e conta no orçamento do fator, SEC-047), não um 422 que não gasta tentativa."""
    model_config = ConfigDict(extra="forbid")

    senha: str = Field(max_length=128)
    codigo: str = Field(max_length=32)

    texto_utf8 = field_validator("senha", "codigo")(_utf8)


class EntradaMotivo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    motivo: str = Field(max_length=2000)  # 3 a 300 DEPOIS de normalizar espaços: confere o serviço
    confirmacao: Confirmacao | None = None  # D-15: obrigatória nas ações com `Regra.reauth` (sem ela, 403 `reautenticar`); sai do corpo antes do serviço


def confirmar_na_rota(req: Request, ator: Ator, acao: str, confirmacao: Confirmacao | None, validar: Callable[[], object], *,
                      alvo_id: object = None) -> None:
    """Ordem da D-15 (plano 5 C6), depois do `exige`: sem `confirmacao` -> 403 `reautenticar`; validação barata da ação (`validar` levanta
    422 sem gastar o código); limite da ação (429, só olha); `confirmar` (senha + código, uso único). O serviço da ação roda DEPOIS e recebe
    o corpo SEM `confirmacao` (D-E)."""
    banco = req.app.state.banco
    ip = ip_do_cliente(req)
    confirmacao_equipe.exigir(banco, ator, acao, confirmacao, ip=ip, alvo_id=alvo_id)
    validar()
    confirmacao_equipe.limite_da_acao(banco, ator, acao, ip)
    confirmacao_equipe.confirmar(banco, req.cookies.get(COOKIE[ator.area], ""), confirmacao.senha, confirmacao.codigo, ip,
                                 aparelho(req.headers.get("user-agent", "")))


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
                  ator: Ator = Depends(exige_auditado("ver_documento_inteiro", confirmacao_na_rota=True))):
        confirmar_na_rota(req, ator, "ver_documento_inteiro", corpo.confirmacao, lambda: clientes_equipe._motivo(corpo.motivo), alvo_id=cliente_id)
        return clientes_equipe.revelar_documento(req.app.state.banco, ator, cliente_id, corpo.motivo, ip=ip_do_cliente(req))

    @r.post(P + "/clientes/{cliente_id}/sessoes/encerrar")
    def encerrar(req: Request, corpo: EntradaMotivo, cliente_id: str = Path(pattern=UUID_PADRAO),
                 ator: Ator = Depends(exige_auditado("encerrar_sessoes_cliente", confirmacao_na_rota=True))):
        confirmar_na_rota(req, ator, "encerrar_sessoes_cliente", corpo.confirmacao, lambda: clientes_equipe._motivo(corpo.motivo), alvo_id=cliente_id)
        return clientes_equipe.encerrar_sessoes(req.app.state.banco, ator, cliente_id, corpo.motivo, ip=ip_do_cliente(req))
