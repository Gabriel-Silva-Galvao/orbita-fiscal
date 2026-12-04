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


# =====================================================================================================================
# PLAN-010 / F1-T8: corridas de identidade (login e reautenticação da equipe). Verificam código que JÁ existe (F1-T4).
#
# Mapa critério (PLAN-010 §9, "Corridas de identidade") -> teste:
# - "4 processos errando: no máximo 5 tentativas antes do bloqueio":
#     test_f1t8_quatro_processos_errando_no_maximo_5_tentativas_e_um_bloqueio
#     test_f1t8_limite_por_ip_de_20_vale_entre_processos
# - "mesmo TOTP em 2 processos: 1 sessão":
#     test_f1t8_mesmo_totp_em_varios_processos_cria_uma_sessao
#     test_f1t8_reautenticacao_simultanea_com_a_mesma_sessao_gera_uma_sessao_nova
# - "mesmo código de recuperação: 1 uso":
#     test_f1t8_mesmo_codigo_de_recuperacao_em_varios_processos_vale_uma_vez
# - Controles negativos (sem o `rowcount` o defeito aparece, logo os testes acima podem falhar):
#     test_f1t8_controle_sem_rowcount_o_mesmo_totp_cria_varias_sessoes
#     test_f1t8_controle_sem_rowcount_o_mesmo_codigo_de_recuperacao_vale_varias_vezes
# Dados: equipe fictícia @orbita.test (fixture EquipeSemeada); chave TOTP = CHAVE_TOTP_TESTE; relógio fixo `AGORA_ID`.
# =====================================================================================================================
AGORA_ID = 1_900_000_000.0
IP_ID = "198.51.100.7"


def _equipe(tmp_path, nome: str):
    from tests.conftest import EquipeSemeada

    return EquipeSemeada(Banco(str(tmp_path / nome)))


def _caminho(eq) -> str:
    return eq.banco.con.execute("PRAGMA database_list").fetchone()[2]


def _correr_id(eq, operacao: str, kws: list[dict]) -> list[dict]:
    """Roda `operacao` em um processo por item de `kws` e devolve `{"itens": [...], "livres": n}` de cada um. Qualquer
    exceção que não seja `ErroDeNegocio` (ex.: `database is locked`) derruba o teste."""
    rs = correr(_caminho(eq), operacao, kws)
    excecoes = [x for x in rs if x[0] == "exc"]
    assert not excecoes, f"{operacao}: exceção inesperada em {len(excecoes)} processos: {excecoes}"
    return [x[1] for x in rs]


def _itens(rs: list[dict]) -> list[tuple]:
    return [i for r in rs for i in r["itens"]]


def _chave_conta(membro: str, area: str) -> str:
    # ARES-SEC-046 (decisão do dono, 03/12/2026): o bloqueio vale por conta + área + REDE de origem. Chave =
    # `sha(conta:<id>:<área>)/sha(rede:<rede>)`; todos os processos deste teste vêm do mesmo IP (IP_ID, rede /24 abaixo).
    import hashlib

    def sha(t: str) -> str:
        return hashlib.sha256(t.encode()).hexdigest()

    return sha(f"conta:{membro}:{area}") + "/" + sha("rede:v4:198.51.100.0/24")


def _n(eq, sql: str, *args) -> int:
    return eq.banco.um(sql, *args)["n"]


def _chamada(eq, id_: str, **extra) -> dict:
    base = dict(email=eq.email(id_), senha=eq.senha, area="suporte", ip=IP_ID, agora=AGORA_ID)
    base.update(extra)
    return base


def test_f1t8_quatro_processos_errando_no_maximo_5_tentativas_e_um_bloqueio(tmp_path):
    n, vezes = 4, 3  # 12 tentativas erradas, limite 5
    for r in range(RODADAS):
        ctx = f"rodada {r}"
        eq = _equipe(tmp_path, f"lockout_{r}.db")
        chave = _chave_conta("s1", "suporte")
        kw = {"chamadas": [_chamada(eq, "s1", senha="Senha-Errada-0000", codigo="000000")] * vezes}
        rs = _correr_id(eq, "entrar", [kw] * n)
        itens = _itens(rs)
        assert len(itens) == n * vezes
        # Todas falham com o MESMO erro genérico (nada revela o bloqueio); o IP (12 < 20) não chega ao 429.
        assert set(itens) == {("erro", 401, "credenciais_invalidas")}, f"{ctx}: {sorted(set(itens))}"
        # No máximo 5 tentativas da conta foram reservadas antes do bloqueio (a 5ª fecha o bloqueio; as outras 7 já nascem barradas).
        assert sum(x["livres"] for x in rs) <= 5, f"{ctx}: reservas da conta {[x['livres'] for x in rs]}"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'", chave) <= 5
        # Exatamente um bloqueio (da conta/área), uma auditoria e um aviso ao único Admin.
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_bloqueios") == 1, f"{ctx}: bloqueios"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_bloqueios WHERE chave_hash = ?", chave) == 1
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'bloqueou_conta'") == 1, f"{ctx}: auditoria"
        assert _n(eq, "SELECT COUNT(*) AS n FROM emails_saida WHERE tipo = 'equipe_bloqueio'") == 1, f"{ctx}: avisos"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_sessoes") == 0
        # Depois do bloqueio nem as credenciais certas entram.
        with pytest.raises(Exception) as e:
            from app.servicos import identidade_equipe as ide

            ide.entrar(eq.banco, email=eq.email("s1"), senha=eq.senha, codigo=eq.codigo("s1", AGORA_ID + 31), area="suporte",
                       ip=IP_ID, aparelho="x", agora=AGORA_ID + 31)
        assert getattr(e.value, "codigo", None) == "credenciais_invalidas"
        assert registro.conferir_auditoria(eq.banco) is None
        eq.banco.con.close()


def test_f1t8_limite_por_ip_de_20_vale_entre_processos(tmp_path):
    n, vezes = 4, 8  # 32 tentativas do MESMO IP, cada uma com um e-mail inexistente diferente (a conta não limita)
    for r in range(RODADAS):
        ctx = f"rodada {r}"
        eq = _equipe(tmp_path, f"ip_{r}.db")
        kws = [
            {"chamadas": [_chamada(eq, "s1", email=f"ninguem-{i}-{k}-{r}@orbita.test", senha="Senha-Errada-0000", codigo="000000")
                          for k in range(vezes)]}
            for i in range(n)
        ]
        itens = _itens(_correr_id(eq, "entrar", kws))
        assert len(itens) == n * vezes
        passaram = [i for i in itens if i == ("erro", 401, "credenciais_invalidas")]
        limitadas = [i for i in itens if i == ("erro", 429, "muitas_tentativas")]
        assert len(passaram) == 20 and len(limitadas) == 12, f"{ctx}: 401={len(passaram)} 429={len(limitadas)} outros={set(itens)}"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_tentativas WHERE tipo = 'ip'") == 20, f"{ctx}: tentativas do IP"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_sessoes") == 0
        eq.banco.con.close()


@pytest.mark.parametrize("n", [2, 3, 4])
def test_f1t8_mesmo_totp_em_varios_processos_cria_uma_sessao(tmp_path, n):
    for r in range(RODADAS):
        ctx = f"n={n} rodada {r}"
        eq = _equipe(tmp_path, f"totp_{n}_{r}.db")
        codigo = eq.codigo("s1", AGORA_ID)
        kw = {"atraso": 0.5, "chamadas": [_chamada(eq, "s1", codigo=codigo)]}
        itens = _itens(_correr_id(eq, "entrar", [kw] * n))
        oks = [i for i in itens if i[0] == "ok"]
        falhas = [i for i in itens if i[0] != "ok"]
        assert len(oks) == 1, f"{ctx}: sessões criadas {len(oks)}: {itens}"
        assert falhas == [("erro", 401, "credenciais_invalidas")] * (n - 1), f"{ctx}: {falhas}"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_sessoes") == 1, f"{ctx}: linhas em equipe_sessoes"
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'entrou'") == 1
        passo = eq.banco.um("SELECT ultimo_passo AS p FROM equipe_fator WHERE equipe_id = 's1'")["p"]
        assert passo == int(AGORA_ID // 30), f"{ctx}: ultimo_passo {passo}"  # avançou uma vez, para o passo do código
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_fator WHERE ultimo_passo = 0") == 2  # a1 e f1 intocados
        eq.banco.con.close()


@pytest.mark.parametrize("n", [2, 3, 4])
def test_f1t8_mesmo_codigo_de_recuperacao_em_varios_processos_vale_uma_vez(tmp_path, n):
    for r in range(RODADAS):
        ctx = f"n={n} rodada {r}"
        eq = _equipe(tmp_path, f"rec_{n}_{r}.db")
        codigo = eq.recuperacao["s1"][0]
        kw = {"chamadas": [_chamada(eq, "s1", recuperacao=codigo)]}
        itens = _itens(_correr_id(eq, "entrar", [kw] * n))
        assert len([i for i in itens if i[0] == "ok"]) == 1, f"{ctx}: {itens}"
        assert [i for i in itens if i[0] != "ok"] == [("erro", 401, "credenciais_invalidas")] * (n - 1), f"{ctx}: {itens}"
        usados = eq.banco.todos("SELECT usado_em FROM equipe_recuperacao WHERE equipe_id = 's1' AND usado_em IS NOT NULL")
        assert [u["usado_em"] for u in usados] == [AGORA_ID], f"{ctx}: usado_em {usados}"  # queimado uma vez só
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_sessoes") == 1
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'usou_recuperacao'") == 1
        assert _n(eq, "SELECT COUNT(*) AS n FROM emails_saida WHERE tipo = 'equipe_recuperacao'") == 1  # 1 Admin, 1 aviso
        eq.banco.con.close()


def test_f1t8_reautenticacao_simultanea_com_a_mesma_sessao_gera_uma_sessao_nova(tmp_path):
    from app.servicos import identidade_equipe as ide
    from app.config import CHAVE_TOTP_TESTE, Settings

    n = 3
    for r in range(RODADAS):
        ctx = f"rodada {r}"
        eq = _equipe(tmp_path, f"reauth_{r}.db")
        cfg = Settings(_env_file=None, orbita_env="development", equipe_chave_totp=CHAVE_TOTP_TESTE)
        original = ide.get_settings
        ide.get_settings = lambda: cfg
        try:
            antigo = ide.entrar(eq.banco, email=eq.email("s1"), senha=eq.senha, codigo=eq.codigo("s1", AGORA_ID), area="suporte",
                                ip=IP_ID, aparelho="x", agora=AGORA_ID).token
        finally:
            ide.get_settings = original
        depois = AGORA_ID + 60  # passo novo (o do login já foi gasto)
        kw = {"atraso": 0.5, "chamadas": [dict(token=antigo, senha=eq.senha, codigo=eq.codigo("s1", depois), ip=IP_ID, agora=depois)]}
        itens = _itens(_correr_id(eq, "reautenticar", [kw] * n))
        oks = [i for i in itens if i[0] == "ok"]
        assert len(oks) == 1, f"{ctx}: {itens}"
        assert all(i[0] == "erro" and i[1] == 401 for i in itens if i[0] != "ok"), f"{ctx}: {itens}"
        linhas = eq.banco.todos("SELECT token_hash FROM equipe_sessoes")
        assert [l["token_hash"] for l in linhas] == [ide.hash_token(oks[0][1])], f"{ctx}: só a sessão nova deve existir"
        assert eq.banco.um("SELECT 1 FROM equipe_sessoes WHERE token_hash = ?", ide.hash_token(antigo)) is None
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'reautenticou'") == 1
        eq.banco.con.close()


def test_ares_sec_047_tentativas_em_voo_de_varias_redes_um_bloqueio_so(tmp_path):
    """ARES-SEC-047: 15 tentativas com a senha certa e o código errado, de 15 redes, em 5 processos (mais do que o limite, 10), e
    DUAS com senha e código certos de outras redes, já em voo (reservadas antes do bloqueio) e que só finalizam depois dele.
    Esperado: um único bloqueio da conta+área, uma auditoria, um e-mail, nenhuma linha sobrando no contador (nada contado depois
    do bloqueio) e NENHUMA sessão: o acerto em voo é recusado pela reconferência dentro da transação da fase 3."""
    import hashlib

    def sha(t: str) -> str:
        return hashlib.sha256(t.encode()).hexdigest()

    for r in range(RODADAS):
        ctx = f"rodada {r}"
        eq = _equipe(tmp_path, f"fator_{r}.db")
        fator = sha("conta:s1:suporte") + "/" + sha("fator")
        validos = {eq.codigo("s1", AGORA_ID + d) for d in (-30, 0, 30)}
        errado = next(c for c in (f"{n:06d}" for n in range(111111, 999999, 111111)) if c not in validos)
        errados = [{"atraso": 0.2, "chamadas": [_chamada(eq, "s1", codigo=errado, ip=f"203.0.{p * 3 + k + 1}.7") for k in range(3)]}
                   for p in range(5)]
        certos = []
        for j in range(2):  # dormem 4 s depois de ler o fator: finalizam bem depois do 10º erro
            t = AGORA_ID + 31 * (j + 1)
            certos.append({"atraso": 4.0, "chamadas": [_chamada(eq, "s1", codigo=eq.codigo("s1", t), agora=t, ip=f"198.51.{101 + j}.7")]})
        itens = _itens(_correr_id(eq, "entrar", errados + certos))
        assert len(itens) == 17, f"{ctx}: {len(itens)}"
        assert set(itens) == {("erro", 401, "credenciais_invalidas")}, f"{ctx}: {sorted(set(itens))}"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_sessoes") == 0, f"{ctx}: sessões"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_bloqueios WHERE chave_hash = ?", fator) == 1, f"{ctx}: bloqueios do fator"
        assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ?", fator) == 0, f"{ctx}: contador depois do bloqueio"
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'bloqueou_conta_fator'") == 1, f"{ctx}: auditoria"
        assert _n(eq, "SELECT COUNT(*) AS n FROM emails_saida WHERE tipo = 'equipe_bloqueio_fator'") == 1, f"{ctx}: avisos"
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'bloqueou_conta'") == 0  # nenhuma rede chegou a 5
        assert _n(eq, "SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'entrou'") == 0
        # depois do bloqueio, de uma rede nova e com tudo certo: o mesmo 401
        from app.servicos import identidade_equipe as ide

        with pytest.raises(Exception) as e:
            ide.entrar(eq.banco, email=eq.email("s1"), senha=eq.senha, codigo=eq.codigo("s1", AGORA_ID + 93), area="suporte",
                       ip="192.0.2.50", aparelho="x", agora=AGORA_ID + 93)
        assert getattr(e.value, "codigo", None) == "credenciais_invalidas", f"{ctx}: {e.value!r}"
        assert registro.conferir_auditoria(eq.banco) is None
        eq.banco.con.close()


# --- controles negativos: sem o `rowcount` o defeito aparece (a corrida e o gancho são reais) -----------------------------
def test_f1t8_controle_sem_rowcount_o_mesmo_totp_cria_varias_sessoes(tmp_path):
    eq = _equipe(tmp_path, "ctrl_totp.db")
    kw = {"atraso": 0.5, "sem_rowcount": True, "chamadas": [_chamada(eq, "s1", codigo=eq.codigo("s1", AGORA_ID))]}
    itens = _itens(_correr_id(eq, "entrar", [kw] * 3))
    assert len([i for i in itens if i[0] == "ok"]) > 1, f"o harness não produziu a corrida do TOTP: {itens}"
    assert _n(eq, "SELECT COUNT(*) AS n FROM equipe_sessoes") > 1
    eq.banco.con.close()


def test_f1t8_controle_sem_rowcount_o_mesmo_codigo_de_recuperacao_vale_varias_vezes(tmp_path):
    eq = _equipe(tmp_path, "ctrl_rec.db")
    kw = {"sem_rowcount": True, "chamadas": [_chamada(eq, "s1", recuperacao=eq.recuperacao["s1"][0])]}
    itens = _itens(_correr_id(eq, "entrar", [kw] * 3))
    assert len([i for i in itens if i[0] == "ok"]) > 1, f"o harness não produziu a corrida do código: {itens}"
    eq.banco.con.close()
