"""Limites de uso por pessoa da equipe (PLAN-012 Q-05, API4/API6): janela deslizante sobre `equipe_uso`.

A tabela guarda só o id da pessoa, a ação e a hora (nenhum dado de cliente, nenhum termo digitado). A conferência e o registro
são uma transação `BEGIN IMMEDIATE` só (vale entre threads e entre processos): uma rajada não passa do teto. A tentativa recusada
NÃO é gravada (a tabela não cresce com ataque). Quem chama decide auditar o 429 (Q-14, C3). Sem FastAPI: o erro é `ErroDeNegocio`.
"""
from __future__ import annotations

import time

from app.db import Banco, transacao
from app.servicos.base import ErroDeNegocio

# ação -> (máximo de usos, janela em segundos). Q-05: busca 60/10 min; ficha 120/10 min; documento inteiro 10/h; decisões 20/h.
LIMITES: dict[str, tuple[int, int]] = {
    "buscar_cliente": (60, 10 * 60),
    "ver_ficha": (120, 10 * 60),
    "ver_documento_inteiro": (10, 60 * 60),
    "decidir_reembolso": (20, 60 * 60),
}
# PLAN-014 C4 (D-16): a lista da auditoria como a ficha (120 em 10 min); a conferência da cadeia lê a tabela inteira: 6 por hora.
# Tabela à parte de propósito: `test_limites_do_plano` (PLAN-012) trava `LIMITES` por igualdade exata e esta entrega não muda asserção antiga.
LIMITES_AUDITORIA: dict[str, tuple[int, int]] = {
    "ver_auditoria": (120, 10 * 60),
    "conferir_cadeia_auditoria": (6, 60 * 60),
}
# PLAN-014 C8 (D-12): pedir bilhete de troca de área, 10 em 15 min por pessoa (tabela à parte pelo mesmo motivo da de cima).
LIMITES_AREA: dict[str, tuple[int, int]] = {"trocar_area": (10, 15 * 60)}
RETENCAO_SEGUNDOS = 2 * 86400  # maior que a janela mais longa; a rotina `limpeza` apaga o resto


def consumir(banco: Banco, equipe_id: str, acao: str, agora: float | None = None) -> None:
    """Conta um uso de `acao` por `equipe_id`; acima do teto da janela: 429 `limite_excedido`, genérico. Ação fora da tabela:
    ValueError (falha fechada: um limite esquecido não vira "sem limite" em silêncio)."""
    regra = LIMITES.get(acao) or LIMITES_AUDITORIA.get(acao) or LIMITES_AREA.get(acao)
    if regra is None:
        raise ValueError(f"Ação sem limite definido: {acao!r}")
    maximo, janela = regra
    agora = time.time() if agora is None else agora
    with transacao(banco) as con:
        usados = con.execute(
            "SELECT COUNT(*) FROM equipe_uso WHERE equipe_id = ? AND acao = ? AND quando > ?", (equipe_id, acao, agora - janela)
        ).fetchone()[0]
        if usados >= maximo:
            raise ErroDeNegocio(429, "limite_excedido", "Muitos pedidos em pouco tempo. Espere um pouco e tente de novo.")
        con.execute("INSERT INTO equipe_uso (equipe_id, acao, quando) VALUES (?, ?, ?)", (equipe_id, acao, agora))


def limpar(banco: Banco, agora: float) -> int:
    """Apaga os usos com mais de 2 dias (chamada pela rotina `limpeza`). Devolve quantas linhas saíram."""
    return banco.executar("DELETE FROM equipe_uso WHERE quando < ?", agora - RETENCAO_SEGUNDOS)
