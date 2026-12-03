"""PLAN-010 / F0-T6: processos trabalhadores das corridas da Fase 0 (`tests/test_corridas_fase0.py`).

Não é um teste (o nome não começa com `test_`): é importado pelos filhos criados com `spawn`, como em
`corridas_trabalhadores.py`. Cada filho abre a PRÓPRIA conexão SQLite ao arquivo compartilhado, espera a barreira (largada
simultânea) e roda a operação pedida. Resultado devolvido pela fila: `("ok", valor)` ou `("exc", "Tipo: mensagem")`.

Janela alargada de forma determinística: `ConexaoLenta` embrulha a conexão e dorme logo DEPOIS de uma leitura escolhida
(o último hash da auditoria; as versões em `migracoes`) e ANTES da escrita que depende dela. O gancho é só no `execute` da
conexão, sem conhecer funções internas do app: se a leitura estiver dentro de `BEGIN IMMEDIATE` (a correção planejada), o
sono acontece com o bloqueio de escrita do arquivo na mão e os outros processos esperam; se não estiver, todos leem o
mesmo valor velho e a corrida aparece.

Só dados fictícios; nenhuma chave real.
"""
from __future__ import annotations

import os
import sqlite3
import time

os.environ.setdefault("ASAAS_SIM_ENABLED", "true")
os.environ.setdefault("ORBITA_ENV", "development")

from app import migracoes  # noqa: E402
from app.db import Banco  # noqa: E402
from app.servicos import registro  # noqa: E402
from app.servicos.base import Ator  # noqa: E402

BARREIRA_ESPERA = 60.0
MOTIVO = "Teste de corrida da Fase 0"


class ConexaoLenta:
    """Delega tudo à conexão real; depois de um `execute` cujo SQL casa com `gancho`, dorme `atraso` segundos."""

    def __init__(self, con: sqlite3.Connection, gancho, atraso: float) -> None:
        self._c = con
        self._gancho = gancho
        self._atraso = atraso

    def execute(self, sql, *args, **kw):
        cur = self._c.execute(sql, *args, **kw)
        if self._gancho(" ".join(str(sql).split()).upper()):
            time.sleep(self._atraso)
        return cur

    def __enter__(self):
        self._c.__enter__()
        return self

    def __exit__(self, *a):
        return self._c.__exit__(*a)

    def __getattr__(self, nome):  # commit, rollback, in_transaction, row_factory, close...
        return getattr(self._c, nome)

    def __setattr__(self, nome, valor):
        if nome in ("_c", "_gancho", "_atraso"):
            object.__setattr__(self, nome, valor)
        else:
            setattr(self._c, nome, valor)


def _le_ultimo_hash(sql: str) -> bool:
    return sql.startswith("SELECT") and "FROM AUDITORIA" in sql and "HASH" in sql and "ORDER BY ID DESC" in sql


def _le_migracoes(sql: str) -> bool:
    return sql.startswith("SELECT") and "FROM MIGRACOES" in sql


def _envolver(f):
    try:
        return ("ok", f())
    except BaseException as e:  # noqa: BLE001  (inclusive sqlite3.OperationalError / IntegrityError: o teste quer ver)
        return ("exc", f"{type(e).__name__}: {e}")


def _abrir(caminho: str, gancho, atraso: float) -> Banco:
    """Abre o `Banco` ANTES da barreira (o PRAGMA journal_mode=WAL de um arquivo vazio não faz parte da corrida testada)."""
    banco = Banco(caminho)
    if atraso:
        banco.con = ConexaoLenta(banco.con, gancho, atraso)
    return banco


def _migrar(banco: Banco) -> list[int]:
    with banco.trava:  # como a subida da API: aplicar sobre a conexão do Banco
        return migracoes.aplicar(banco.con)


def _auditar(banco: Banco, indice: int, vezes: int) -> int:
    ator = Ator("equipe", f"eq{indice}@orbita.test", "suporte", MOTIVO)
    for k in range(vezes):
        registro.auditar(banco, ator, "acao_de_teste", "conta", f"u{indice}-{k}")
    return vezes


def _cadeia(caminho: str, indice: int, vezes: int, atraso: float, imediato: bool) -> int:
    """Controle sem código do app: tabela `cadeia(id, anterior, atual)`. Lê o último `atual`, espera e grava o próximo.
    `imediato=False` (padrão que o PLAN-010 corrige): leitura e escrita em transações separadas -> a cadeia bifurca.
    `imediato=True` (padrão da correção): `BEGIN IMMEDIATE` antes da leitura -> a cadeia é única."""
    con = sqlite3.connect(caminho, timeout=30, isolation_level=None)
    try:
        for k in range(vezes):
            if imediato:
                con.execute("BEGIN IMMEDIATE")
            ultimo = con.execute("SELECT atual FROM cadeia ORDER BY id DESC LIMIT 1").fetchone()
            time.sleep(atraso)
            anterior = ultimo[0] if ultimo else ""
            con.execute("INSERT INTO cadeia (anterior, atual) VALUES (?, ?)", (anterior, f"p{indice}-{k}"))
            if imediato:
                con.execute("COMMIT")
    finally:
        con.close()
    return vezes


def trabalhador(indice: int, caminho: str, operacao: str, kw: dict, barreira, fila) -> None:
    """Um processo por tarefa: espera a barreira e roda UMA operação."""
    banco = None
    if operacao == "migrar":
        banco = _abrir(caminho, _le_migracoes, kw["atraso"])
    elif operacao == "auditar":
        banco = _abrir(caminho, _le_ultimo_hash, kw["atraso"])
    try:
        barreira.wait(BARREIRA_ESPERA)
    except BaseException as e:  # noqa: BLE001
        fila.put((indice, ("exc", f"barreira: {type(e).__name__}: {e}")))
        return
    if operacao == "migrar":
        r = _envolver(lambda: _migrar(banco))
    elif operacao == "auditar":
        r = _envolver(lambda: _auditar(banco, indice, kw["vezes"]))
    elif operacao == "cadeia":
        r = _envolver(lambda: _cadeia(caminho, indice, kw["vezes"], kw["atraso"], kw["imediato"]))
    else:
        r = ("exc", f"operacao desconhecida: {operacao}")
    fila.put((indice, r))
