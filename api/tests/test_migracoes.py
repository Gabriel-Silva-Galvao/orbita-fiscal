"""Migrações numeradas e modo WAL (preparação para suporte e admin, passo 1)."""
from __future__ import annotations

import sqlite3

import pytest

from app import migracoes
from app.db import Banco

TABELAS = {
    "usuarios", "desafios", "sessoes", "preferencias", "assinantes", "assinaturas", "operacoes_cobranca",
    "eventos_webhook", "reembolso_feedback", "plugin_conexoes", "plugin_uso_ia", "plugin_downloads_feitos",
    "downloads", "alertas", "migracoes", "historico_conta", "auditoria",
}


def tabelas(con) -> set[str]:
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_banco_novo_recebe_o_esquema_inteiro(tmp_path):
    con = Banco(str(tmp_path / "novo.db")).con
    assert migracoes.aplicar(con) == [n for n, _, _ in migracoes.MIGRACOES]
    assert TABELAS <= tabelas(con)
    assert migracoes.versao_atual(con) == migracoes.MIGRACOES[-1][0]
    assert migracoes.aplicar(con) == []  # rodar de novo não faz nada


def test_banco_antigo_ganha_as_colunas_sem_perder_dados(tmp_path):
    caminho = str(tmp_path / "antigo.db")
    velho = sqlite3.connect(caminho)
    # Como as tabelas eram antes dos itens 1, 7d e 9: sem as colunas novas.
    velho.executescript(
        """
        CREATE TABLE usuarios (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, nome TEXT NOT NULL, senha_hash TEXT NOT NULL,
                               criado_em TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE sessoes (token_hash TEXT PRIMARY KEY, usuario_id TEXT NOT NULL, expira REAL NOT NULL);
        CREATE TABLE assinantes (usuario_id TEXT PRIMARY KEY, email TEXT NOT NULL, nome TEXT NOT NULL, cpf_cnpj TEXT NOT NULL,
                                 customer_id TEXT NOT NULL);
        CREATE TABLE assinaturas (usuario_id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL UNIQUE, plano TEXT NOT NULL,
                                  forma TEXT NOT NULL, status_acesso TEXT NOT NULL, primeira_paga_em TEXT,
                                  atualizado_em TEXT NOT NULL DEFAULT (datetime('now')));
        INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'ana@exemplo.test', 'Ana', 'h');
        INSERT INTO sessoes VALUES ('t1', 'u1', 9999999999);
        INSERT INTO assinantes VALUES ('u1', 'ana@exemplo.test', 'Ana', '52998224725', 'cus_1');
        INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso) VALUES ('u1', 'sub_1', 'prata', 'pix', 'ativo');
        """
    )
    velho.close()
    con = Banco(caminho).con
    assert migracoes.aplicar(con) == [n for n, _, _ in migracoes.MIGRACOES]
    assert {"criada_em", "cancelada_em", "reembolso_em"} <= migracoes._colunas(con, "assinaturas")
    assert {"id", "ultimo_uso", "aparelho"} <= migracoes._colunas(con, "sessoes")
    assert "endereco" in migracoes._colunas(con, "assinantes")
    assert con.execute("SELECT plano FROM assinaturas WHERE usuario_id = 'u1'").fetchone()[0] == "prata"
    assert con.execute("SELECT id FROM sessoes WHERE token_hash = 't1'").fetchone()[0]  # sessão antiga ganhou id


def test_migracao_que_falha_nao_deixa_nada_pela_metade(tmp_path, monkeypatch):
    con = Banco(str(tmp_path / "falha.db")).con
    migracoes.aplicar(con)
    antes = migracoes.versao_atual(con)
    ruim = "CREATE TABLE parcial (x INTEGER); INSERT INTO tabela_que_nao_existe VALUES (1)"
    monkeypatch.setattr(migracoes, "MIGRACOES", [*migracoes.MIGRACOES, (antes + 1, "Quebrada de propósito", ruim)])
    with pytest.raises(sqlite3.OperationalError):
        migracoes.aplicar(con)
    assert "parcial" not in tabelas(con)
    assert migracoes.versao_atual(con) == antes


def test_versao_aplicada_por_outro_processo_depois_da_leitura_inicial_e_pulada(tmp_path, monkeypatch):
    """RF-01: outro processo aplica a versão V entre a leitura inicial de `migracoes` e o passo de V. `aplicar` relê
    dentro da transação, pula V sem erro e só devolve o que ele mesmo aplicou."""
    caminho = str(tmp_path / "corrida.db")
    con = Banco(caminho).con
    migracoes.aplicar(con)
    base = migracoes.versao_atual(con)
    v, w = base + 1, base + 2
    todas = [*migracoes.MIGRACOES,
             (v, "Aplicada pelo outro", "CREATE TABLE da_corrida (x INTEGER)"),
             (w, "Aplicada por este", "CREATE TABLE so_deste (x INTEGER)")]

    class ListaComOutroProcesso(list):
        disparou = False

        def __iter__(self):  # primeira iteração acontece depois de `feitas` ter sido lido
            if not ListaComOutroProcesso.disparou:
                ListaComOutroProcesso.disparou = True
                outro = sqlite3.connect(caminho)
                outro.execute("CREATE TABLE da_corrida (x INTEGER)")
                outro.execute("INSERT INTO migracoes (versao, descricao) VALUES (?, 'Aplicada pelo outro')", (v,))
                outro.commit()
                outro.close()
            return super().__iter__()

    monkeypatch.setattr(migracoes, "MIGRACOES", ListaComOutroProcesso(todas))
    assert migracoes.aplicar(con) == [w]
    assert not con.in_transaction
    assert [r[0] for r in con.execute("SELECT versao FROM migracoes WHERE versao > ? ORDER BY versao", (base,))] == [v, w]
    assert {"da_corrida", "so_deste"} <= tabelas(con)


def test_numeros_repetidos_sao_recusados(tmp_path, monkeypatch):
    con = Banco(str(tmp_path / "rep.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [*migracoes.MIGRACOES, (1, "Repetida", "SELECT 1")])
    with pytest.raises(AssertionError):
        migracoes.aplicar(con)


def test_banco_em_wal_e_com_espera(tmp_path):
    con = Banco(str(tmp_path / "wal.db")).con
    assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert con.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_a_api_sobe_com_o_banco_migrado(api):
    _, _, banco = api
    assert migracoes.versao_atual(banco.con) == migracoes.MIGRACOES[-1][0]


def test_migracao_7_preserva_dados(tmp_path, monkeypatch):
    """PLAN-002 / T7: banco já na versão 6, com assinatura e pedido de reembolso, recebe a 7 sem perder nada."""
    completas = list(migracoes.MIGRACOES)
    con = Banco(str(tmp_path / "v6.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 6])
    assert migracoes.aplicar(con) == [1, 2, 3, 4, 5, 6]
    assert not {"assinaturas_anteriores"} & tabelas(con)
    con.executescript(
        """
        INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'ana@exemplo.test', 'Ana', 'h');
        INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES ('u1', 'ana@exemplo.test', 'Ana', '52998224725', 'cus_1');
        INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, primeira_paga_em, reembolso_em)
            VALUES ('u1', 'sub_1', 'prata', 'cartao', 'reembolsado', '2026-11-20', '2026-11-22');
        INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, decidido_em, decidido_por_tipo, decidido_por_id)
            VALUES ('u1', 'aprovado', 'ativo', '2026-11-22', '2026-11-22', 'sistema', 'aprovado por prazo');
        """
    )
    con.commit()
    antes_assinaturas = con.execute("SELECT * FROM assinaturas").fetchall()
    antes_colunas = migracoes._colunas(con, "pedidos_reembolso")

    # Ajuste do PLAN-005 / C2: este teste é sobre a 7; com a 8 publicada, `completas` passa a ter a 8 também.
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 7])
    assert migracoes.aplicar(con) == [7]
    assert migracoes.versao_atual(con) == 7

    assert "assinaturas_anteriores" in tabelas(con)
    assert {"usuario_id", "subscription_id", "plano", "forma", "status_acesso", "criada_em", "primeira_paga_em",
            "cancelada_em", "acesso_ate", "reembolso_em", "final_cartao", "arquivada_em"} <= migracoes._colunas(con, "assinaturas_anteriores")
    assert con.execute("SELECT COUNT(*) FROM assinaturas_anteriores").fetchone()[0] == 0
    # aditiva: nada que existia mudou, só ganhou duas colunas
    assert migracoes._colunas(con, "pedidos_reembolso") == antes_colunas | {"subscription_id", "origem"}
    assert con.execute("SELECT * FROM assinaturas").fetchall() == antes_assinaturas
    pedido = con.execute("SELECT situacao, decidido_por_id, subscription_id, origem FROM pedidos_reembolso").fetchone()
    assert tuple(pedido) == ("aprovado", "aprovado por prazo", None, "cliente")  # pedidos antigos viram origem 'cliente'
    assert migracoes.aplicar(con) == []


def test_migracao_8_preserva_dados(tmp_path, monkeypatch):
    """PLAN-005 / C2 (SEC-021): banco já na versão 7, com pedidos de reembolso, recebe a 8 sem perder nada. A 8 só
    acrescenta `revisao_manual` (0 nos pedidos antigos) e não grava cópia do CPF em lugar nenhum."""
    completas = list(migracoes.MIGRACOES)
    con = Banco(str(tmp_path / "v7.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 7])
    assert migracoes.aplicar(con) == [1, 2, 3, 4, 5, 6, 7]
    assert "revisao_manual" not in migracoes._colunas(con, "pedidos_reembolso")
    con.executescript(
        """
        INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'ana@exemplo.test', 'Ana', 'h');
        INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES ('u1', 'ana@exemplo.test', 'Ana', '52998224725', 'cus_1');
        INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, primeira_paga_em, reembolso_em)
            VALUES ('u1', 'sub_1', 'prata', 'cartao', 'reembolsado', '2026-11-20', '2026-11-22');
        INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, decidido_em, decidido_por_tipo, decidido_por_id, subscription_id, origem)
            VALUES ('u1', 'aprovado', 'ativo', '2026-11-22', '2026-11-22', 'sistema', 'aprovado por prazo', 'sub_1', 'cliente');
        INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, subscription_id, origem)
            VALUES ('u1', 'em_analise', 'ativo', '2026-12-03', 'sub_2', 'cliente');
        """
    )
    con.commit()
    antes_pedidos = con.execute("SELECT * FROM pedidos_reembolso ORDER BY id").fetchall()
    antes_assinaturas = con.execute("SELECT * FROM assinaturas").fetchall()
    antes_assinantes = con.execute("SELECT * FROM assinantes").fetchall()
    antes_colunas = migracoes._colunas(con, "pedidos_reembolso")
    antes_tabelas = tabelas(con)

    # Ajuste do PLAN-009 / B2: este teste é sobre a 8; com a 9 e a 10 publicadas, `completas` as teria também.
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 8])
    assert migracoes.aplicar(con) == [8]
    assert migracoes.versao_atual(con) == 8

    # aditiva: uma coluna nova em pedidos_reembolso, nenhuma tabela nova, nada que existia mudou
    assert migracoes._colunas(con, "pedidos_reembolso") == antes_colunas | {"revisao_manual"}
    assert tabelas(con) == antes_tabelas
    por_nome = lambda r: {k: r[k] for k in r.keys() if k != "revisao_manual"}  # noqa: E731
    depois = con.execute("SELECT * FROM pedidos_reembolso ORDER BY id").fetchall()
    assert [tuple(por_nome(r).values()) for r in depois] == [tuple(r) for r in antes_pedidos]
    assert [r["revisao_manual"] for r in depois] == [0, 0]  # pedidos antigos ficam 0
    assert con.execute("SELECT * FROM assinaturas").fetchall() == antes_assinaturas
    assert con.execute("SELECT * FROM assinantes").fetchall() == antes_assinantes  # o CPF não foi copiado nem alterado
    info = {r[1]: r for r in con.execute("PRAGMA table_info(pedidos_reembolso)")}["revisao_manual"]
    assert info[2] == "INTEGER" and info[3] == 1 and info[4] == "0"  # tipo, NOT NULL, DEFAULT 0
    assert migracoes.aplicar(con) == []


def test_as_migracoes_publicadas_nao_foram_alteradas():
    """Nunca editar uma migração publicada: as de 1 a 6 mantêm a descrição e o número; a 7 é a nova."""
    assert [(n, d) for n, d, _ in migracoes.MIGRACOES][:6] == [
        (1, "Esquema inicial de 27/11/2026"),
        (2, "Situação da conta e última atividade (passo 3 da preparação)"),
        (3, "Histórico da conta e auditoria só de inserção (passo 4 da preparação)"),
        (4, "Fila de e-mail e rotinas agendadas (passo 5 da preparação)"),
        (5, "Reembolso como pedido aprovado pela equipe (passo 6 da preparação)"),
        (6, "Equipe e sessões por área (passo 7 da preparação; o login vem depois)"),
    ]
    assert migracoes.MIGRACOES[6][0] == 7


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-009 / B2: migrações 9 (Plano Demo) e 10 (conexões do plugin e credenciais por plano) e a reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
TABELAS_V9 = {"demos", "demo_marcas"}
TABELAS_V10 = {"plugin_aparelhos", "plugin_credenciais", "plugin_liberacoes"}
TABELAS_V11 = {"equipe_fator", "equipe_recuperacao", "equipe_convites", "equipe_tentativas", "equipe_bloqueios"}
INDICES_V11 = {"equipe_recuperacao_vivos", "equipe_convites_um_vivo", "equipe_tentativas_janela"}
INDICES_NOVOS = {
    "demos_abertos", "plugin_aparelhos_vaga_viva", "plugin_aparelhos_usuario", "plugin_credenciais_uma_viva",
    "plugin_credenciais_usuario", "plugin_liberacoes_janela",
}
COLUNAS_PROIBIDAS = {"ip", "user_agent", "ua", "useragent", "ip_address", "endereco_ip"}


def esquema(con) -> set[tuple]:
    """Foto do esquema (tipo, nome, tabela, SQL) sem as tabelas internas do SQLite."""
    return {tuple(r) for r in con.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def dados(con, tabela: str) -> list[tuple]:
    return [tuple(r) for r in con.execute(f"SELECT * FROM {tabela} ORDER BY 1, 2")]


SEMEAR_V8 = """
    INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'ana@exemplo.com', 'Ana', 'h');
    INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u2', 'bia@exemplo.com', 'Bia', 'h');
    INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES ('u1', 'ana@exemplo.com', 'Ana', '52998224725', 'cus_1');
    INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, primeira_paga_em)
        VALUES ('u1', 'sub_1', 'prata', 'pix', 'ativo', '2026-11-20');
    INSERT INTO assinaturas_anteriores (usuario_id, subscription_id, plano, forma, status_acesso)
        VALUES ('u2', 'sub_0', 'bronze', 'pix', 'cancelado');
    INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, subscription_id, origem, revisao_manual)
        VALUES ('u1', 'em_analise', 'ativo', '2026-12-03', 'sub_1', 'cliente', 1);
"""
TABELAS_COM_DADOS_V8 = ("usuarios", "assinantes", "assinaturas", "assinaturas_anteriores", "pedidos_reembolso")


@pytest.fixture
def banco_v8(tmp_path, monkeypatch):
    """Banco na versão 8, com dados fictícios. Devolve a conexão; MIGRACOES volta a ser a lista completa."""
    completas = list(migracoes.MIGRACOES)
    con = Banco(str(tmp_path / "v8.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 8])
    assert migracoes.aplicar(con) == [1, 2, 3, 4, 5, 6, 7, 8]
    con.executescript(SEMEAR_V8)
    con.commit()
    monkeypatch.setattr(migracoes, "MIGRACOES", completas)
    return con


@pytest.fixture
def banco_v10(tmp_path, monkeypatch):
    """Banco na versão 10 (ajuste do PLAN-010 / F1-T1: a 11 existe; este fixture para na 10). MIGRACOES volta completa."""
    completas = list(migracoes.MIGRACOES)
    con = Banco(str(tmp_path / "v10.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 10])
    migracoes.aplicar(con)
    monkeypatch.setattr(migracoes, "MIGRACOES", completas)
    return con


@pytest.fixture
def banco_v11(tmp_path):
    con = Banco(str(tmp_path / "v11.db")).con
    migracoes.aplicar(con)
    return con


def test_as_migracoes_9_e_10_existem_e_as_anteriores_seguem_iguais():
    lista = [(n, d) for n, d, _ in migracoes.MIGRACOES]
    assert lista[8:10] == [
        (9, "Plano Demo (PLAN-009)"),
        (10, "Conexões do plugin e credenciais por plano (PLAN-009)"),
    ]
    assert [n for n, _, _ in migracoes.MIGRACOES][:10] == list(range(1, 11))


def test_migracao_9_e_10_preservam_os_dados_da_v8(banco_v8):
    con = banco_v8
    antes = {t: dados(con, t) for t in TABELAS_COM_DADOS_V8}
    assert all(antes[t] for t in TABELAS_COM_DADOS_V8)
    tabelas_antes = tabelas(con)
    assert not (TABELAS_V9 | TABELAS_V10) & tabelas_antes

    assert migracoes.aplicar(con) == [9, 10, 11, 12, 13, 14, 15, 16]
    assert migracoes.versao_atual(con) == 16
    assert tabelas(con) == tabelas_antes | TABELAS_V9 | TABELAS_V10 | TABELAS_V11 | {"equipe_idempotencia", "equipe_uso", "equipe_trocas_area", "cobranca_intencoes"}
    # nada mudou nas tabelas existentes (a 12 só acrescenta 5 colunas NULL ao fim de `pedidos_reembolso`)
    depois = {t: dados(con, t) for t in TABELAS_COM_DADOS_V8}
    depois["pedidos_reembolso"] = [r[:len(antes["pedidos_reembolso"][0])] for r in depois["pedidos_reembolso"]]
    assert depois == antes
    for t in TABELAS_V9 | TABELAS_V10 | TABELAS_V11 | {"equipe_idempotencia", "equipe_uso"}:
        assert con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
    indices = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert INDICES_NOVOS <= indices
    assert [r[0] for r in con.execute("SELECT versao FROM migracoes ORDER BY versao")] == list(range(1, 17))


def test_reaplicar_9_e_10_nao_faz_nada(banco_v8):
    con = banco_v8
    assert migracoes.aplicar(con) == [9, 10, 11, 12, 13, 14, 15, 16]
    foto = esquema(con)
    linhas = con.execute("SELECT versao, descricao, aplicada_em FROM migracoes ORDER BY versao").fetchall()
    assert migracoes.aplicar(con) == []
    assert esquema(con) == foto
    assert con.execute("SELECT versao, descricao, aplicada_em FROM migracoes ORDER BY versao").fetchall() == linhas


def test_reverter_ate_8_volta_ao_esquema_v8_com_os_dados_intactos(tmp_path, monkeypatch):
    completas = list(migracoes.MIGRACOES)
    con = Banco(str(tmp_path / "rev.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 8])
    migracoes.aplicar(con)
    con.executescript(SEMEAR_V8)
    con.commit()
    esquema_v8 = esquema(con)
    dados_v8 = {t: dados(con, t) for t in TABELAS_COM_DADOS_V8}
    versoes_v8 = [r[0] for r in con.execute("SELECT versao FROM migracoes ORDER BY versao")]

    monkeypatch.setattr(migracoes, "MIGRACOES", completas)
    assert migracoes.aplicar(con) == [9, 10, 11, 12, 13, 14, 15, 16]
    con.execute("INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('u1', 1000, 2000)")
    con.commit()

    migracoes.reverter(con, ate=8)
    assert migracoes.versao_atual(con) == 8
    assert [r[0] for r in con.execute("SELECT versao FROM migracoes ORDER BY versao")] == versoes_v8
    assert esquema(con) == esquema_v8  # inclusive índices
    assert not (TABELAS_V9 | TABELAS_V10 | TABELAS_V11) & tabelas(con)
    assert {t: dados(con, t) for t in TABELAS_COM_DADOS_V8} == dados_v8

    # e a subida de novo funciona (aplicar -> reverter -> aplicar)
    assert migracoes.aplicar(con) == [9, 10, 11, 12, 13, 14, 15, 16]
    assert (TABELAS_V9 | TABELAS_V10 | TABELAS_V11) <= tabelas(con)


def test_reverter_so_uma_etapa_e_sem_nada_a_reverter(banco_v10):
    con = banco_v10
    migracoes.reverter(con, ate=9)
    assert migracoes.versao_atual(con) == 9
    assert TABELAS_V9 <= tabelas(con) and not TABELAS_V10 & tabelas(con)
    migracoes.reverter(con, ate=9)  # já está em 9: não faz nada
    assert migracoes.versao_atual(con) == 9


def test_reverter_e_atomico_e_recusa_o_que_nao_tem_reversao(banco_v10, monkeypatch):
    con = banco_v10
    # 8 e anteriores não têm reversão: recusa antes de mexer em qualquer coisa.
    foto = esquema(con)
    with pytest.raises((ValueError, KeyError)):
        migracoes.reverter(con, ate=7)
    assert esquema(con) == foto
    assert migracoes.versao_atual(con) == 10
    # Uma reversão que falha no meio desfaz tudo (transação).
    monkeypatch.setattr(migracoes, "REVERSOES", {**migracoes.REVERSOES, 9: "DROP TABLE demo_marcas; DROP TABLE nao_existe"})
    with pytest.raises(sqlite3.OperationalError):
        migracoes.reverter(con, ate=8)
    assert esquema(con) == foto
    assert migracoes.versao_atual(con) == 10


def test_a_reversao_so_roda_pela_entrada_manual_e_a_api_nunca_a_chama():
    import pathlib
    import subprocess
    import sys

    raiz = pathlib.Path(migracoes.__file__).resolve().parent
    for arquivo in raiz.rglob("*.py"):
        if arquivo.name == "migracoes.py":
            continue
        texto = arquivo.read_text(encoding="utf-8")
        assert "reverter(" not in texto and "REVERSOES" not in texto, arquivo
    ajuda = subprocess.run([sys.executable, "-m", "app.migracoes", "--help"], cwd=raiz.parent, capture_output=True,
                           text=True, timeout=60)
    assert ajuda.returncode == 0 and "--reverter-ate" in ajuda.stdout


def test_aplicar_nao_reverte_nada(banco_v11):
    assert migracoes.aplicar(banco_v11) == []
    assert migracoes.versao_atual(banco_v11) == 16


def test_nenhuma_tabela_nova_guarda_ip_nem_user_agent(banco_v10):
    for tabela in TABELAS_V9 | TABELAS_V10:
        colunas = {c.lower() for c in migracoes._colunas(banco_v10, tabela)}
        assert colunas, tabela
        assert not colunas & COLUNAS_PROIBIDAS, (tabela, colunas & COLUNAS_PROIBIDAS)


def test_estrutura_das_tabelas_novas(banco_v10):
    assert migracoes._colunas(banco_v10, "demos") == {
        "usuario_id", "ativado_em", "termina_em", "encerrado_em", "motivo_fim", "avisado_vespera"}
    assert migracoes._colunas(banco_v10, "demo_marcas") == {"chave", "criada_em", "guardar_ate"}
    assert migracoes._colunas(banco_v10, "plugin_aparelhos") == {
        "id", "usuario_id", "vaga", "nome", "ia", "conectado_em", "ultimo_uso", "liberado_em", "motivo_liberacao"}
    assert migracoes._colunas(banco_v10, "plugin_credenciais") == {
        "token_hash", "aparelho_id", "usuario_id", "plano", "emitida_em", "expira_em", "revogada_em", "motivo_revogacao"}
    assert migracoes._colunas(banco_v10, "plugin_liberacoes") == {"id", "usuario_id", "quando"}


def aparelho(con, id_, usuario="u1", vaga=1, liberado_em=None, motivo=None):
    con.execute(
        "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, conectado_em, liberado_em, motivo_liberacao)"
        " VALUES (?, ?, ?, 'Claude', 1000, ?, ?)", (id_, usuario, vaga, liberado_em, motivo))


def credencial(con, hash_, aparelho_id, usuario="u1", plano="prata", revogada_em=None, motivo=None):
    con.execute(
        "INSERT INTO plugin_credenciais (token_hash, aparelho_id, usuario_id, plano, emitida_em, expira_em, revogada_em,"
        " motivo_revogacao) VALUES (?, ?, ?, ?, 1000, 2000, ?, ?)", (hash_, aparelho_id, usuario, plano, revogada_em, motivo))


def test_vaga_viva_unica_por_conta_mas_reutilizavel_depois_de_liberada(banco_v10):
    con = banco_v10
    aparelho(con, "a1", vaga=1)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        aparelho(con, "a2", vaga=1)  # mesma conta, mesma vaga, ambas vivas
    aparelho(con, "a3", vaga=2)  # outra vaga da mesma conta: ok
    aparelho(con, "a4", usuario="u2", vaga=1)  # outra conta, mesma vaga: ok
    con.execute("UPDATE plugin_aparelhos SET liberado_em = 1500, motivo_liberacao = 'cliente' WHERE id = 'a1'")
    aparelho(con, "a5", vaga=1)  # vaga liberada pode ser ocupada de novo
    aparelho(con, "a6", vaga=1, liberado_em=1600, motivo="parado")  # vários liberados na mesma vaga convivem
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        aparelho(con, "a7", vaga=1)  # de novo viva: recusada
    assert con.execute("SELECT COUNT(*) FROM plugin_aparelhos WHERE usuario_id = 'u1' AND liberado_em IS NULL").fetchone()[0] == 2


def test_uma_credencial_viva_por_aparelho_mas_rotacao_e_possivel(banco_v10):
    con = banco_v10
    aparelho(con, "a1")
    aparelho(con, "a2", vaga=2)
    credencial(con, "h1", "a1")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        credencial(con, "h2", "a1")  # segunda viva no mesmo aparelho
    credencial(con, "h3", "a2")  # outro aparelho: ok
    con.execute("UPDATE plugin_credenciais SET revogada_em = 1500, motivo_revogacao = 'rotacao' WHERE token_hash = 'h1'")
    credencial(con, "h2", "a1")  # rotação: a antiga revogada, a nova viva
    credencial(con, "h4", "a1", revogada_em=1600, motivo="cliente")  # mortas não limitam
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        credencial(con, "h5", "a1")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        credencial(con, "h2", "a2")  # o hash é a chave primária


@pytest.mark.parametrize("sql", [
    "INSERT INTO demos (usuario_id, ativado_em, termina_em, motivo_fim) VALUES ('x', 1, 2, 'inventado')",
    "INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('x', 2, 2)",
    "INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('x', 3, 2)",
    "INSERT INTO demos (usuario_id, termina_em) VALUES ('x', 2)",
    "INSERT INTO demo_marcas (chave, criada_em) VALUES ('k', 1)",
    "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, conectado_em) VALUES ('a', 'u1', 0, 'n', 1)",
    "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, conectado_em) VALUES ('a', 'u1', -1, 'n', 1)",
    "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, conectado_em) VALUES ('a', 'u1', 1, 1)",
    "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, conectado_em, motivo_liberacao) VALUES ('a', 'u1', 1, 'n', 1, 'inventado')",
    "INSERT INTO plugin_liberacoes (usuario_id) VALUES ('u1')",
])
def test_restricoes_das_tabelas_novas_rejeitam_dados_invalidos(banco_v10, sql):
    with pytest.raises(sqlite3.IntegrityError):
        banco_v10.execute(sql)


def test_motivos_validos_sao_aceitos(banco_v10):
    con = banco_v10
    for i, motivo in enumerate(("prazo", "assinou", "conta_excluida", "equipe")):
        con.execute("INSERT INTO demos (usuario_id, ativado_em, termina_em, encerrado_em, motivo_fim) VALUES (?, 1, 2, 2, ?)",
                    (f"d{i}", motivo))
    for i, motivo in enumerate(("cliente", "fim_do_demo", "parado", "conta_excluida", "reuso_de_credencial", "equipe")):
        aparelho(con, f"m{i}", vaga=1, liberado_em=10, motivo=motivo)
    aparelho(con, "viva", vaga=1)
    for i, motivo in enumerate(("rotacao", "cliente", "fim_do_demo", "parado", "conta_excluida", "reuso", "equipe")):
        credencial(con, f"h{i}", "viva", revogada_em=10, motivo=motivo)
    assert con.execute("SELECT avisado_vespera FROM demos WHERE usuario_id = 'd0'").fetchone()[0] == 0  # padrão 0


@pytest.mark.parametrize("plano", ["empresarial", "gratis", "DEMO", "", "Prata"])
def test_credencial_so_aceita_os_planos_demo_bronze_prata_ouro(banco_v10, plano):
    aparelho(banco_v10, "a1")
    with pytest.raises(sqlite3.IntegrityError):
        credencial(banco_v10, "h1", "a1", plano=plano)


@pytest.mark.parametrize("plano", ["demo", "bronze", "prata", "ouro"])
def test_credencial_aceita_cada_plano_valido(banco_v10, plano):
    aparelho(banco_v10, "a1")
    credencial(banco_v10, "h1", "a1", plano=plano)


def test_credencial_recusa_motivo_invalido_e_validade_invertida(banco_v10):
    con = banco_v10
    aparelho(con, "a1")
    with pytest.raises(sqlite3.IntegrityError):
        credencial(con, "h1", "a1", revogada_em=5, motivo="inventado")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO plugin_credenciais (token_hash, aparelho_id, usuario_id, plano, emitida_em, expira_em)"
                    " VALUES ('h2', 'a1', 'u1', 'prata', 2000, 2000)")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO plugin_credenciais (token_hash, aparelho_id, usuario_id, plano, emitida_em, expira_em)"
                    " VALUES ('h3', 'a1', 'u1', 'prata', 2000, 1000)")


def test_demo_marca_e_demo_tem_chave_unica(banco_v10):
    con = banco_v10
    con.execute("INSERT INTO demo_marcas (chave, criada_em, guardar_ate) VALUES ('k', 1, 2)")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        con.execute("INSERT INTO demo_marcas (chave, criada_em, guardar_ate) VALUES ('k', 3, 4)")
    con.execute("INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('u1', 1, 2)")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        con.execute("INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('u1', 3, 4)")


def test_credencial_exige_aparelho_existente_quando_chaves_estrangeiras_ligadas(banco_v10):
    con = banco_v10
    con.execute("PRAGMA foreign_keys = ON")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        credencial(con, "h1", "aparelho_que_nao_existe")


def test_indices_de_consulta_sao_usados(banco_v10):
    """Os filtros das listas (por conta e por validade do Demo) usam índice, não varredura da tabela."""
    con = banco_v10
    plano = lambda sql: " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql))  # noqa: E731
    assert "plugin_aparelhos_" in plano("SELECT * FROM plugin_aparelhos WHERE usuario_id = 'u1'")
    assert "plugin_credenciais_usuario" in plano("SELECT * FROM plugin_credenciais WHERE usuario_id = 'u1'")
    assert "plugin_liberacoes_janela" in plano("SELECT * FROM plugin_liberacoes WHERE usuario_id = 'u1' AND quando > 5")
    assert "demos_abertos" in plano("SELECT * FROM demos WHERE encerrado_em IS NULL AND termina_em < 10")


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-010 / F1-T1: migração 11 "Identidade da equipe" (cinco tabelas novas) e sua reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
SEMEAR_V10 = SEMEAR_V8 + """
    INSERT INTO equipe (id, nome, email, papel, senha_hash, totp_segredo)
        VALUES ('a1', 'Admin Teste', 'a1@orbita.test', 'admin', 'h', 'segredo-antigo');
    INSERT INTO equipe (id, nome, email, papel) VALUES ('s1', 'Suporte Teste', 's1@orbita.test', 'suporte');
    INSERT INTO equipe_sessoes (token_hash, equipe_id, area, criada_em, ultimo_uso) VALUES ('t1', 'a1', 'admin', 1000, 1000);
    INSERT INTO auditoria (quando, equipe_id, papel, acao, hash_anterior, hash)
        VALUES ('2026-12-01 10:00:00', 'a1', 'admin', 'teste', '0', 'h1');
    INSERT INTO historico_conta (usuario_id, ator_tipo, acao) VALUES ('u1', 'sistema', 'teste');
    INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES ('u1', 1000, 2000);
    INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, conectado_em) VALUES ('ap1', 'u1', 1, 'Claude', 1000);
"""
TABELAS_COM_DADOS_V10 = TABELAS_COM_DADOS_V8 + (
    "equipe", "equipe_sessoes", "auditoria", "historico_conta", "demos", "plugin_aparelhos", "migracoes")


@pytest.fixture
def banco_v10_com_dados(banco_v10):
    banco_v10.executescript(SEMEAR_V10)
    banco_v10.commit()
    return banco_v10


def _versoes(con) -> list[int]:
    return [r[0] for r in con.execute("SELECT versao FROM migracoes ORDER BY versao")]


def test_migracao_11_existe_e_as_anteriores_seguem_iguais():
    lista = [(n, d) for n, d, _ in migracoes.MIGRACOES]
    assert lista[10] == (11, "Identidade da equipe (PLAN-010)")
    assert [n for n, _, _ in migracoes.MIGRACOES][:11] == list(range(1, 12))
    assert 11 in migracoes.REVERSOES


def test_migracao_11_preserva_os_dados_da_v10_e_cria_as_cinco_tabelas(banco_v10_com_dados, monkeypatch):
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in migracoes.MIGRACOES if m[0] <= 11])  # PLAN-012: a 12 existe; aqui a 11 e a ultima
    con = banco_v10_com_dados
    antes = {t: dados(con, t) for t in TABELAS_COM_DADOS_V10}
    assert all(antes[t] for t in TABELAS_COM_DADOS_V10)
    esquema_antes = esquema(con)
    assert migracoes.versao_atual(con) == 10
    assert not TABELAS_V11 & tabelas(con)

    assert migracoes.aplicar(con) == [11]
    assert migracoes.versao_atual(con) == 11
    assert TABELAS_V11 <= tabelas(con)
    indices = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert INDICES_V11 <= indices
    # nada se perdeu e nada existente mudou: só as linhas da própria 11 entram em `migracoes`
    depois = {t: dados(con, t) for t in TABELAS_COM_DADOS_V10 if t != "migracoes"}
    assert depois == {t: v for t, v in antes.items() if t != "migracoes"}
    assert _versoes(con) == list(range(1, 12))
    assert {e for e in esquema(con) if e[2] not in TABELAS_V11} == esquema_antes
    for t in TABELAS_V11:
        assert con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
    assert migracoes.aplicar(con) == []
    # `equipe.totp_segredo` continua existindo (obsoleta, nunca removida) e com o valor de antes
    assert "totp_segredo" in migracoes._colunas(con, "equipe")
    assert con.execute("SELECT totp_segredo FROM equipe WHERE id = 'a1'").fetchone()[0] == "segredo-antigo"


def test_estrutura_das_tabelas_da_migracao_11(banco_v11):
    col = lambda t: migracoes._colunas(banco_v11, t)  # noqa: E731
    assert col("equipe_fator") == {"equipe_id", "versao", "sal", "ultimo_passo", "ativado_em"}
    assert col("equipe_recuperacao") == {"id", "equipe_id", "codigo_hash", "criado_em", "usado_em"}
    assert col("equipe_convites") == {
        "token_hash", "email", "nome", "papel", "tipo", "equipe_id", "criado_por", "criado_em", "expira", "usado_em"}
    assert col("equipe_tentativas") == {"id", "chave_hash", "tipo", "quando"}
    assert col("equipe_bloqueios") == {"chave_hash", "ate", "avisado_em"}
    # nenhuma coluna guarda IP ou e-mail em claro nas tentativas e bloqueios (só `chave_hash`)
    for t in ("equipe_tentativas", "equipe_bloqueios", "equipe_fator"):
        assert not {c.lower() for c in col(t)} & (COLUNAS_PROIBIDAS | {"email"}), t
    # o segredo do TOTP não fica no banco: só o sal
    assert not {c for c in col("equipe_fator") if "segredo" in c or "secret" in c}
    # tipos de tempo em REAL, como na 9 e na 10
    tipos = {r[1]: r[2] for r in banco_v11.execute("PRAGMA table_info(equipe_tentativas)")}
    assert tipos["quando"] == "REAL"
    tipos = {r[1]: r[2] for r in banco_v11.execute("PRAGMA table_info(equipe_bloqueios)")}
    assert tipos["ate"] == "REAL" and tipos["avisado_em"] == "REAL"


def convite(con, token, email="x@orbita.test", papel="suporte", tipo="novo", criado_em=1000, expira=2000, usado_em=None):
    con.execute(
        "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira, usado_em)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)", (token, email, papel, tipo, criado_em, expira, usado_em))


@pytest.mark.parametrize("sql", [
    "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira)"
    " VALUES ('h', 'a@orbita.test', 'dono', 'novo', 1, 2)",                      # papel fora do enum
    "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira)"
    " VALUES ('h', 'a@orbita.test', 'admin', 'outro', 1, 2)",                    # tipo fora do enum
    "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira)"
    " VALUES ('h', 'a@orbita.test', 'admin', 'novo', 2, 2)",                     # expira == criado_em
    "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira)"
    " VALUES ('h', 'a@orbita.test', 'admin', 'novo', 3, 2)",                     # expira < criado_em
    "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira)"
    " VALUES ('h', NULL, 'admin', 'novo', 1, 2)",                                # e-mail obrigatório
    "INSERT INTO equipe_convites (token_hash, email, papel, tipo, criado_em, expira)"
    " VALUES ('h', 'a@orbita.test', NULL, 'novo', 1, 2)",                        # papel obrigatório
    "INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES ('c', 'email', 1)",   # tipo fora do enum
    "INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (NULL, 'ip', 1)",
    "INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES ('c', 'ip', NULL)",
    "INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES ('c', NULL)",
    "INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('a1', NULL, 1)",
    "INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('a1', 's', NULL)",
    "INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES ('a1', NULL, 1)",
    "INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES (NULL, 'c', 1)",
])
def test_restricoes_da_migracao_11_rejeitam_dados_invalidos(banco_v11, sql):
    with pytest.raises(sqlite3.IntegrityError):
        banco_v11.execute(sql)


def test_papeis_e_tipos_validos_dos_convites_sao_aceitos(banco_v11):
    for i, papel in enumerate(("suporte", "financeiro", "admin")):
        convite(banco_v11, f"p{i}", email=f"p{i}@orbita.test", papel=papel)
    for i, tipo in enumerate(("novo", "refazer_fator")):
        convite(banco_v11, f"t{i}", email=f"t{i}@orbita.test", tipo=tipo)
    for tipo in ("conta", "ip"):
        banco_v11.execute("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES ('c', ?, 1)", (tipo,))


def test_um_convite_vivo_por_email_mas_novo_convite_depois_de_usado(banco_v11):
    con = banco_v11
    convite(con, "h1", email="novo@orbita.test")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        convite(con, "h2", email="novo@orbita.test", papel="admin")          # segundo vivo para o mesmo e-mail
    convite(con, "h3", email="outro@orbita.test")                               # outro e-mail: ok
    con.execute("UPDATE equipe_convites SET usado_em = 1500 WHERE token_hash = 'h1'")
    convite(con, "h4", email="novo@orbita.test")                                # o anterior foi usado: ok
    convite(con, "h5", email="novo@orbita.test", usado_em=1600)                 # vários usados convivem
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        convite(con, "h4", email="zz@orbita.test")                              # token_hash é a chave primária


def test_chaves_unicas_da_migracao_11(banco_v11):
    con = banco_v11
    con.execute("INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('a1', 's', 1)")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        con.execute("INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('a1', 's2', 2)")
    con.execute("INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES ('a1', 'c1', 1)")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        con.execute("INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES ('s1', 'c1', 1)")
    con.execute("INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES ('c', 9)")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        con.execute("INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES ('c', 10)")
    fator = {r[1]: (r[2], r[4]) for r in con.execute("PRAGMA table_info(equipe_fator)")}
    assert fator["versao"][1] == "1" and fator["ultimo_passo"][1] == "0"          # padrões do plano


def test_referencias_para_equipe_estao_declaradas_e_valem_com_chaves_estrangeiras_ligadas(banco_v11):
    con = banco_v11
    for tabela in ("equipe_fator", "equipe_recuperacao"):
        alvos = {(r[2], r[4]) for r in con.execute(f"PRAGMA foreign_key_list({tabela})")}
        assert alvos == {("equipe", "id")}, tabela
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            con.execute("INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('nao-existe', 's', 1)")
    finally:
        con.execute("PRAGMA foreign_keys = OFF")


def test_indices_da_migracao_11_sao_usados(banco_v11):
    con = banco_v11

    def plano(sql):
        return " ".join(str(r[3]) for r in con.execute("EXPLAIN QUERY PLAN " + sql))

    assert "equipe_tentativas_janela" in plano(
        "SELECT COUNT(*) FROM equipe_tentativas WHERE chave_hash = 'c' AND quando > 5")
    assert "equipe_recuperacao_vivos" in plano(
        "SELECT * FROM equipe_recuperacao WHERE equipe_id = 'a1' AND usado_em IS NULL")
    assert "equipe_convites_um_vivo" in plano("SELECT * FROM equipe_convites WHERE email = 'a' AND usado_em IS NULL")


def test_reverter_ate_10_apaga_so_as_cinco_tabelas_e_subir_de_novo_volta_a_11(banco_v10_com_dados, monkeypatch):
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in migracoes.MIGRACOES if m[0] <= 11])  # PLAN-012: a 12 existe; aqui a 11 e a ultima
    con = banco_v10_com_dados
    esquema_v10 = esquema(con)
    assert migracoes.aplicar(con) == [11]
    con.execute("INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('a1', 's', 1)")
    con.execute("INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES ('c', 9)")
    con.commit()
    dados_v10 = {t: dados(con, t) for t in TABELAS_COM_DADOS_V10 if t != "migracoes"}

    assert migracoes.reverter(con, ate=10) == [11]
    assert migracoes.versao_atual(con) == 10
    assert _versoes(con) == list(range(1, 11))
    assert not TABELAS_V11 & tabelas(con)
    assert not INDICES_V11 & {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert esquema(con) == esquema_v10                                           # inclusive índices e gatilhos
    assert {t: dados(con, t) for t in TABELAS_COM_DADOS_V10 if t != "migracoes"} == dados_v10
    assert "totp_segredo" in migracoes._colunas(con, "equipe")

    assert migracoes.aplicar(con) == [11]                                        # up -> down -> up
    assert migracoes.versao_atual(con) == 11
    assert TABELAS_V11 <= tabelas(con)
    assert all(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0 for t in TABELAS_V11)


def test_reversao_11_e_atomica_e_reverter_continua_recusando_abaixo_de_8(banco_na_11, monkeypatch):
    con = banco_na_11
    foto = esquema(con)
    for alvo in (7, 6, 0):
        with pytest.raises((ValueError, KeyError)):
            migracoes.reverter(con, ate=alvo)
        assert esquema(con) == foto and migracoes.versao_atual(con) == 11
    assert set(migracoes.REVERSOES) == {9, 10, 11, 12, 13, 14, 15, 16}                           # nada abaixo de 9 tem reversão
    # reversão que falha no meio da 11 desfaz tudo (nenhuma tabela some, a linha de `migracoes` fica)
    monkeypatch.setattr(migracoes, "REVERSOES", {**migracoes.REVERSOES,
                        11: "DROP TABLE equipe_bloqueios; DROP TABLE equipe_tentativas; DROP TABLE nao_existe"})
    with pytest.raises(sqlite3.OperationalError):
        migracoes.reverter(con, ate=10)
    assert esquema(con) == foto and migracoes.versao_atual(con) == 11


def test_reverter_ate_8_desfaz_11_10_e_9(banco_v11):
    con = banco_v11
    assert migracoes.reverter(con, ate=8) == [16, 15, 14, 13, 12, 11, 10, 9]
    assert migracoes.versao_atual(con) == 8
    assert not (TABELAS_V9 | TABELAS_V10 | TABELAS_V11) & tabelas(con)


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-012 / C1: migração 12 "Decisão de reembolso pela equipe, idempotência e limites" e sua reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
COLUNAS_V12 = {"decisao_pendente", "decisao_chave", "decisao_iniciada_em", "decisao_por_equipe", "decisao_estado"}
TABELAS_V12 = {"equipe_idempotencia", "equipe_uso"}
INDICES_V12 = {"pedidos_reembolso_fila", "pedidos_reembolso_decididos", "equipe_idempotencia_idade", "equipe_uso_janela"}
TABELAS_COM_DADOS_V11 = TABELAS_COM_DADOS_V10 + ("equipe_fator",)
INSERT_ABERTO = "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo) VALUES ('{}', 'em_analise', 'ativo', '2026-12-09')"


@pytest.fixture
def banco_na_11(tmp_path, monkeypatch):
    """Banco na versão 11 (a 12 existe; este fixture para na 11), com dados fictícios e pedidos de reembolso."""
    completas = list(migracoes.MIGRACOES)
    con = Banco(str(tmp_path / "v11-real.db")).con
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 11])
    migracoes.aplicar(con)
    con.executescript(SEMEAR_V10 + """
        INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES ('u2', 'bia@exemplo.com', 'Bia', '11144477700', 'cus_2');
        INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, subscription_id, origem, decidido_em, decidido_por_tipo)
            VALUES ('u2', 'aprovado', 'ativo', '2026-11-30', 'sub_9', 'cliente', '2026-12-01 09:00:00', 'equipe');
        INSERT INTO equipe_fator (equipe_id, sal, ativado_em) VALUES ('a1', 's', 1);
    """)
    con.commit()
    # PLAN-014 C4: a 13 existe; os testes da 12 seguem como eram, com a 12 como a última da lista (como a 11 fazia antes da 12).
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in completas if m[0] <= 12])
    return con


def test_migracao_12_existe_e_as_anteriores_seguem_iguais():
    lista = [(n, d) for n, d, _ in migracoes.MIGRACOES]
    assert lista[11] == (12, "Decisão de reembolso pela equipe, idempotência e limites (PLAN-012)")
    assert lista[10] == (11, "Identidade da equipe (PLAN-010)")
    assert [n for n, _, _ in migracoes.MIGRACOES][:12] == list(range(1, 13))
    assert 12 in migracoes.REVERSOES


def test_migracao_12_preserva_dados(banco_na_11):
    con = banco_na_11
    antes = {t: dados(con, t) for t in TABELAS_COM_DADOS_V11 if t != "migracoes"}
    assert antes["pedidos_reembolso"] and antes["auditoria"]
    assert migracoes.versao_atual(con) == 11
    esquema_antes = esquema(con)
    colunas_antes = migracoes._colunas(con, "pedidos_reembolso")

    assert migracoes.aplicar(con) == [12]
    assert migracoes.versao_atual(con) == 12
    assert _versoes(con) == list(range(1, 13))
    assert TABELAS_V12 <= tabelas(con)
    assert INDICES_V12 <= {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert migracoes._colunas(con, "pedidos_reembolso") == colunas_antes | COLUNAS_V12
    # nada se perdeu: as outras tabelas iguais; nos pedidos, as colunas antigas iguais e as 5 novas NULL
    for t, linhas in antes.items():
        if t != "pedidos_reembolso":
            assert dados(con, t) == linhas, t
    assert [tuple(r) for r in con.execute(
        "SELECT id, usuario_id, situacao, prazo, revisao_manual, origem FROM pedidos_reembolso ORDER BY id")] == [
        (1, "u1", "em_analise", "2026-12-03", 1, "cliente"), (2, "u2", "aprovado", "2026-11-30", 0, "cliente")]
    assert con.execute("SELECT COUNT(*) FROM pedidos_reembolso WHERE " + " AND ".join(c + " IS NULL" for c in sorted(COLUNAS_V12))).fetchone()[0] == 2
    # só o que é da 12 mudou no esquema
    assert {e for e in esquema(con) if e[2] not in TABELAS_V12 and e[1] not in INDICES_V12 and e[2] != "pedidos_reembolso"} == {
        e for e in esquema_antes if e[2] != "pedidos_reembolso"}
    assert all(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0 for t in TABELAS_V12)
    assert migracoes.aplicar(con) == []

    # o índice parcial continua valendo: um pedido aberto por conta (u1 já tem um em análise)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(INSERT_ABERTO.format("u1"))
    con.rollback()
    # conta com pedido só decidido pode abrir um; o segundo aberto é recusado
    con.execute(INSERT_ABERTO.format("u2"))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(INSERT_ABERTO.format("u2"))
    con.rollback()


@pytest.mark.parametrize("sql", [
    "UPDATE pedidos_reembolso SET decisao_pendente = 'talvez' WHERE id = 1",
    "UPDATE pedidos_reembolso SET decisao_estado = 'feito' WHERE id = 1",
    "INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em) VALUES ('a', 'k', 'r', 'h', 'x', 1, 1)",
    "INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em) VALUES ('a', NULL, 'r', 'h', 'em_curso', 1, 1)",
    "INSERT INTO equipe_uso (equipe_id, acao, quando) VALUES ('a', NULL, 1)",
])
def test_restricoes_da_migracao_12_rejeitam_dados_invalidos(banco_na_11, sql):
    migracoes.aplicar(banco_na_11)
    with pytest.raises(sqlite3.IntegrityError):
        banco_na_11.execute(sql)
    banco_na_11.rollback()


def test_chave_de_idempotencia_e_unica_por_pessoa(banco_na_11):
    con = banco_na_11
    migracoes.aplicar(con)
    ins = ("INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em)"
           " VALUES (?, 'k1', 'r', 'h', 'em_curso', 1, 1)")
    con.execute(ins, ("a1",))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(ins, ("a1",))
    con.rollback()
    con.execute(ins, ("a1",))
    con.execute(ins, ("s1",))                                                    # a mesma chave, outra pessoa: vale
    con.execute("UPDATE pedidos_reembolso SET decisao_pendente = 'aprovar', decisao_estado = 'em_curso' WHERE id = 1")
    con.commit()


def test_indices_da_migracao_12_sao_usados(banco_na_11):
    con = banco_na_11
    migracoes.aplicar(con)

    def plano(sql):
        return " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql))

    assert "pedidos_reembolso_fila" in plano(
        "SELECT id FROM pedidos_reembolso WHERE situacao = 'em_analise' AND decisao_pendente IS NULL ORDER BY prazo, id")
    assert "pedidos_reembolso_decididos" in plano(
        "SELECT id FROM pedidos_reembolso WHERE situacao IN ('aprovado','recusado') ORDER BY decidido_em DESC, id DESC")
    assert "equipe_uso_janela" in plano("SELECT COUNT(*) FROM equipe_uso WHERE equipe_id = 'a' AND acao = 'x' AND quando > 5")
    assert "equipe_idempotencia_idade" in plano("SELECT * FROM equipe_idempotencia WHERE criada_em < 5")


def test_reverter_12(banco_na_11):
    con = banco_na_11
    esquema_v11 = esquema(con)
    dados_v11 = {t: dados(con, t) for t in TABELAS_COM_DADOS_V11 if t != "migracoes"}
    assert migracoes.aplicar(con) == [12]

    assert migracoes.reverter(con, ate=11) == [12]
    assert migracoes.versao_atual(con) == 11
    assert _versoes(con) == list(range(1, 12))
    assert not TABELAS_V12 & tabelas(con)
    assert not INDICES_V12 & {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    if sqlite3.sqlite_version_info >= (3, 35, 0):
        assert not COLUNAS_V12 & migracoes._colunas(con, "pedidos_reembolso")
    assert {t: dados(con, t) for t in TABELAS_COM_DADOS_V11 if t != "migracoes"} == dados_v11
    assert {e for e in esquema(con) if e[2] != "pedidos_reembolso"} == {e for e in esquema_v11 if e[2] != "pedidos_reembolso"}
    # os índices (inclusive o parcial único) sobreviveram à reescrita da tabela pelo DROP COLUMN
    nomes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"pedidos_reembolso_um_aberto", "pedidos_reembolso_prazo"} <= nomes
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(INSERT_ABERTO.format("u1"))
    con.rollback()

    assert migracoes.aplicar(con) == [12]                                        # up -> down -> up
    assert COLUNAS_V12 <= migracoes._colunas(con, "pedidos_reembolso")
    assert TABELAS_V12 <= tabelas(con)


@pytest.mark.parametrize("estado", ["em_curso", "nao_confirmado"])
def test_reverter_12_recusa_com_decisao_em_curso(banco_na_11, estado):
    con = banco_na_11
    migracoes.aplicar(con)
    con.execute("UPDATE pedidos_reembolso SET decisao_pendente = 'aprovar', decisao_chave = 'k', decisao_estado = ? WHERE id = 1", (estado,))
    con.commit()
    foto = esquema(con)
    with pytest.raises(ValueError, match="decis"):
        migracoes.reverter(con, ate=11)
    assert not con.in_transaction
    assert esquema(con) == foto and migracoes.versao_atual(con) == 12
    assert con.execute("SELECT decisao_estado FROM pedidos_reembolso WHERE id = 1").fetchone()[0] == estado

    # resolvida a decisão (limpa, como a reconciliação faz), a reversão passa
    con.execute("UPDATE pedidos_reembolso SET decisao_pendente = NULL, decisao_chave = NULL, decisao_estado = NULL WHERE id = 1")
    con.commit()
    assert migracoes.reverter(con, ate=11) == [12]


def _idem(con, estado, chave="k"):
    con.execute("INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em)"
                " VALUES ('a1', ?, 'r', 'h', ?, 1, 1)", (chave, estado))
    con.commit()


@pytest.mark.parametrize("estado", ["em_curso", "nao_confirmado"])
def test_reverter_12_recusa_com_chave_de_idempotencia_aberta(banco_na_11, estado):
    """C1-1: só a linha de `equipe_idempotencia` aberta (pedidos sem decisão marcada) já basta para recusar."""
    con = banco_na_11
    migracoes.aplicar(con)
    _idem(con, estado)
    assert con.execute("SELECT COUNT(*) FROM pedidos_reembolso WHERE decisao_pendente IS NOT NULL OR decisao_estado IS NOT NULL").fetchone()[0] == 0
    foto = esquema(con)
    with pytest.raises(ValueError, match="decis"):
        migracoes.reverter(con, ate=11)
    assert esquema(con) == foto and migracoes.versao_atual(con) == 12 and not con.in_transaction
    assert con.execute("SELECT COUNT(*) FROM equipe_idempotencia").fetchone()[0] == 1
    con.execute("UPDATE equipe_idempotencia SET estado = 'concluido'")      # resolvida
    con.commit()
    assert migracoes.reverter(con, ate=11) == [12]


def test_reverter_12_recusa_com_decisao_pendente_e_estado_nulo(banco_na_11):
    """C1-1: `decisao_pendente` preenchida com `decisao_estado` NULL (intenção sem estado) também recusa."""
    con = banco_na_11
    migracoes.aplicar(con)
    con.execute("UPDATE pedidos_reembolso SET decisao_pendente = 'recusar' WHERE id = 1")
    con.commit()
    foto = esquema(con)
    with pytest.raises(ValueError, match="decis"):
        migracoes.reverter(con, ate=11)
    assert esquema(con) == foto and migracoes.versao_atual(con) == 12
    con.execute("UPDATE pedidos_reembolso SET decisao_pendente = NULL WHERE id = 1")
    con.commit()
    assert migracoes.reverter(con, ate=11) == [12]


def test_reverter_12_passa_com_chaves_so_concluidas_ou_sem_efeito(banco_na_11):
    con = banco_na_11
    migracoes.aplicar(con)
    _idem(con, "concluido", "k1")
    _idem(con, "sem_efeito", "k2")
    assert migracoes.reverter(con, ate=11) == [12]
    assert migracoes.versao_atual(con) == 11 and "equipe_idempotencia" not in tabelas(con)


def test_reverter_ate_8_com_a_12_desfaz_tudo_e_so_9_a_12_tem_reversao(banco_na_11):
    con = banco_na_11
    migracoes.aplicar(con)
    assert migracoes.reverter(con, ate=8) == [12, 11, 10, 9]
    assert migracoes.versao_atual(con) == 8
    assert set(migracoes.REVERSOES) == {9, 10, 11, 12, 13, 14, 15, 16}


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-014 / C4: migração 13 "Índices da auditoria" (só índices) e sua reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
INDICES_V13 = {"auditoria_acao", "auditoria_quando"}


def test_migracao_13_existe_e_tem_reversao():
    assert [(n, d) for n, d, _ in migracoes.MIGRACOES][12] == (13, "Índices da auditoria para a tela Auditoria (PLAN-014)")
    assert [n for n, _, _ in migracoes.MIGRACOES] == list(range(1, 17)) and 13 in migracoes.REVERSOES


def test_migracao_13_sobe_com_indices_usados_e_desce_deixando_o_esquema_e_a_auditoria_como_estavam(tmp_path, monkeypatch):
    # PLAN-014 C8: a 14 existe; este teste da 13 segue como era, com a 13 como a última da lista (como os da 12 fizeram com a 13).
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in migracoes.MIGRACOES if m[0] <= 13])
    con = Banco(str(tmp_path / "v13.db")).con
    assert migracoes.aplicar(con)[-1] == 13
    assert INDICES_V13 <= {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")} >= {"auditoria_sem_edicao", "auditoria_sem_exclusao"}
    plano = " ".join(str(tuple(r)) for r in con.execute("EXPLAIN QUERY PLAN SELECT id FROM auditoria WHERE acao = 'x' AND id < 9 ORDER BY id DESC LIMIT 5"))
    assert "auditoria_acao" in plano
    con.execute("INSERT INTO auditoria (quando, acao, hash_anterior, hash) VALUES ('2026-12-01 10:00:00', 'x', '', 'h')")
    con.commit()
    linhas = dados(con, "auditoria")
    com_13 = esquema(con)
    assert migracoes.reverter(con, ate=12) == [13]
    assert migracoes.versao_atual(con) == 12
    assert not INDICES_V13 & {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {e for e in com_13 if e[1] not in INDICES_V13} == esquema(con)  # só os dois índices saíram; os gatilhos ficam
    assert dados(con, "auditoria") == linhas  # nenhuma linha da auditoria tocada
    assert migracoes.aplicar(con) == [13]  # up -> down -> up


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-014 / C8: migração 14 "um login, duas áreas" (login_id e bilhetes de troca de área) e sua reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
INDICES_V14 = {"equipe_sessoes_login", "equipe_trocas_area_criado"}


def test_migracao_14_existe_e_tem_reversao():
    assert [n for n, _, _ in migracoes.MIGRACOES] == list(range(1, 17)) and 14 in migracoes.REVERSOES
    assert [d for n, d, _ in migracoes.MIGRACOES if n == 14] == ["Um login, duas áreas: login_id da sessão e bilhetes de troca de área (PLAN-014)"]


def test_migracao_14_sobe_preserva_sessoes_antigas_e_desce_deixando_o_esquema_como_estava(tmp_path, monkeypatch):
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in migracoes.MIGRACOES if m[0] <= 13])
    con = Banco(str(tmp_path / "v14.db")).con
    assert migracoes.aplicar(con)[-1] == 13
    con.execute("INSERT INTO equipe (id, nome, email, papel) VALUES ('a1', 'Ana', 'a1@orbita.test', 'admin')")
    con.execute("INSERT INTO equipe_sessoes (token_hash, equipe_id, area, criada_em, ultimo_uso) VALUES ('h1', 'a1', 'suporte', 1, 1)")
    con.commit()
    colunas_antes = migracoes._colunas(con, "equipe_sessoes")
    tabelas_antes = tabelas(con)
    monkeypatch.undo()
    assert migracoes.aplicar(con) == [14, 15, 16]
    assert migracoes._colunas(con, "equipe_sessoes") == colunas_antes | {"login_id"}
    assert "equipe_trocas_area" in tabelas(con)
    assert INDICES_V14 <= {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert con.execute("SELECT token_hash, login_id FROM equipe_sessoes").fetchall()[0][1] is None  # sessão antiga: NULL, continua valendo
    assert migracoes._colunas(con, "equipe_trocas_area") == {"bilhete_hash", "equipe_id", "area_destino", "login_id", "sessao_criada_em", "rede",
                                                              "criado_em", "usado_em"}
    with pytest.raises(sqlite3.IntegrityError):  # a CHECK da área de destino
        con.execute("INSERT INTO equipe_trocas_area (bilhete_hash, equipe_id, area_destino, login_id, sessao_criada_em, rede, criado_em)"
                    " VALUES ('x', 'a1', 'root', 'l', 1, 'r', 1)")
    con.rollback()
    assert migracoes.reverter(con, ate=13) == [16, 15, 14]
    assert migracoes.versao_atual(con) == 13
    assert migracoes._colunas(con, "equipe_sessoes") == colunas_antes and tabelas(con) == tabelas_antes
    assert not INDICES_V14 & {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert con.execute("SELECT COUNT(*) FROM equipe_sessoes").fetchone()[0] == 1  # a sessão antiga segue lá
    assert migracoes.aplicar(con) == [14, 15, 16]  # up -> down -> up


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-015 / C5: migração 15 "intenção de assinatura" (do zero e sobre um banco v14 com dados) e sua reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
def test_migracao_15_existe_tem_reversao_e_o_esquema_do_plano(tmp_path):
    assert 15 in migracoes.REVERSOES and migracoes.REVERSOES[15] == "DROP TABLE cobranca_intencoes"
    con = Banco(str(tmp_path / "zero15.db")).con  # do zero
    migracoes.aplicar(con)
    assert migracoes.versao_atual(con) == 16
    assert migracoes._colunas(con, "cobranca_intencoes") == {"id", "usuario_id", "tipo", "estado", "plano", "forma", "subscription_id",
                                                              "criada_em", "atualizada_em"}
    assert "cobranca_intencoes_usuario" in {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    con.execute("INSERT INTO cobranca_intencoes VALUES ('i1', 'u1', 'assinar', 'em_curso', 'bronze', 'pix', NULL, 1, 1)")
    for ruim in ("('i2', 'u1', 'cobrar', 'em_curso', 'bronze', 'pix', NULL, 1, 1)", "('i3', 'u1', 'assinar', 'qualquer', 'bronze', 'pix', NULL, 1, 1)"):
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(f"INSERT INTO cobranca_intencoes VALUES {ruim}")
    con.rollback()


def test_migracao_15_sobre_banco_v14_preserva_os_dados_e_desce_deixando_o_esquema_como_estava(tmp_path, monkeypatch):
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in migracoes.MIGRACOES if m[0] <= 14])
    con = Banco(str(tmp_path / "v14b.db")).con
    assert migracoes.aplicar(con)[-1] == 14
    con.execute("INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES ('u1', 'u1@exemplo.com.br', 'Ana', '52998224725', 'cus_1')")
    con.execute("INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso) VALUES ('u1', 'sub_1', 'bronze', 'pix', 'ativo')")
    con.commit()
    antes, esquema_antes = dados(con, "assinaturas"), esquema(con)
    monkeypatch.undo()
    assert migracoes.aplicar(con) == [15, 16]
    assert dados(con, "assinaturas") == antes and dados(con, "assinantes")  # nada mudou nas linhas existentes
    assert con.execute("SELECT COUNT(*) FROM cobranca_intencoes").fetchone()[0] == 0
    assert migracoes.reverter(con, ate=14) == [16, 15]
    assert migracoes.versao_atual(con) == 14 and esquema(con) == esquema_antes and dados(con, "assinaturas") == antes
    assert migracoes.aplicar(con) == [15, 16]  # up -> down -> up


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-015 / C6: migração 16 "eventos do webhook" (do zero e sobre um banco v15 com dados) e sua reversão manual.
# ---------------------------------------------------------------------------------------------------------------------
def test_migracao_16_do_zero_tem_o_esquema_do_plano_e_a_check(tmp_path):
    assert 16 in migracoes.REVERSOES
    con = Banco(str(tmp_path / "zero16.db")).con
    migracoes.aplicar(con)
    assert migracoes.versao_atual(con) == 16
    assert migracoes._colunas(con, "eventos_webhook") == {"id", "evento", "recebido_em", "situacao", "subscription_id", "tentativas", "atualizado_em"}
    assert "eventos_webhook_pendentes" in {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    con.execute("INSERT INTO eventos_webhook (id, evento) VALUES ('e1', 'X')")
    assert con.execute("SELECT situacao, tentativas FROM eventos_webhook").fetchone()[:] == ("aplicado", 0)
    for ruim in ("qualquer", ""):
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("INSERT INTO eventos_webhook (id, evento, situacao) VALUES ('e2', 'X', ?)", (ruim,))
    con.rollback()


def test_migracao_16_sobre_banco_v15_deixa_as_linhas_antigas_aplicadas_e_desce_ate_a_15(tmp_path, monkeypatch):
    monkeypatch.setattr(migracoes, "MIGRACOES", [m for m in migracoes.MIGRACOES if m[0] <= 15])
    con = Banco(str(tmp_path / "v15.db")).con
    assert migracoes.aplicar(con)[-1] == 15
    con.execute("INSERT INTO eventos_webhook (id, evento) VALUES ('antigo1', 'PAYMENT_RECEIVED'), ('antigo2', 'PAYMENT_OVERDUE')")
    con.commit()
    antes, esquema_antes = dados(con, "eventos_webhook"), esquema(con)
    monkeypatch.undo()
    assert migracoes.aplicar(con) == [16]
    linhas = con.execute("SELECT id, situacao, subscription_id, tentativas, atualizado_em FROM eventos_webhook ORDER BY id").fetchall()
    assert [tuple(l) for l in linhas] == [("antigo1", "aplicado", None, 0, None), ("antigo2", "aplicado", None, 0, None)]
    assert migracoes.reverter(con, ate=15) == [16]
    assert migracoes.versao_atual(con) == 15 and dados(con, "eventos_webhook") == antes
    if sqlite3.sqlite_version_info >= (3, 35, 0):
        assert esquema(con) == esquema_antes
    assert migracoes.aplicar(con) == [16]  # up -> down -> up
