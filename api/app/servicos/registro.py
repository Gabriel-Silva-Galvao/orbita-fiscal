"""Histórico da conta e registro de auditoria (preparação para suporte e admin, passo 4, 27/11/2026).

- `historico_conta`: a linha do tempo de cada conta (assinou, trocou de plano, cancelou, foi suspensa...), com quem
  fez: o cliente, a equipe ou o sistema. É o que a ficha do cliente vai mostrar.
- `auditoria`: só as ações da equipe, do jeito que admin.md (seção 5) pede: só inserção (gatilhos no banco recusam
  UPDATE e DELETE, exceto apagar linhas com mais de 5 anos), cada linha com o hash da anterior para mostrar se alguma
  sumiu ou mudou, e motivo obrigatório.

As funções de serviço chamam `registrar` depois que a ação deu certo; nada é gravado quando a ação falha.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3

from app.db import Banco, transacao
from app.servicos.base import Ator, ErroDeNegocio

GUARDA_AUDITORIA_ANOS = 5  # decisão de 27/11/2026 (admin.md, seção 1)


def _hash(anterior: str, linha: dict) -> str:
    campos = [anterior, linha["quando"], linha["equipe_id"] or "", linha["papel"] or "", linha["acao"], linha["alvo_tipo"] or "",
              linha["alvo_id"] or "", linha["motivo"] or "", linha["ip"] or "", linha["aparelho"] or ""]
    return hashlib.sha256("\x1f".join(campos).encode()).hexdigest()


def _motivo_da_equipe(ator: Ator) -> str | None:
    """None para quem não é da equipe (não audita). Para a equipe, o motivo normalizado; sem motivo, 422."""
    if ator.tipo != "equipe":
        return None
    motivo = " ".join((ator.motivo or "").split())
    if len(motivo) < 3:
        raise ErroDeNegocio(422, "motivo_obrigatorio", "Ações da equipe precisam de um motivo.")
    return motivo


def _recusar_transacao_aberta(banco: Banco, quem: str) -> None:
    # Com uma transação de fora aberta, `transacao` (ou o `with con`) a confirmaria sem querer. Falha alto, sem tocar nela.
    if banco.con.in_transaction:
        raise RuntimeError(f"{quem} não pode rodar dentro de uma transação aberta: use auditar_em(con, ...) na transação da ação.")


def auditar_em(con: sqlite3.Connection, *, equipe_id: str | None, papel: str | None, acao: str, alvo_tipo: str | None,
               alvo_id: str | None, motivo: str | None, ip: str | None, aparelho: str | None) -> None:
    """Grava uma linha da auditoria NA transação aberta de `con` (de `app.db.transacao`, com `BEGIN IMMEDIATE`): a leitura do
    hash anterior e o INSERT ficam sob o mesmo bloqueio de escrita, então duas auditorias ao mesmo tempo (threads ou processos)
    nunca partem do mesmo `hash_anterior`. Não confirma nem desfaz: quem abriu a transação decide, junto com a ação (RF-02).

    `motivo` é OBRIGATÓRIO como argumento (sem padrão, C10): quem audita um evento sem motivo digitado passa `motivo=None`
    de propósito (D-05): eventos de identidade (entrou, saiu, bloqueou_conta...) e leituras não têm motivo digitado; a coluna
    guarda NULL e o hash o trata como texto vazio (o formato do hash não muda). Quem audita ESCRITA da equipe continua
    passando por `auditar`/`registrar`, que exigem o motivo."""
    if not con.in_transaction:
        raise RuntimeError("auditar_em exige uma transação aberta (app.db.transacao).")
    motivo = motivo or None
    ultima = con.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
    anterior = ultima[0] if ultima else ""
    quando = con.execute("SELECT datetime('now')").fetchone()[0]
    linha = {"quando": quando, "equipe_id": equipe_id, "papel": papel, "acao": acao, "alvo_tipo": alvo_tipo,
             "alvo_id": alvo_id, "motivo": motivo[:300] if motivo else None, "ip": ip, "aparelho": aparelho}
    con.execute(
        "INSERT INTO auditoria (quando, equipe_id, papel, acao, alvo_tipo, alvo_id, motivo, ip, aparelho, hash_anterior, hash) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (quando, equipe_id, papel, acao, alvo_tipo, alvo_id, linha["motivo"], ip, aparelho, anterior, _hash(anterior, linha)),
    )


def auditar(banco: Banco, ator: Ator, acao: str, alvo_tipo: str | None = None, alvo_id: str | None = None,
            ip: str | None = None, aparelho: str | None = None) -> None:
    """Grava uma ação da equipe na auditoria, em transação própria. Sem motivo, a ação não acontece (422).
    Dentro de uma transação já aberta levanta `RuntimeError` (use `auditar_em`)."""
    motivo = _motivo_da_equipe(ator)
    if motivo is None:
        return
    with banco.trava:
        _recusar_transacao_aberta(banco, "auditar")
        with transacao(banco) as con:
            auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao=acao, alvo_tipo=alvo_tipo, alvo_id=alvo_id,
                       motivo=motivo, ip=ip, aparelho=aparelho)


def registrar(banco: Banco, ator: Ator, usuario_id: str, acao: str, detalhe: dict | None = None) -> None:
    """Uma linha no histórico da conta e, se quem fez foi a equipe, uma na auditoria: as duas na MESMA transação (ou as
    duas, ou nenhuma). Dentro de uma transação já aberta levanta `RuntimeError`."""
    motivo = _motivo_da_equipe(ator)
    with banco.trava:
        _recusar_transacao_aberta(banco, "registrar")
        with transacao(banco) as con:
            if motivo is not None:
                auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao=acao, alvo_tipo="conta", alvo_id=usuario_id,
                           motivo=motivo, ip=None, aparelho=None)
            con.execute(
                "INSERT INTO historico_conta (usuario_id, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?)",
                (usuario_id, ator.tipo, ator.id, acao, json.dumps(detalhe, ensure_ascii=False) if detalhe else None),
            )


def historico(banco: Banco, usuario_id: str, limite: int = 100) -> list[dict]:
    linhas = banco.todos(
        "SELECT quando, ator_tipo, ator_id, acao, detalhe FROM historico_conta WHERE usuario_id = ? ORDER BY id DESC LIMIT ?",
        usuario_id, limite,
    )
    return [{**l, "detalhe": json.loads(l["detalhe"]) if l["detalhe"] else None} for l in linhas]


def conferir_auditoria(banco: Banco) -> int | None:
    """Refaz a cadeia de hashes. Devolve o id da primeira linha que não confere (alterada, ou com a anterior sumida),
    ou None se tudo confere."""
    anterior = None
    for l in banco.todos("SELECT * FROM auditoria ORDER BY id"):
        if anterior is not None and l["hash_anterior"] != anterior:
            return l["id"]
        if _hash(l["hash_anterior"], l) != l["hash"]:
            return l["id"]
        anterior = l["hash"]
    return None


# Migração 3 (app/migracoes.py). Os gatilhos são o que torna a auditoria "só de inserção" no próprio banco: nem a API
# nem um script com acesso ao arquivo conseguem editar ou apagar uma linha sem mexer no esquema.
ESQUEMA_V3 = [
    """CREATE TABLE historico_conta (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario_id  TEXT NOT NULL,
        quando      TEXT NOT NULL DEFAULT (datetime('now')),
        ator_tipo   TEXT NOT NULL,
        ator_id     TEXT,
        acao        TEXT NOT NULL,
        detalhe     TEXT
    )""",
    "CREATE INDEX historico_conta_usuario ON historico_conta (usuario_id, id)",
    """CREATE TABLE auditoria (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        quando         TEXT NOT NULL,
        equipe_id      TEXT,
        papel          TEXT,
        acao           TEXT NOT NULL,
        alvo_tipo      TEXT,
        alvo_id        TEXT,
        motivo         TEXT,
        ip             TEXT,
        aparelho       TEXT,
        hash_anterior  TEXT NOT NULL,
        hash           TEXT NOT NULL
    )""",
    "CREATE INDEX auditoria_alvo ON auditoria (alvo_tipo, alvo_id)",
    "CREATE INDEX auditoria_equipe ON auditoria (equipe_id, id)",
    "CREATE TRIGGER auditoria_sem_edicao BEFORE UPDATE ON auditoria "
    "BEGIN SELECT RAISE(ABORT, 'A auditoria nao pode ser editada.'); END",
    f"CREATE TRIGGER auditoria_sem_exclusao BEFORE DELETE ON auditoria "
    f"WHEN old.quando > datetime('now', '-{GUARDA_AUDITORIA_ANOS} years') "
    f"BEGIN SELECT RAISE(ABORT, 'A auditoria so pode ser apagada depois de {GUARDA_AUDITORIA_ANOS} anos.'); END",
]
