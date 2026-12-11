"""Intenção de assinar (PLAN-015 C5, item 37). A intenção é gravada (commit) ANTES de chamar o Asaas e leva a `externalReference`
`orbita:v1:<usuario_id>:<intencao_id>`: se o Asaas criou a assinatura e a resposta se perdeu, ela é achada por essa referência.
Estados: em_curso -> concluida | sem_efeito | incerta. Sem dado pessoal (só ids, plano e forma)."""
from __future__ import annotations

import secrets
import time

from app.db import Banco

ESTADOS = ("em_curso", "concluida", "sem_efeito", "incerta")


def referencia(usuario_id: str, intencao_id: str) -> str:
    return f"orbita:v1:{usuario_id}:{intencao_id}"


def criar(banco: Banco, usuario_id: str, plano: str, forma: str) -> str:
    iid = secrets.token_hex(12)
    agora = time.time()
    banco.executar(
        "INSERT INTO cobranca_intencoes (id, usuario_id, tipo, estado, plano, forma, subscription_id, criada_em, atualizada_em)"
        " VALUES (?, ?, 'assinar', 'em_curso', ?, ?, NULL, ?, ?)",
        iid, usuario_id, plano, forma, agora, agora,
    )
    return iid


def _marcar(banco: Banco, intencao_id: str, estado: str, subscription_id: str | None = None) -> None:
    assert estado in ESTADOS
    banco.executar(
        "UPDATE cobranca_intencoes SET estado = ?, subscription_id = COALESCE(?, subscription_id), atualizada_em = ? WHERE id = ?",
        estado, subscription_id, time.time(), intencao_id,
    )


def concluir(banco: Banco, intencao_id: str, subscription_id: str) -> None:
    _marcar(banco, intencao_id, "concluida", subscription_id)


def marcar_sem_efeito(banco: Banco, intencao_id: str) -> None:
    _marcar(banco, intencao_id, "sem_efeito")


def marcar_incerta(banco: Banco, intencao_id: str) -> None:
    _marcar(banco, intencao_id, "incerta")


def pendentes_da_pessoa(banco: Banco, usuario_id: str) -> list[dict]:
    """Intenções `incerta` ou `em_curso` da pessoa, da mais antiga para a mais nova. Quem chama já segura a reserva da conta
    (`uma_operacao_por_vez`), então uma `em_curso` que ainda existe é de um processo que caiu (velha)."""
    return banco.todos(
        "SELECT * FROM cobranca_intencoes WHERE usuario_id = ? AND estado IN ('incerta', 'em_curso') ORDER BY criada_em, id", usuario_id,
    )
