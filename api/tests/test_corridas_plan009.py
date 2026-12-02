"""PLAN-009 / B5: corridas com PROCESSOS de verdade (T-02, T-05, T-18 e correlatas; §8 e §9.2 do plano).

Os testes de threads e de dois `Banco` no mesmo arquivo (test_aparelhos, test_demo, test_credenciais) já existem. Aqui a
prova é mais forte: processos Python independentes (`multiprocessing`, método `spawn`: nada herdado do pai, cada um com a
PRÓPRIA conexão SQLite ao mesmo arquivo temporário, como dois processos uvicorn), largada simultânea por uma barreira
(`multiprocessing.Barrier`), relógio injetado (`agora`) e cada corrida repetida RODADAS vezes com 2, 3 e 4 processos ativos.

Rodar separado:   pytest -m corridas        (ou o runner: --paths tests/test_corridas_plan009.py)
Desempenho:       pytest -m desempenho      (não bloqueante; grava audit/evidence/pytest/<ts>-plan009-desempenho/)

Mapa critério -> teste:
- T-02 (limite de aparelhos, vivas <= limite, nunca duas na mesma vaga, o resto 409):
  test_t02_pago_*, test_t02_demo_*, test_t02_conectar_e_desconectar_*
- T-05 (um Demo por pessoa, sem Asaas): test_t05_mesma_conta_*, test_t05_mesmo_email_normalizado_*,
  test_t05_controle_emails_diferentes_*
- T-18 / rotação (uma credencial viva por aparelho, a antiga morre, reuso revoga uma vez):
  test_t18_renovacao_concorrente_*, test_t18_reuso_concorrente_*, test_t18_renovar_a_nova_contra_o_reuso_da_antiga_*
- DN-04 (desconexão concorrente; 3 em 30 dias): test_t07_desconexao_concorrente_*, test_dn04_limite_de_tres_*,
  test_dn04_ciclos_de_conectar_e_desconectar_*
- liberar_parados e limpar x emissões: test_parados_e_limpeza_*

Só e-mails @exemplo.com (o Gmail fictício serve só para a normalização); nenhuma chave real.
"""
from __future__ import annotations

import itertools
import json
import multiprocessing as mp
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

import pytest

from app import migracoes
from app.auth import normalizar_destino
from app.config import get_settings
from app.db import Banco
from app.servicos import acesso_plugin
from app.servicos.base import Ator
from tests.corridas_trabalhadores import trabalhador

pytestmark = pytest.mark.corridas

ANTIABUSO = "chave-antiabuso-ficticia-so-de-teste-0001"
SEGREDO = "segredo-do-servidor-mcp-com-mais-de-32-caracteres"
DIA = 86400
T0 = 1_800_000_000.0
GRACA = acesso_plugin.GRACA_ROTACAO
RODADAS = 20
NS = (2, 3, 4)  # processos ATIVOS por rodada (a piscina tem sempre 4; os que sobram esperam na barreira sem fazer nada)
TAMANHO = 4
ESPERA_RODADA = 120.0


# =====================================================================================================================
# Infraestrutura: piscina de processos spawn, fábrica de bancos, ajudas de leitura
# =====================================================================================================================
class Piscina:
    """4 processos spawn que vivem durante o módulo (o custo de importar o app é pago uma vez, não por rodada)."""

    def __init__(self) -> None:
        ctx = mp.get_context("spawn")
        self.barreira = ctx.Barrier(TAMANHO)
        self.resultados = ctx.Queue()
        self.filas = [ctx.Queue() for _ in range(TAMANHO)]
        self.procs = [
            ctx.Process(target=trabalhador, args=(i, self.filas[i], self.resultados, self.barreira, ANTIABUSO), daemon=True)
            for i in range(TAMANHO)
        ]
        for p in self.procs:
            p.start()
        self._rodada = itertools.count(1)

    def rodada(self, caminho: str, tarefas: list[list[tuple[str, dict]]]) -> list[list[tuple]]:
        """Uma tarefa (lista de operações) por processo ativo. Todos largam juntos na barreira. Devolve, por processo ativo,
        a lista de resultados. Processo que não responde = falha do teste (nunca um 'passou' por falta de resposta)."""
        assert 1 <= len(tarefas) <= TAMANHO
        rid = next(self._rodada)
        for i in range(TAMANHO):
            ops = tarefas[i] if i < len(tarefas) else [("nada", {})]
            self.filas[i].put((rid, caminho, ops))
        recebidos: dict[int, list[tuple]] = {}
        limite = time.monotonic() + ESPERA_RODADA
        while len(recebidos) < TAMANHO:
            restante = limite - time.monotonic()
            if restante <= 0 or not all(p.is_alive() for p in self.procs):
                pytest.fail(f"piscina travada ou processo morreu na rodada {rid}: recebidos={sorted(recebidos)}", pytrace=False)
            try:
                r, idx, resultados = self.resultados.get(timeout=min(restante, 5))
            except Exception:  # noqa: BLE001  (fila vazia: volta a conferir o prazo e os processos)
                continue
            assert r == rid, f"resposta de rodada antiga ({r} != {rid})"
            recebidos[idx] = resultados
        return [recebidos[i] for i in range(len(tarefas))]

    def fechar(self) -> None:
        for f in self.filas:
            f.put(None)
        for p in self.procs:
            p.join(15)
            if p.is_alive():
                p.terminate()


@pytest.fixture(scope="module")
def piscina():
    p = Piscina()
    yield p
    p.fechar()


@pytest.fixture(scope="module")
def fabrica(tmp_path_factory):
    """`nova()` -> (Banco do pai, caminho): um arquivo SQLite novo e migrado por rodada; o pai só semeia e confere."""
    pasta = tmp_path_factory.mktemp("corridas")
    contador = itertools.count()
    abertos: list[Banco] = []

    def nova() -> tuple[Banco, str]:
        caminho = str(pasta / f"r{next(contador)}.db")
        b = Banco(caminho)
        with b.trava:
            migracoes.aplicar(b.con)
        abertos.append(b)
        return b, caminho

    yield nova
    for b in abertos:
        try:
            b.con.close()
        except Exception:  # noqa: BLE001
            pass


def conta(banco: Banco, uid: str = "u1", email: str | None = None) -> None:
    if not banco.um("SELECT 1 FROM usuarios WHERE id = ?", uid):
        banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Teste Silva', 'x')", uid, email or f"{uid}@exemplo.com")


def dar_plano(banco: Banco, uid: str = "u1", plano: str = "bronze") -> None:
    conta(banco, uid)
    banco.executar(
        "INSERT OR IGNORE INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?, ?, 'Teste Silva', '52998224725', ?)",
        uid, f"{uid}@exemplo.com", f"cus_{uid}",
    )
    banco.executar(
        "INSERT OR REPLACE INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em)"
        " VALUES (?, ?, ?, 'pix', 'ativo', '2026-11-01', '2026-11-01')",
        uid, f"sub_{uid}", plano,
    )


def emitir(banco: Banco, uid: str = "u1", agora: float = T0) -> tuple[str, str]:
    return acesso_plugin.emitir_credencial(banco, Ator.cliente(uid), uid, ia="claude", agora=agora)


def achatar(por_processo: list[list[tuple]]) -> list[tuple]:
    return [r for lista in por_processo for r in lista]


def oks(rs: list[tuple]) -> list[tuple]:
    return [r for r in rs if r[0] == "ok"]


def erros(rs: list[tuple]) -> list[tuple[int, str]]:
    return [(r[1], r[2]) for r in rs if r[0] == "erro"]


def excecoes(rs: list[tuple]) -> list[tuple]:
    return [r for r in rs if r[0] == "exc"]


def sem_excecao(rs: list[tuple], ctx: str) -> None:
    assert not excecoes(rs), f"{ctx}: exceção que não é regra de negócio: {excecoes(rs)}"


def vivos(banco: Banco, uid: str = "u1") -> list[dict]:
    return banco.todos("SELECT id, vaga FROM plugin_aparelhos WHERE usuario_id = ? AND liberado_em IS NULL ORDER BY vaga", uid)


def contar(banco: Banco, sql: str, *args) -> int:
    return banco.um(sql, *args)["n"]


def historico(banco: Banco, acao: str, uid: str = "u1") -> int:
    return contar(banco, "SELECT COUNT(*) AS n FROM historico_conta WHERE usuario_id = ? AND acao = ?", uid, acao)


def invariantes(banco: Banco, uid: str, limite: int, ctx: str) -> None:
    """O que NUNCA pode ocorrer, em qualquer ordem de chegada: vivas <= limite, vagas distintas dentro de 1..limite, no máximo
    uma credencial viva por aparelho, credencial viva só em aparelho vivo e aparelho vivo sempre com credencial viva."""
    vs = vivos(banco, uid)
    assert len(vs) <= limite, f"{ctx}: {len(vs)} vivas > limite {limite}"
    vagas = [v["vaga"] for v in vs]
    assert len(set(vagas)) == len(vagas), f"{ctx}: duas vivas na mesma vaga {vagas}"
    assert all(1 <= v <= limite for v in vagas), f"{ctx}: vaga fora de 1..{limite}: {vagas}"
    por_aparelho = banco.todos(
        "SELECT aparelho_id, COUNT(*) AS n FROM plugin_credenciais WHERE usuario_id = ? AND revogada_em IS NULL GROUP BY aparelho_id", uid
    )
    assert all(p["n"] == 1 for p in por_aparelho), f"{ctx}: mais de uma credencial viva no mesmo aparelho {por_aparelho}"
    assert {p["aparelho_id"] for p in por_aparelho} == {v["id"] for v in vs}, f"{ctx}: credenciais vivas != aparelhos vivos"


def sem_asaas(banco: Banco, ctx: str) -> None:
    """O Demo nunca cria cliente, assinatura nem reserva de cobrança (nenhuma chamada ao Asaas, nem a reserva que a precede)."""
    for tabela in ("assinantes", "assinaturas", "operacoes_cobranca"):
        assert contar(banco, f"SELECT COUNT(*) AS n FROM {tabela}") == 0, f"{ctx}: {tabela} não está vazia"


# =====================================================================================================================
# Controles do harness: provam que a corrida é real (senão "tudo verde" não significaria nada)
# =====================================================================================================================
def test_controle_os_processos_sao_distintos_e_largam_juntos(piscina, fabrica):
    folgas = []
    for _ in range(5):
        _b, caminho = fabrica()
        rs = achatar(piscina.rodada(caminho, [[("carimbo", {})] for _ in range(TAMANHO)]))
        sem_excecao(rs, "carimbo")
        pids = {x[1][0] for x in rs}
        assert len(pids) == TAMANHO and os.getpid() not in pids
        horas = [x[1][1] for x in rs]
        folgas.append(max(horas) - min(horas))
    assert min(folgas) < 0.5, f"a barreira não sincronizou a largada: folgas {folgas}"


def test_controle_negativo_conferir_e_depois_gravar_sem_transacao_estoura_o_limite(piscina, fabrica):
    """O mesmo harness, contra uma implementação INGÊNUA (lê a contagem, espera, grava): precisa passar do limite em alguma
    rodada. Se nunca passasse, o harness não estaria criando a corrida e os testes verdes de T-02 não provariam nada."""
    estouros = []
    for _ in range(10):
        b, caminho = fabrica()
        b.executar("CREATE TABLE ingenuo (x INTEGER)")
        piscina.rodada(caminho, [[("ingenuo", {"limite": 2})] for _ in range(TAMANHO)])
        estouros.append(contar(b, "SELECT COUNT(*) AS n FROM ingenuo"))
    assert max(estouros) > 2, f"o harness não produziu a corrida: {estouros}"


# =====================================================================================================================
# T-02: aparelhos (RF-C06): o banco decide
# =====================================================================================================================
@pytest.mark.parametrize("plano", ["bronze", "ouro"])
def test_t02_pago_no_maximo_dois_vivos_e_os_demais_409(piscina, fabrica, plano):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"{plano} rodada {r} n={n}"
        b, caminho = fabrica()
        dar_plano(b, "u1", plano)
        tarefas = [[("emitir", {"uid": "u1", "agora": T0 + i * 10 + k}) for k in range(3)] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len(oks(rs)) == 2, f"{ctx}: {len(oks(rs))} vitórias (esperado exatamente 2): {rs}"
        assert erros(rs) == [(409, "limite_de_aparelhos")] * (3 * n - 2), f"{ctx}: {erros(rs)}"
        assert len(vivos(b)) == 2
        invariantes(b, "u1", 2, ctx)
        assert historico(b, "conectou_aparelho") == 2 and historico(b, "limite_de_aparelhos") == 3 * n - 2, ctx


def test_t02_demo_so_uma_vaga_e_os_demais_409(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"demo rodada {r} n={n}"
        b, caminho = fabrica()
        conta(b)
        b.executar("INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('u1', ?, ?)", T0, T0 + 7 * DIA)
        tarefas = [[("emitir", {"uid": "u1", "agora": T0 + 1 + i * 10 + k}) for k in range(2)] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len(oks(rs)) == 1, f"{ctx}: {rs}"
        assert erros(rs) == [(409, "limite_de_aparelhos")] * (2 * n - 1), f"{ctx}: {erros(rs)}"
        invariantes(b, "u1", 1, ctx)
        assert [c["plano"] for c in b.todos("SELECT plano FROM plugin_credenciais")] == ["demo"], ctx


def test_t02_conectar_e_desconectar_ao_mesmo_tempo_nunca_passa_do_limite(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"conectar x desconectar rodada {r} n={n}"
        b, caminho = fabrica()
        dar_plano(b)
        _, a1 = emitir(b, agora=T0)
        emitir(b, agora=T0 + 1)
        tarefas = [[("liberar", {"uid": "u1", "aparelho": a1, "agora": T0 + 50})]] + [
            [("emitir", {"uid": "u1", "agora": T0 + 50 + i}), ("emitir", {"uid": "u1", "agora": T0 + 60 + i})] for i in range(1, n)
        ]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        emissoes_ok = len([x for x in oks(rs) if isinstance(x[1], tuple)])
        assert set(erros(rs)) <= {(409, "limite_de_aparelhos")}, f"{ctx}: {erros(rs)}"
        assert emissoes_ok <= 1, f"{ctx}: só uma vaga foi aberta, mas {emissoes_ok} emissões venceram"
        assert len(vivos(b)) == 1 + emissoes_ok, ctx  # a2 + (0 ou 1 nova); a1 foi liberada
        invariantes(b, "u1", 2, ctx)


# =====================================================================================================================
# T-05: Demo, uma marca por pessoa, sem Asaas
# =====================================================================================================================
VARIANTES_GMAIL = [
    "Fulano.Silva@gmail.com",
    "fulanosilva+loja@gmail.com",
    "fulano.silva@googlemail.com",
    "FULANOSILVA+x.y@Gmail.com",
]


def test_t05_a_normalizacao_das_variantes_gmail_e_a_mesma():
    assert len({normalizar_destino(e) for e in VARIANTES_GMAIL}) == 1  # premissa dos testes abaixo


def test_t05_mesma_conta_ativacao_paralela_uma_vence_e_sem_asaas(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"mesma conta rodada {r} n={n}"
        b, caminho = fabrica()
        conta(b, "u1", VARIANTES_GMAIL[0])
        tarefas = [[("ativar_demo", {"uid": "u1", "email": VARIANTES_GMAIL[0], "ip": f"10.{r}.0.{i}", "agora": T0})] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        criados = [x for x in oks(rs) if x[1][1] is True]
        repetidos = [x for x in oks(rs) if x[1][1] is False]  # idempotente: o mesmo Demo vigente (200)
        assert len(criados) == 1, f"{ctx}: {rs}"
        assert set(erros(rs)) <= {(409, "em_andamento")}, f"{ctx}: {erros(rs)}"  # a reserva da conta (mesma do `assinar`)
        assert {x[1][0]["termina_em"] for x in criados + repetidos} == {T0 + 7 * DIA}, ctx  # ninguém esticou o prazo
        assert contar(b, "SELECT COUNT(*) AS n FROM demos") == 1 and contar(b, "SELECT COUNT(*) AS n FROM demo_marcas") == 1, ctx
        assert historico(b, "ativou_demo") == 1, ctx
        sem_asaas(b, ctx)


def test_t05_mesmo_email_normalizado_em_contas_diferentes_exatamente_um_demo(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"gmail normalizado rodada {r} n={n}"
        b, caminho = fabrica()
        emails = VARIANTES_GMAIL[:n]
        for i, e in enumerate(emails):
            conta(b, f"u{i}", e)
        tarefas = [[("ativar_demo", {"uid": f"u{i}", "email": emails[i], "ip": f"10.{r}.1.{i}", "agora": T0})] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len([x for x in oks(rs) if x[1][1] is True]) == 1, f"{ctx}: {rs}"
        assert erros(rs) == [(409, "demo_indisponivel")] * (n - 1), f"{ctx}: {erros(rs)}"
        assert contar(b, "SELECT COUNT(*) AS n FROM demos") == 1 and contar(b, "SELECT COUNT(*) AS n FROM demo_marcas") == 1, ctx
        sem_asaas(b, ctx)


def test_t05_contas_e_variantes_misturadas_ainda_so_um_demo(piscina, fabrica):
    """Duas contas com o mesmo e-mail normalizado, cada uma ativada por DOIS processos ao mesmo tempo."""
    for r in range(RODADAS):
        ctx = f"misto rodada {r}"
        b, caminho = fabrica()
        conta(b, "ua", VARIANTES_GMAIL[0]), conta(b, "ub", VARIANTES_GMAIL[1])
        alvo = [("ua", VARIANTES_GMAIL[0]), ("ua", VARIANTES_GMAIL[0]), ("ub", VARIANTES_GMAIL[1]), ("ub", VARIANTES_GMAIL[1])]
        tarefas = [[("ativar_demo", {"uid": u, "email": e, "ip": f"10.{r}.2.{i}", "agora": T0})] for i, (u, e) in enumerate(alvo)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len([x for x in oks(rs) if x[1][1] is True]) == 1, f"{ctx}: {rs}"
        assert set(erros(rs)) <= {(409, "demo_indisponivel"), (409, "em_andamento")}, f"{ctx}: {erros(rs)}"
        assert contar(b, "SELECT COUNT(*) AS n FROM demos") == 1 and contar(b, "SELECT COUNT(*) AS n FROM demo_marcas") == 1, ctx
        sem_asaas(b, ctx)


def test_t05_controle_emails_diferentes_todos_vencem(piscina, fabrica):
    """Prova de que o bloqueio acima vem da marca e não de um defeito do harness: e-mails realmente diferentes ativam todos."""
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"controle rodada {r} n={n}"
        b, caminho = fabrica()
        for i in range(n):
            conta(b, f"u{i}", f"pessoa{i}@exemplo.com")
        tarefas = [[("ativar_demo", {"uid": f"u{i}", "email": f"pessoa{i}@exemplo.com", "ip": f"10.{r}.3.{i}", "agora": T0})] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len([x for x in oks(rs) if x[1][1] is True]) == n and not erros(rs), f"{ctx}: {rs}"
        assert contar(b, "SELECT COUNT(*) AS n FROM demos") == n and contar(b, "SELECT COUNT(*) AS n FROM demo_marcas") == n, ctx
        sem_asaas(b, ctx)


# =====================================================================================================================
# T-18 / rotação da credencial: uma viva por aparelho, a antiga morre, o reuso revoga uma vez só
# =====================================================================================================================
def test_t18_renovacao_concorrente_da_mesma_credencial_uma_so_vence(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"renovacao rodada {r} n={n}"
        b, caminho = fabrica()
        dar_plano(b)
        antigo, ap = emitir(b, agora=T0)
        tarefas = [[("renovar", {"token": antigo, "agora": T0 + 100})] for _ in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len(oks(rs)) == 1, f"{ctx}: {rs}"
        assert set(erros(rs)) <= {(409, "renovacao_em_andamento"), (401, "token_invalido")}, f"{ctx}: {erros(rs)}"
        novo = oks(rs)[0][1]["token"]
        assert contar(b, "SELECT COUNT(*) AS n FROM plugin_credenciais WHERE aparelho_id = ?", ap) == 2, ctx  # antiga + 1 nova
        invariantes(b, "u1", 2, ctx)
        assert b.um("SELECT motivo_revogacao FROM plugin_credenciais WHERE aparelho_id = ? AND revogada_em IS NOT NULL", ap)["motivo_revogacao"] == "rotacao"
        assert historico(b, "credencial_reutilizada") == 0, f"{ctx}: a corrida dentro da graça foi tratada como reuso"
        assert len(vivos(b)) == 1  # o aparelho segue conectado
        assert acesso_plugin.validar(b, novo, "claude", T0 + 101)["aparelho_id"] == ap
        with pytest.raises(Exception) as e:  # a antiga morreu (dentro da graça: 401 sem revogar o aparelho)
            acesso_plugin.validar(b, antigo, "claude", T0 + 102)
        assert getattr(e.value, "codigo", None) == "token_invalido" and len(vivos(b)) == 1, ctx


def _rotacionada(b: Banco) -> tuple[str, str, str, float]:
    """Conexão com a credencial antiga já rotacionada: devolve (antigo, novo, aparelho, instante_do_reuso fora da graça)."""
    dar_plano(b)
    antigo, ap = emitir(b, agora=T0)
    novo = acesso_plugin.renovar(b, antigo, T0 + 100)["token"]
    return antigo, novo, ap, T0 + 100 + GRACA + 10


def test_t18_reuso_concorrente_depois_da_graca_revoga_o_aparelho_e_registra_uma_vez(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"reuso rodada {r} n={n}"
        b, caminho = fabrica()
        antigo, novo, ap, tarde = _rotacionada(b)
        tarefas = [[("validar" if i % 2 == 0 else "renovar", {"token": antigo, "agora": tarde})] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert not oks(rs), f"{ctx}: a credencial reutilizada foi aceita: {rs}"
        assert erros(rs) == [(401, "token_invalido")] * n, f"{ctx}: {erros(rs)}"  # mesma resposta em toda tentativa
        a = b.um("SELECT liberado_em, motivo_liberacao FROM plugin_aparelhos WHERE id = ?", ap)
        assert a["motivo_liberacao"] == "reuso_de_credencial" and a["liberado_em"] == tarde, ctx
        assert contar(b, "SELECT COUNT(*) AS n FROM plugin_credenciais WHERE revogada_em IS NULL") == 0, f"{ctx}: sobrou credencial viva"
        assert historico(b, "credencial_reutilizada") == 1, f"{ctx}: o reuso foi registrado {historico(b, 'credencial_reutilizada')}x"
        assert contar(b, "SELECT COUNT(*) AS n FROM emails_saida WHERE tipo = 'credencial_reutilizada'") == 1, f"{ctx}: e-mail repetido"
        invariantes(b, "u1", 2, ctx)
        with pytest.raises(Exception) as e:  # a nova também morreu junto com o aparelho
            acesso_plugin.validar(b, novo, "claude", tarde + 1)
        assert getattr(e.value, "codigo", None) == "token_invalido", ctx


def test_t18_renovar_a_nova_contra_o_reuso_da_antiga_termina_com_o_aparelho_morto(piscina, fabrica):
    """Quem tem a credencial nova tenta rotacioná-la no mesmo instante em que a antiga é reutilizada. Qualquer ordem de chegada
    deve acabar igual: aparelho liberado, nenhuma credencial viva, um único registro de reuso."""
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"nova x antiga rodada {r} n={n}"
        b, caminho = fabrica()
        antigo, novo, ap, tarde = _rotacionada(b)
        tarefas = [[("renovar", {"token": novo, "agora": tarde})]] + [[("validar", {"token": antigo, "agora": tarde})] for _ in range(n - 1)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert all(x[0] == "erro" and x[1:] == (401, "token_invalido") for x in rs[1:]), f"{ctx}: {rs}"  # as reutilizações
        assert rs[0][0] == "ok" or rs[0][1:] == (401, "token_invalido"), f"{ctx}: {rs[0]}"
        assert b.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", ap)["liberado_em"] is not None, ctx
        assert contar(b, "SELECT COUNT(*) AS n FROM plugin_credenciais WHERE revogada_em IS NULL") == 0, f"{ctx}: credencial viva em aparelho morto"
        assert historico(b, "credencial_reutilizada") == 1, ctx
        invariantes(b, "u1", 2, ctx)


# =====================================================================================================================
# DN-04 / T-07: desconexão concorrente e limite de 3 em 30 dias
# =====================================================================================================================
def test_t07_desconexao_concorrente_do_mesmo_aparelho_so_uma_libera(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"desconexao rodada {r} n={n}"
        b, caminho = fabrica()
        dar_plano(b)
        _, a1 = emitir(b, agora=T0)
        _, a2 = emitir(b, agora=T0 + 1)
        tarefas = [[("liberar", {"uid": "u1", "aparelho": a1, "agora": T0 + 50})] for _ in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len(oks(rs)) == 1, f"{ctx}: {rs}"
        assert erros(rs) == [(404, "aparelho_inexistente")] * (n - 1), f"{ctx}: {erros(rs)}"
        assert contar(b, "SELECT COUNT(*) AS n FROM plugin_liberacoes") == 1, f"{ctx}: o limite foi gasto mais de uma vez"
        assert historico(b, "desconectou_aparelho") == 1, ctx
        assert [v["id"] for v in vivos(b)] == [a2], ctx  # o outro aparelho não foi tocado
        invariantes(b, "u1", 2, ctx)


@pytest.mark.parametrize("anteriores", [0, 1, 2])
def test_dn04_limite_de_tres_em_30_dias_nunca_passa_de_tres_liberacoes(piscina, fabrica, anteriores):
    cabem = min(2, 3 - anteriores)  # há 2 aparelhos para soltar; o limite deixa 3 - anteriores
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"limite 3 anteriores={anteriores} rodada {r} n={n}"
        b, caminho = fabrica()
        dar_plano(b)
        _, a1 = emitir(b, agora=T0)
        _, a2 = emitir(b, agora=T0 + 1)
        for k in range(anteriores):
            b.executar("INSERT INTO plugin_liberacoes (usuario_id, quando) VALUES ('u1', ?)", T0 + 5 + k)
        alvos = [a1, a2]
        tarefas = [[("liberar", {"uid": "u1", "aparelho": alvos[i % 2], "agora": T0 + 50})] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert len(oks(rs)) == cabem, f"{ctx}: {len(oks(rs))} liberações (cabem {cabem}): {rs}"
        assert set(erros(rs)) <= {(404, "aparelho_inexistente"), (429, "muitas_desconexoes")}, f"{ctx}: {erros(rs)}"
        total = contar(b, "SELECT COUNT(*) AS n FROM plugin_liberacoes WHERE quando > ?", T0 + 50 - 30 * DIA)
        assert total == anteriores + cabem <= 3, f"{ctx}: {total} liberações do cliente na janela"
        assert len(vivos(b)) == 2 - cabem, ctx
        invariantes(b, "u1", 2, ctx)


def test_dn04_ciclos_de_conectar_e_desconectar_em_paralelo_param_em_tres(piscina, fabrica):
    for r in range(RODADAS):
        n = NS[r % 3]; ctx = f"ciclos rodada {r} n={n}"
        b, caminho = fabrica()
        dar_plano(b)
        tarefas = [[("ciclo", {"uid": "u1", "agora": T0 + 10 * i, "vezes": 6})] for i in range(n)]
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        assert all(x[0] == "ok" for x in rs), f"{ctx}: {rs}"
        assert all(not x[1]["exc"] for x in rs), f"{ctx}: {rs}"
        liberados = sum(x[1]["liberados"] for x in rs)
        na_janela = contar(b, "SELECT COUNT(*) AS n FROM plugin_liberacoes")
        assert liberados == na_janela == 3, f"{ctx}: {liberados} liberadas, {na_janela} no banco (o limite é 3)"
        assert historico(b, "desconectou_aparelho") == 3, ctx
        assert contar(b, "SELECT COUNT(*) AS n FROM plugin_aparelhos WHERE motivo_liberacao = 'cliente'") == 3, ctx
        invariantes(b, "u1", 2, ctx)


# =====================================================================================================================
# liberar_parados e limpar x emissões: nunca apagam nem liberam aparelho vivo
# =====================================================================================================================
def test_parados_e_limpeza_concorrentes_com_emissoes_nao_apagam_aparelho_vivo(piscina, fabrica):
    agora = T0 + 100 * DIA
    for r in range(RODADAS):
        ctx = f"parados/limpeza rodada {r}"
        b, caminho = fabrica()
        dar_plano(b)
        _, velho = emitir(b, agora=T0)  # liberado há mais de 90 dias: a limpeza apaga
        acesso_plugin.liberar_aparelho(b, Ator.cliente("u1"), "u1", velho, T0 + 1)
        _, parado = emitir(b, agora=T0 + 2)  # sem uso há mais de 30 dias: a rotina libera
        tok_f, vivo = emitir(b, agora=agora - DIA)  # conectado ontem: NUNCA pode ser tocado
        base = [
            [("emitir", {"uid": "u1", "agora": agora})],
            [("liberar_parados", {"agora": agora})],
            [("limpar", {"agora": agora})],
            [("liberar_parados", {"agora": agora}), ("limpar", {"agora": agora}), ("emitir", {"uid": "u1", "agora": agora + 1})],
        ]
        giro = r % TAMANHO
        tarefas = base[giro:] + base[:giro]  # muda quem chega primeiro
        rs = achatar(piscina.rodada(caminho, tarefas))
        sem_excecao(rs, ctx)
        emitidos = [x[1] for x in oks(rs) if isinstance(x[1], tuple)]
        assert len(emitidos) <= 1, f"{ctx}: {len(emitidos)} emissões venceram, mas só havia 1 vaga a abrir"
        assert set(erros(rs)) <= {(409, "limite_de_aparelhos")}, f"{ctx}: {erros(rs)}"
        # o aparelho vivo e a credencial dele estão intactos
        assert b.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", vivo)["liberado_em"] is None, f"{ctx}: o vivo foi liberado"
        assert b.um("SELECT revogada_em FROM plugin_credenciais WHERE aparelho_id = ?", vivo)["revogada_em"] is None, ctx
        # toda emissão que venceu continua lá, viva, com credencial
        for _tok, ap in emitidos:
            assert b.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", ap)["liberado_em"] is None, f"{ctx}: emissão apagada/liberada"
            assert b.um("SELECT revogada_em FROM plugin_credenciais WHERE aparelho_id = ?", ap)["revogada_em"] is None, ctx
        # a rotina fez o trabalho dela, uma vez só
        a = b.um("SELECT liberado_em, motivo_liberacao FROM plugin_aparelhos WHERE id = ?", parado)
        assert a["motivo_liberacao"] == "parado" and a["liberado_em"] == agora, f"{ctx}: {a}"
        assert historico(b, "aparelho_liberado_por_inatividade") == 1, ctx
        assert contar(b, "SELECT COUNT(*) AS n FROM emails_saida WHERE tipo = 'aparelho_parado'") == 1, ctx
        assert b.um("SELECT 1 FROM plugin_aparelhos WHERE id = ?", velho) is None, f"{ctx}: a limpeza não apagou o liberado antigo"
        invariantes(b, "u1", 2, ctx)
        assert acesso_plugin.validar(b, tok_f, "claude", agora)["aparelho_id"] == vivo  # e ele ainda valida


# =====================================================================================================================
# Desempenho (não bloqueante): 1.000 validações seguidas pela rota, no TestClient
# =====================================================================================================================
def _raiz_ares() -> Path | None:
    for p in Path(__file__).resolve().parents:
        if (p / ".claude" / "scripts" / "run-tests.py").exists():
            return p
    return None


@pytest.mark.desempenho
def test_desempenho_mil_validacoes_seguidas_na_rota(api, monkeypatch):
    from tests.test_contrato_plan009 import CAB  # o cabeçalho do servidor MCP (segredo fictício)

    http, _store, banco = api
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", SEGREDO)
    dar_plano(banco)
    token, _ap = emitir(banco, agora=time.time())
    N, tempos = 1000, []
    inicio = time.perf_counter()
    for _ in range(N):
        t = time.perf_counter()
        resp = http.post("/plugin/acesso", json={"token": token, "ia": "claude"}, headers=CAB)
        tempos.append((time.perf_counter() - t) * 1000)
        assert resp.status_code == 200, resp.text  # só o funcional bloqueia; o tempo não
    total = time.perf_counter() - inicio
    ordenados = sorted(tempos)
    resumo = {
        "validacoes": N,
        "media_ms": round(statistics.fmean(tempos), 3),
        "mediana_ms": round(statistics.median(tempos), 3),
        "p95_ms": round(ordenados[int(N * 0.95) - 1], 3),
        "maximo_ms": round(ordenados[-1], 3),
        "total_s": round(total, 3),
        "rota": "POST /plugin/acesso (TestClient, SQLite em arquivo temporário, plano bronze)",
        "bloqueante": False,
    }
    print(f"\n[desempenho] {N} validações: média {resumo['media_ms']} ms, p95 {resumo['p95_ms']} ms, total {resumo['total_s']} s")
    raiz = _raiz_ares()
    if raiz is not None:
        pasta = raiz / "audit" / "evidence" / "pytest" / f"{datetime.now():%Y%m%d-%H%M%S}-plan009-desempenho"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "resultado.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
        (pasta / "resultado.txt").write_text(
            f"PLAN-009 desempenho: {N} validações seguidas em POST /plugin/acesso\n"
            f"media_ms={resumo['media_ms']} mediana_ms={resumo['mediana_ms']} p95_ms={resumo['p95_ms']} "
            f"maximo_ms={resumo['maximo_ms']} total_s={resumo['total_s']}\n",
            encoding="utf-8",
        )
        print(f"[desempenho] evidência: {pasta}")
