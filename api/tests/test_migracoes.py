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

    monkeypatch.setattr(migracoes, "MIGRACOES", completas)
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
