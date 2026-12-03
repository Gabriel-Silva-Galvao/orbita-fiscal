"""PLAN-010 / F0-T6: corridas da Fase 0 entre PROCESSOS (RF-01 migração, RF-02 auditoria). Escritas ANTES da correção
(F0-T1/F0-T2): na versão atual, os testes `test_rf01_*` e `test_rf02_*` falham de propósito.

Mesmo método de `test_corridas_plan009.py`: processos `spawn` (cada um com a PRÓPRIA conexão ao mesmo arquivo SQLite
temporário), largada por `multiprocessing.Barrier`, 2/3/4 processos, mais de uma rodada. Para a corrida não depender de
sorte, o trabalhador (`tests/corridas_equipe.py`) dorme um instante logo DEPOIS da leitura (último hash / versões feitas) e
ANTES da escrita. Esse gancho fica só no `execute` da conexão: depois da correção (`BEGIN IMMEDIATE` antes da leitura) o
sono acontece dentro do bloqueio de escrita, os outros esperam o `busy_timeout` e os testes passam.

Rodar separado:   pytest -m corridas   (ou o runner: --paths tests/test_corridas_fase0.py)

Mapa critério -> teste:
- RF-01 (duas subidas na mesma base vazia: nenhuma exceção, cada versão uma vez, esquema completo):
  test_rf01_subidas_simultaneas_aplicam_cada_versao_uma_vez
- RF-02 (cadeia de auditoria íntegra sob escrita concorrente; sem hash_anterior repetido; N x M linhas):
  test_rf02_auditorias_simultaneas_mantem_a_cadeia_integra
- Controles do harness (a corrida é real, e a técnica da correção a elimina; independem do código do app):
  test_controle_negativo_ler_depois_gravar_sem_transacao_bifurca_a_cadeia,
  test_controle_begin_immediate_antes_da_leitura_nao_bifurca
- Sanidade do harness: test_controle_sem_atraso_e_um_processo_so_a_cadeia_fica_integra (sequencial, sem corrida)

Só e-mails @orbita.test; nenhuma chave real.
"""
from __future__ import annotations

import multiprocessing as mp
import sqlite3
import time

import pytest

from app import migracoes
from app.db import Banco
from app.servicos import registro
from tests.corridas_equipe import trabalhador

pytestmark = pytest.mark.corridas

ESPERA = 90.0
ATRASO_AUDITORIA = 0.05  # entre ler o último hash e gravar
ATRASO_MIGRACAO = 0.2  # entre ler as versões feitas e aplicar
RODADAS = 2


def correr(caminho: str, operacao: str, kws: list[dict]) -> list[tuple]:
    """Um processo spawn por item de `kws`; todos largam juntos na barreira. Devolve um resultado por processo
    (`("ok", v)` | `("exc", texto)`). Processo mudo = falha do teste (nunca um 'passou' por falta de resposta)."""
    ctx = mp.get_context("spawn")
    n = len(kws)
    barreira, fila = ctx.Barrier(n), ctx.Queue()
    procs = [ctx.Process(target=trabalhador, args=(i, caminho, operacao, kws[i], barreira, fila), daemon=True) for i in range(n)]
    for p in procs:
        p.start()
    recebidos: dict[int, tuple] = {}
    limite = time.monotonic() + ESPERA
    try:
        while len(recebidos) < n:
            if time.monotonic() > limite or (not any(p.is_alive() for p in procs) and fila.empty()):
                pytest.fail(f"processos sem resposta em {operacao}: recebidos={sorted(recebidos)} de {n}", pytrace=False)
            try:
                i, r = fila.get(timeout=2)
            except Exception:  # noqa: BLE001  (fila vazia: volta a conferir o prazo)
                continue
            recebidos[i] = r
    finally:
        for p in procs:
            p.join(10)
            if p.is_alive():
                p.terminate()
    return [recebidos[i] for i in range(n)]


def base_vazia(pasta, nome: str) -> str:
    """Arquivo SQLite vazio (sem tabelas), já em WAL como o `Banco` deixa; o PRAGMA fica fora da corrida."""
    caminho = str(pasta / nome)
    con = sqlite3.connect(caminho)
    con.execute("PRAGMA journal_mode=WAL")
    con.close()
    return caminho


def esquema(caminho: str) -> set[tuple[str, str]]:
    con = sqlite3.connect(caminho)
    try:
        return {(t, n) for t, n in con.execute("SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    finally:
        con.close()


# =====================================================================================================================
# RF-01: migrações em subidas simultâneas
# =====================================================================================================================
@pytest.mark.parametrize("n", [2, 3, 4])
def test_rf01_subidas_simultaneas_aplicam_cada_versao_uma_vez(tmp_path, n):
    # referência: o esquema que uma subida sozinha produz
    ref = Banco(str(tmp_path / "referencia.db"))
    migracoes.aplicar(ref.con)
    esperado = esquema(str(tmp_path / "referencia.db"))
    versoes = [v for v, _, _ in migracoes.MIGRACOES]
    ref.con.close()

    for r in range(RODADAS):
        ctx = f"n={n} rodada {r}"
        caminho = base_vazia(tmp_path, f"subida_{n}_{r}.db")
        rs = correr(caminho, "migrar", [{"atraso": ATRASO_MIGRACAO}] * n)
        excecoes = [x for x in rs if x[0] == "exc"]
        assert not excecoes, f"{ctx}: subida falhou em {len(excecoes)} de {n} processos: {excecoes}"
        aplicadas = sorted(v for _, lista in rs for v in lista)
        assert aplicadas == versoes, f"{ctx}: cada versão deve ser aplicada por UM processo só: {aplicadas}"
        con = sqlite3.connect(caminho)
        try:
            gravadas = [x[0] for x in con.execute("SELECT versao FROM migracoes ORDER BY versao")]
        finally:
            con.close()
        assert gravadas == versoes, f"{ctx}: tabela migracoes {gravadas} != {versoes}"
        assert esquema(caminho) == esperado, f"{ctx}: esquema incompleto ou diferente: {esperado ^ esquema(caminho)}"


# =====================================================================================================================
# RF-02: auditoria em escritas simultâneas
# =====================================================================================================================
@pytest.mark.parametrize("n", [2, 3, 4])
def test_rf02_auditorias_simultaneas_mantem_a_cadeia_integra(tmp_path, n):
    vezes = 3
    for r in range(RODADAS):
        ctx = f"n={n} rodada {r}"
        caminho = str(tmp_path / f"audit_{n}_{r}.db")
        pai = Banco(caminho)
        migracoes.aplicar(pai.con)
        rs = correr(caminho, "auditar", [{"atraso": ATRASO_AUDITORIA, "vezes": vezes}] * n)
        excecoes = [x for x in rs if x[0] == "exc"]
        assert not excecoes, f"{ctx}: auditar falhou em {len(excecoes)} de {n} processos: {excecoes}"
        linhas = pai.todos("SELECT id, hash_anterior, hash FROM auditoria ORDER BY id")
        assert len(linhas) == n * vezes, f"{ctx}: {len(linhas)} linhas, esperado {n * vezes}"
        anteriores = [l["hash_anterior"] for l in linhas]
        assert len(set(anteriores)) == len(anteriores), f"{ctx}: hash_anterior repetido (a cadeia bifurcou): {anteriores}"
        assert registro.conferir_auditoria(pai) is None, f"{ctx}: cadeia quebrada na linha {registro.conferir_auditoria(pai)}"
        pai.con.close()


# =====================================================================================================================
# Controles do harness: independem do código do app (só SQLite)
# =====================================================================================================================
def _nova_cadeia(pasta, nome: str) -> str:
    caminho = base_vazia(pasta, nome)
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE cadeia (id INTEGER PRIMARY KEY AUTOINCREMENT, anterior TEXT NOT NULL, atual TEXT NOT NULL)")
    con.commit()
    con.close()
    return caminho


def _lido(caminho: str) -> list[tuple[str, str]]:
    con = sqlite3.connect(caminho)
    try:
        return [(a, b) for a, b in con.execute("SELECT anterior, atual FROM cadeia ORDER BY id")]
    finally:
        con.close()


def test_controle_negativo_ler_depois_gravar_sem_transacao_bifurca_a_cadeia(tmp_path):
    """O padrão que o PLAN-010 elimina (SELECT do último hash e INSERT em transações separadas), com a mesma janela
    alargada: precisa bifurcar. Se nunca bifurcasse, os testes verdes de RF-02 não provariam nada."""
    caminho = _nova_cadeia(tmp_path, "ingenua.db")
    rs = correr(caminho, "cadeia", [{"atraso": ATRASO_AUDITORIA, "vezes": 3, "imediato": False}] * 3)
    assert all(x[0] == "ok" for x in rs), rs  # a escrita em si não falha: o defeito é silencioso
    anteriores = [a for a, _ in _lido(caminho)]
    assert len(anteriores) == 9
    assert len(set(anteriores)) < len(anteriores), f"o harness não produziu a bifurcação: {anteriores}"


def test_controle_begin_immediate_antes_da_leitura_nao_bifurca(tmp_path):
    """O padrão da correção (BEGIN IMMEDIATE antes do SELECT), com a mesma janela: nenhum `anterior` repetido e a cadeia
    encadeia linha a linha. Prova que a técnica resolve o que o controle acima mostra."""
    caminho = _nova_cadeia(tmp_path, "imediata.db")
    rs = correr(caminho, "cadeia", [{"atraso": ATRASO_AUDITORIA, "vezes": 3, "imediato": True}] * 3)
    assert all(x[0] == "ok" for x in rs), rs
    linhas = _lido(caminho)
    assert len(linhas) == 9
    assert len({a for a, _ in linhas}) == 9, f"hash anterior repetido: {linhas}"
    assert all(linhas[i][0] == linhas[i - 1][1] for i in range(1, 9)), f"cadeia não encadeia: {linhas}"


def test_controle_sem_atraso_e_um_processo_so_a_cadeia_fica_integra(tmp_path):
    """Sanidade: um único processo, sem corrida e sem gancho, produz cadeia íntegra pelo mesmo caminho do app."""
    caminho = str(tmp_path / "um.db")
    pai = Banco(caminho)
    migracoes.aplicar(pai.con)
    rs = correr(caminho, "auditar", [{"atraso": 0, "vezes": 5}])
    assert rs == [("ok", 5)], rs
    assert len(pai.todos("SELECT id FROM auditoria")) == 5
    assert registro.conferir_auditoria(pai) is None
    pai.con.close()
