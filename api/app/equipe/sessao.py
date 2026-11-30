"""Sessão da equipe por área (preparação, passo 7, 30/11/2026; regras em docs/admin.md, seções 2, 3 e 8).

- A área vem do `Origin` do pedido: `SUPORTE_URL` é o suporte, `ADMIN_URL` é a administração. Sem `Origin`
  conhecido, nada passa (as telas da equipe só falam com esta API pelo navegador).
- Cada área tem o seu cookie `__Host-` e a sua sessão: a sessão do suporte não vale no admin e vice-versa.
- Sessão cai com 30 minutos sem uso ou 8 horas depois de criada; conta removida perde a sessão.
- `equipe_logada(*papeis)` confere o papel em cada rota; no admin, só o papel Admin entra.
- `exige_reautenticacao` protege as ações sensíveis (5 minutos depois de digitar senha e código de novo).

O login (senha + app autenticador) e a criação da sessão vêm na construção da área da equipe (admin.md, seção 9).
"""
from __future__ import annotations

import hashlib
import time
from typing import Callable

from fastapi import Depends, HTTPException, Request

from app.config import get_settings
from app.db import Banco
from app.servicos.base import Ator

AREAS = ("suporte", "admin")
PAPEIS = ("suporte", "financeiro", "admin")
COOKIE = {"suporte": "__Host-orbita_suporte", "admin": "__Host-orbita_admin"}
OCIOSA_SEGUNDOS = 30 * 60
MAXIMO_SEGUNDOS = 8 * 3600
REAUTH_SEGUNDOS = 5 * 60


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _norm(url: str) -> str:
    return url.rstrip("/").lower()


def origens() -> dict[str, str]:
    """origem -> área."""
    s = get_settings()
    return {_norm(s.suporte_url): "suporte", _norm(s.admin_url): "admin"}


def area_do_pedido(req: Request) -> str:
    area = origens().get(_norm(req.headers.get("origin", "")))
    if not area:
        raise HTTPException(403, {"codigo": "origem_recusada", "mensagem": "Pedido fora das áreas da equipe."})
    return area


def _erro_sessao() -> HTTPException:
    return HTTPException(401, {"codigo": "sem_sessao_equipe", "mensagem": "Entre na área da equipe."})


def sessao_da_area(req: Request) -> dict:
    """Lê o cookie da área de onde veio o pedido e devolve a sessão válida (com a pessoa), ou 401."""
    area = area_do_pedido(req)
    token = req.cookies.get(COOKIE[area])
    if not token:
        raise _erro_sessao()
    banco: Banco = req.app.state.banco
    agora = time.time()
    s = banco.um(
        "SELECT s.token_hash, s.area, s.criada_em, s.ultimo_uso, s.reauth_ate, e.id, e.nome, e.email, e.papel, e.removido_em"
        " FROM equipe_sessoes s JOIN equipe e ON e.id = s.equipe_id WHERE s.token_hash = ?",
        _sha(token),
    )
    if not s or s["area"] != area:
        # Token de outra área: só recusa. Apagar aqui deixaria qualquer um que tenha o token derrubar a sessão certa.
        raise _erro_sessao()
    if s["removido_em"] or agora - s["ultimo_uso"] > OCIOSA_SEGUNDOS or agora - s["criada_em"] > MAXIMO_SEGUNDOS:
        banco.executar("DELETE FROM equipe_sessoes WHERE token_hash = ?", s["token_hash"])
        raise _erro_sessao()
    banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ? WHERE token_hash = ?", agora, s["token_hash"])
    return s


def equipe_logada(*papeis: str) -> Callable[..., Ator]:
    """Dependência das rotas da equipe. `papeis` vazio = qualquer papel da equipe. No admin, só Admin."""
    assert set(papeis) <= set(PAPEIS), papeis

    def dep(req: Request, s: dict = Depends(sessao_da_area)) -> Ator:
        if s["area"] == "admin" and s["papel"] != "admin":
            raise HTTPException(403, {"codigo": "papel", "mensagem": "A administração é só para o papel Admin."})
        if papeis and s["papel"] not in papeis:
            raise HTTPException(403, {"codigo": "papel", "mensagem": "Seu papel não permite esta ação."})
        motivo = req.headers.get("x-motivo")  # ações que mudam algo mandam o motivo (vai para a auditoria)
        req.state.sessao_equipe = s
        return Ator("equipe", s["id"], papel=s["papel"], motivo=motivo)

    return dep


def exige_reautenticacao(req: Request) -> None:
    """Para ações sensíveis (admin.md, seção 3): senha e código de novo nos últimos 5 minutos."""
    s = getattr(req.state, "sessao_equipe", None)
    if not s or not s["reauth_ate"] or s["reauth_ate"] < time.time():
        raise HTTPException(403, {"codigo": "reautenticar", "mensagem": "Confirme sua senha e o código do app para continuar."})


def criar_sessao(banco: Banco, equipe_id: str, area: str, token: str, agora: float | None = None) -> None:
    """Usada pelo login (ainda não construído) e pelos testes."""
    assert area in AREAS
    agora = agora or time.time()
    banco.executar(
        "INSERT INTO equipe_sessoes (token_hash, equipe_id, area, criada_em, ultimo_uso) VALUES (?, ?, ?, ?, ?)",
        _sha(token), equipe_id, area, agora, agora,
    )
