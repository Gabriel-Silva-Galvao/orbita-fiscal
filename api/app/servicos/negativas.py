"""Auditoria das negativas da equipe (PLAN-012 Q-14): 403 e 429 de rotas da equipe viram uma linha na cadeia, SEM dado do cliente.

Uma linha por pessoa, ação e minuto: o resto do minuto só repete o mesmo código, então não grava de novo (a auditoria não cresce com
sondagem). A conferência e a gravação são uma transação `BEGIN IMMEDIATE` só. Sem FastAPI.
"""
from __future__ import annotations

import re

from app.db import Banco, transacao
from app.servicos.registro import auditar_em

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
JANELA = "-1 minute"
ACOES = frozenset({"acesso_negado", "limite_excedido"})


def alvo_valido(texto: object) -> str | None:
    """O id só entra na linha se tiver o formato real (uuid4, minúsculas depois do `lower`); texto qualquer nunca é gravado."""
    if isinstance(texto, str) and UUID_RE.fullmatch(texto.lower()):  # fullmatch: `$` aceitaria um `\n` no fim (C3-1)
        return texto.lower()
    return None


def auditar_negativa(banco: Banco, *, equipe_id: str | None, papel: str | None, acao: str, motivo: str, alvo_id: object = None,
                     ip: str | None = None) -> bool:
    """Grava `acesso_negado` ou `limite_excedido` (motivo = `<ação pedida>:<código>` ou a ação limitada). Devolve False se já havia
    a mesma linha no último minuto. Falha de gravação sobe (a negativa continua negativa, mas sem rastro seria pior)."""
    if acao not in ACOES:
        raise ValueError(f"Ação de negativa desconhecida: {acao!r}")
    alvo = alvo_valido(alvo_id)
    with transacao(banco) as con:
        repetida = con.execute(
            "SELECT 1 FROM (SELECT acao, motivo, quando FROM auditoria WHERE equipe_id = ? ORDER BY id DESC LIMIT 50)"
            " WHERE acao = ? AND motivo = ? AND quando >= datetime('now', ?) LIMIT 1",
            (equipe_id, acao, motivo, JANELA),
        ).fetchone()
        if repetida:
            return False
        auditar_em(con, equipe_id=equipe_id, papel=papel, acao=acao, alvo_tipo="conta" if alvo else None, alvo_id=alvo,
                   motivo=motivo, ip=ip, aparelho=None)
    return True
