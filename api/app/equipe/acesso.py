"""`exige_auditado(acao)`: `exige(acao)` da sessão da equipe + auditoria do 403 (PLAN-012 Q-14).

Mesma ordem e mesmos códigos de `exige` (área, papel, reautenticação); só acrescenta a linha `acesso_negado` (ação pedida e código, id do
alvo só se tiver formato de uuid4). 401 e `ip_recusado` não passam por aqui: ainda não há pessoa identificada.
"""
from __future__ import annotations

from typing import Callable

from fastapi import Depends, HTTPException, Request

from app.auth import ip_do_cliente
from app.equipe.sessao import exige, sessao_da_area
from app.servicos import negativas
from app.servicos.base import Ator


def exige_auditado(acao: str, alvo: str = "cliente_id", *, confirmacao_na_rota: bool = False) -> Callable[..., Ator]:
    # PLAN-014 C6 (D-15): `confirmacao_na_rota=True` só nas rotas que chamam `confirmar_na_rota` (senha + código no corpo); sem isso, ação com
    # `Regra.reauth` é sempre 403 `reautenticar` (falha fechada).
    base = exige(acao, confirmacao_na_rota=confirmacao_na_rota)

    def dep(req: Request, s: dict = Depends(sessao_da_area)) -> Ator:
        try:
            return base(s)
        except HTTPException as e:
            if e.status_code == 403:
                codigo = e.detail.get("codigo", "") if isinstance(e.detail, dict) else ""
                negativas.auditar_negativa(
                    req.app.state.banco, equipe_id=s["id"], papel=s["papel"], acao="acesso_negado", motivo=f"{acao}:{codigo}",
                    alvo_id=req.path_params.get(alvo), ip=ip_do_cliente(req),
                )
            raise

    return dep
