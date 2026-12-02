"""PLAN-009 / B5: processos trabalhadores das corridas (`tests/test_corridas_plan009.py`).

Este módulo NÃO é um teste (o nome não começa com `test_`). Ele é importado pelos processos filhos criados com o método
`spawn` (o único que existe no Windows e o que mais se parece com dois processos uvicorn independentes: nada de memória
herdada, cada um abre a PRÓPRIA conexão SQLite ao arquivo compartilhado).

Protocolo: o pai cria uma barreira `multiprocessing.Barrier(n)` e uma fila de tarefas por trabalhador. Cada tarefa é
`(rodada, caminho_do_banco, [(operacao, kwargs), ...])`. O trabalhador abre o `Banco`, espera a barreira (largada
simultânea) e executa as operações em sequência, devolvendo uma lista de resultados serializáveis:

    ("ok", valor) | ("erro", status, codigo) | ("exc", "Tipo: mensagem")

`("exc", ...)` é qualquer exceção que NÃO seja `ErroDeNegocio` (por exemplo `database is locked`): para a regra de negócio
isso é falha, e o teste a trata como tal. Todo relógio é injetado pelo pai (`agora`); nenhum e-mail, token ou chave real.
"""
from __future__ import annotations

import os
import time

os.environ.setdefault("ASAAS_SIM_ENABLED", "true")
os.environ.setdefault("ORBITA_ENV", "development")

from app.config import get_settings  # noqa: E402
from app.db import Banco  # noqa: E402
from app.servicos import acesso_plugin, demo  # noqa: E402
from app.servicos.base import Ator, ErroDeNegocio  # noqa: E402

BARREIRA_ESPERA = 60.0


def _envolver(f):
    try:
        return ("ok", f())
    except ErroDeNegocio as e:
        return ("erro", e.status, e.codigo)
    except BaseException as e:  # noqa: BLE001  (inclusive sqlite3.OperationalError: o teste quer ver)
        return ("exc", f"{type(e).__name__}: {e}")


def _ciclo(banco: Banco, uid: str, agora: float, vezes: int) -> dict:
    """Conecta e, se conseguiu, desconecta o PRÓPRIO aparelho; repete. Conta o que aconteceu."""
    r = {"emitidos": 0, "liberados": 0, "recusas": [], "exc": []}
    for i in range(vezes):
        t = _envolver(lambda: acesso_plugin.emitir_credencial(banco, Ator.cliente(uid), uid, ia="claude", agora=agora + i))
        if t[0] != "ok":
            (r["exc"] if t[0] == "exc" else r["recusas"]).append(t[-1])
            continue
        r["emitidos"] += 1
        aparelho = t[1][1]
        s = _envolver(lambda: acesso_plugin.liberar_aparelho(banco, Ator.cliente(uid), uid, aparelho, agora + i))
        if s[0] == "ok":
            r["liberados"] += 1
        else:
            (r["exc"] if s[0] == "exc" else r["recusas"]).append(s[-1])
    return r


def executar(banco: Banco, operacao: str, kw: dict):
    if operacao == "nada":
        return ("ok", None)
    if operacao == "carimbo":  # controle do harness: pid e hora logo depois da largada
        return ("ok", (os.getpid(), time.time()))
    if operacao == "ingenuo":  # controle negativo: "confere e depois grava" SEM transação nem índice (o erro que o PLAN-009 evita)

        def ingenuo():
            con = banco.con
            n = con.execute("SELECT COUNT(*) FROM ingenuo").fetchone()[0]
            if n >= kw["limite"]:
                return False
            time.sleep(0.05)  # a janela entre conferir e gravar
            con.execute("INSERT INTO ingenuo (x) VALUES (?)", (os.getpid(),))
            con.commit()
            return True

        return _envolver(ingenuo)
    if operacao == "emitir":
        uid = kw["uid"]
        return _envolver(lambda: acesso_plugin.emitir_credencial(banco, Ator.cliente(uid), uid, ia=kw.get("ia", "claude"), agora=kw["agora"]))
    if operacao == "validar":
        return _envolver(lambda: acesso_plugin.validar(banco, kw["token"], kw.get("ia", "claude"), kw["agora"]))
    if operacao == "renovar":
        return _envolver(lambda: acesso_plugin.renovar(banco, kw["token"], kw["agora"]))
    if operacao == "liberar":
        uid = kw["uid"]
        return _envolver(lambda: acesso_plugin.liberar_aparelho(banco, Ator.cliente(uid), uid, kw["aparelho"], kw["agora"]))
    if operacao == "ciclo":
        return _envolver(lambda: _ciclo(banco, kw["uid"], kw["agora"], kw["vezes"]))
    if operacao == "ativar_demo":
        uid = kw["uid"]
        return _envolver(lambda: demo.ativar(banco, Ator.cliente(uid), uid, kw["email"], kw["ip"], kw["agora"]))
    if operacao == "liberar_parados":
        return _envolver(lambda: acesso_plugin.liberar_parados(banco, kw["agora"]))
    if operacao == "limpar":
        return _envolver(lambda: acesso_plugin.limpar(banco, kw["agora"]))
    return ("exc", f"operacao desconhecida: {operacao}")


def trabalhador(indice: int, fila_tarefas, fila_resultados, barreira, antiabuso: str) -> None:
    """Laço do processo filho. `None` na fila = encerrar."""
    s = get_settings()  # o mesmo ajuste que o `monkeypatch` faz no processo do teste
    s.antiabuso_chave = antiabuso
    s.demo_habilitado = True
    while True:
        tarefa = fila_tarefas.get()
        if tarefa is None:
            return
        rodada, caminho, ops = tarefa
        demo.LIMITADOR_IP.filas.clear()  # o limite por IP é memória do processo; cada rodada começa limpa
        banco, abertura = None, None
        try:
            banco = Banco(caminho)
        except BaseException as e:  # noqa: BLE001
            abertura = ("exc", f"abertura: {type(e).__name__}: {e}")
        try:
            barreira.wait(BARREIRA_ESPERA)  # largada simultânea
        except BaseException as e:  # noqa: BLE001
            abertura = abertura or ("exc", f"barreira: {type(e).__name__}: {e}")
        if abertura or banco is None:
            resultados = [abertura or ("exc", "sem banco")] * max(1, len(ops))
        else:
            resultados = [executar(banco, op, kw) for op, kw in ops]
        if banco is not None:
            try:
                banco.con.close()
            except BaseException:  # noqa: BLE001
                pass
        fila_resultados.put((rodada, indice, resultados))
