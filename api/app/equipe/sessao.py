"""Sessão da equipe por área (preparação, passo 7, 30/11/2026; PLAN-010 F1-T6; regras em docs/admin.md, seções 2, 3 e 8).

- A área vem do `Origin` do pedido: `SUPORTE_URL` é o suporte, `ADMIN_URL` é a administração. Sem `Origin`
  conhecido, nada passa (as telas da equipe só falam com esta API pelo navegador).
- Na área `admin`, o IP da conexão é conferido contra `ADMIN_IPS` a CADA pedido (403 `ip_recusado`, antes do cookie e do banco;
  ARES-QA-071). Lista vazia (só em desenvolvimento) não filtra; o suporte não é afetado.
- Cada área tem o seu cookie `__Host-` e a sua sessão: a sessão do suporte não vale no admin e vice-versa.
- Sessão cai com 30 minutos sem uso ou 8 horas depois de criada; conta removida perde a sessão. `ultimo_uso` só é regravado
  depois de 60 s (RNF-02): a ociosidade vale pelo valor gravado, então a sessão pode cair até 60 s antes de "30 min do
  último pedido", nunca depois.
- `exige(acao)` é a dependência das rotas: sessão da área → área permitida → papel. Nega por padrão (ação desconhecida = 403) e
  devolve um `Ator` com `area`. `exige_area(*areas)` só confere a área.
- O motivo das ações NÃO vem mais por cabeçalho (D-08): vai no corpo, nas fases seguintes.
- PLAN-014 C6 (D-15): não há mais janela de reautenticação. Ação com `Regra.reauth` leva `confirmacao` (senha + código) no corpo e a ROTA a
  confere (`servicos/confirmacao_equipe.py`). `exige_reautenticacao` e `reauth_ate` ficam só por compatibilidade e nenhuma rota os usa.

O login, a reautenticação e o logout (criação e troca da sessão) ficam em `servicos/identidade_equipe.py`.
"""
from __future__ import annotations

import hashlib
import time
from typing import Callable

from fastapi import Depends, HTTPException, Request

from app.auth import ip_do_cliente
from app.config import get_settings
from app.db import Banco
from app.servicos import permissoes, rede
from app.servicos.base import Ator

AREAS = ("suporte", "admin")
PAPEIS = ("suporte", "financeiro", "admin")
COOKIE = {"suporte": "__Host-orbita_suporte", "admin": "__Host-orbita_admin"}
OCIOSA_SEGUNDOS = 30 * 60
MAXIMO_SEGUNDOS = 8 * 3600
REAUTH_SEGUNDOS = 5 * 60
USO_INTERVALO_SEGUNDOS = 60  # `ultimo_uso` é gravado no máximo uma vez por minuto por sessão (RNF-02)


def _relogio() -> float:
    """Relógio da sessão (os testes o trocam)."""
    return time.time()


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
    """Lê o cookie da área de onde veio o pedido e devolve a sessão válida (com a pessoa), ou 401. Deixa a sessão em
    `req.state.sessao_equipe` para as dependências que vêm depois.

    Ordem: área → (só `admin`) IP em `ADMIN_IPS`, 403 `ip_recusado` → cookie → banco. O IP é conferido a CADA pedido, antes de
    ler o cookie (ARES-QA-071, decisão do dono 03/12/2026) e vale para toda rota que dependa desta função. Só recusa: não
    apaga a sessão (o mesmo cookie volta a valer dentro da lista). É o IP da conexão (`ip_do_cliente`), como no login."""
    area = area_do_pedido(req)
    if area == "admin" and not rede.ip_permitido(ip_do_cliente(req), get_settings().admin_ips):
        raise HTTPException(403, {"codigo": "ip_recusado", "mensagem": "Este endereço não pode entrar na administração."})
    token = req.cookies.get(COOKIE[area])
    if not token:
        raise _erro_sessao()
    banco: Banco = req.app.state.banco
    agora = _relogio()
    s = banco.um(
        "SELECT s.token_hash, s.area, s.criada_em, s.ultimo_uso, s.reauth_ate, s.login_id, e.id, e.nome, e.email, e.papel, e.removido_em"
        " FROM equipe_sessoes s JOIN equipe e ON e.id = s.equipe_id WHERE s.token_hash = ?",
        _sha(token),
    )
    if not s or s["area"] != area:
        # Token de outra área: só recusa. Apagar aqui deixaria qualquer um que tenha o token derrubar a sessão certa.
        raise _erro_sessao()
    if s["removido_em"] or agora - s["criada_em"] > MAXIMO_SEGUNDOS:
        banco.executar("DELETE FROM equipe_sessoes WHERE token_hash = ?", s["token_hash"])
        raise _erro_sessao()
    if agora - s["ultimo_uso"] > OCIOSA_SEGUNDOS:
        # ARES-SEC-051 (Q-01 a): sessão parada por inatividade é recusada, mas a linha NÃO é apagada antes das 8 h: o "Sair" dessa aba ainda
        # precisa achar o `login_id` para derrubar a outra área do mesmo login. A limpeza só apaga depois das 8 h.
        raise _erro_sessao()
    if agora - s["ultimo_uso"] >= USO_INTERVALO_SEGUNDOS:
        banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ? WHERE token_hash = ? AND ultimo_uso < ?", agora, s["token_hash"], agora)
        s["ultimo_uso"] = agora
    req.state.sessao_equipe = s
    return s


def _negar(status: int, codigo: str, mensagem: str) -> HTTPException:
    return HTTPException(status, {"codigo": codigo, "mensagem": mensagem})


def _ator(s: dict) -> Ator:
    return Ator("equipe", s["id"], papel=s["papel"], area=s["area"])


def _reauth_vigente(s: dict) -> bool:
    return bool(s.get("reauth_ate")) and s["reauth_ate"] >= _relogio()


def exige(acao: str, *, confirmacao_na_rota: bool = False) -> Callable[..., Ator]:
    """Dependência única das rotas da equipe. Ordem: sessão da área (401) → área permitida para a ação (403 `area_recusada`)
    → papel (403 `papel`) → ação com `Regra.reauth`: só passa se a rota declarar `confirmacao_na_rota=True` (ela confere senha + código no
    corpo, D-15); sem a declaração, 403 `reautenticar` SEMPRE (falha fechada: rota nova que esqueça a confirmação não libera nada, e a janela
    `reauth_ate` não libera nada). Ação fora da matriz: 403 `sem_permissao` (nega por padrão). Devolve o `Ator` com `area`; a sessão fica
    em `req.state.sessao_equipe`."""

    def dep(s: dict = Depends(sessao_da_area)) -> Ator:
        regra = permissoes.ACOES.get(acao) if isinstance(acao, str) else None
        if regra is None:
            raise _negar(403, "sem_permissao", "Você não tem permissão para esta ação.")
        papeis = regra.papeis_por_area.get(s["area"], frozenset())
        if not papeis:
            raise _negar(403, "area_recusada", "Esta ação não existe nesta área.")
        if not permissoes.pode(s["papel"], s["area"], acao):
            raise _negar(403, "papel", "A administração é só para o papel Admin." if s["area"] == "admin"
                         else "Seu papel não permite esta ação.")
        # PLAN-014 C6 (D-15): `reauth_ate` não libera nada. A confirmação vem no corpo da própria ação e é conferida pela ROTA
        # (`confirmar_na_rota` -> `servicos/confirmacao_equipe.py`: sem ela 403 `reautenticar`; errada 403 `confirmacao_recusada`). Só a rota que
        # declara `confirmacao_na_rota=True` passa daqui; qualquer outra rota com ação `reauth=True` é recusada (falha fechada).
        if regra.reauth and not confirmacao_na_rota:
            raise _negar(403, "reautenticar", "Confirme sua senha e o código do app para continuar.")
        return _ator(s)

    return dep


def exige_area(*areas: str) -> Callable[..., Ator]:
    """Só deixa passar a sessão de uma das `areas` (403 `area_recusada`). Devolve o `Ator` com `area`. Áreas desconhecidas
    nunca casam."""
    permitidas = frozenset(a for a in areas if a in AREAS)

    def dep(s: dict = Depends(sessao_da_area)) -> Ator:
        if s["area"] not in permitidas:
            raise _negar(403, "area_recusada", "Esta ação não existe nesta área.")
        if s["area"] == "admin" and s["papel"] != "admin":
            raise _negar(403, "papel", "A administração é só para o papel Admin.")
        return _ator(s)

    return dep


def exige_reautenticacao(req: Request, _s: dict = Depends(sessao_da_area)) -> None:
    """Para ações sensíveis (admin.md, seção 3): senha e código de novo nos últimos 5 minutos. Depende de `sessao_da_area`,
    então a sessão já existe em `req.state.sessao_equipe` quando esta função lê (o `reauth_ate` vem da linha da sessão)."""
    s = getattr(req.state, "sessao_equipe", None)
    if not s or not s["reauth_ate"] or s["reauth_ate"] < _relogio():
        raise HTTPException(403, {"codigo": "reautenticar", "mensagem": "Confirme sua senha e o código do app para continuar."})


def criar_sessao(banco: Banco, equipe_id: str, area: str, token: str, agora: float | None = None, login_id: str | None = None) -> None:
    """Só para os testes (o login de verdade está em `servicos/identidade_equipe.py`, que também grava ip e aparelho). `login_id` (PLAN-014 C8)
    padrão NULL: como as sessões abertas antes da migração 14."""
    assert area in AREAS
    agora = agora or time.time()
    banco.executar(
        "INSERT INTO equipe_sessoes (token_hash, equipe_id, area, criada_em, ultimo_uso, login_id) VALUES (?, ?, ?, ?, ?, ?)",
        _sha(token), equipe_id, area, agora, agora, login_id,
    )
