"""Histórico da conta e auditoria só de inserção (preparação para suporte e admin, passo 4)."""
from __future__ import annotations

import sqlite3

import pytest

from app.servicos import assinaturas, contas, registro
from app.servicos.base import Ator, ErroDeNegocio
from tests.test_billing import assinar, confirmar, entrar

EQUIPE = Ator("equipe", "e1", papel="financeiro", motivo="pedido no chamado 1042")


def acoes(banco, uid="u1"):
    return [(h["acao"], h["ator_tipo"]) for h in reversed(registro.historico(banco, uid))]


def test_historico_conta_quem_fez_cada_mudanca(api):
    http, _, banco = api
    entrar(http, banco)
    r = assinar(http, "pix")
    confirmar(http, r.json()["cobrancas"][0]["id"])  # o webhook libera (sistema)
    http.put("/billing/assinatura/forma", json={"forma": "boleto"})
    assinaturas.cancelar(banco, http.app.state.asaas, EQUIPE, "u1")
    assert acoes(banco) == [
        ("assinou", "cliente"),
        ("situacao_da_assinatura", "sistema"),
        ("trocou_forma", "cliente"),
        ("cancelou", "equipe"),
    ]
    ultimo = registro.historico(banco, "u1")[0]
    assert ultimo["ator_id"] == "e1"


def test_acao_que_falha_nao_entra_no_historico(api):
    http, _, banco = api
    entrar(http, banco)
    assinar(http, "pix")
    assert http.put("/billing/assinatura/plano", json={"plano": "bronze"}).status_code == 409
    assert [a for a, _ in acoes(banco)] == ["assinou"]


def test_so_acoes_da_equipe_vao_para_a_auditoria_com_motivo(api):
    http, _, banco = api
    entrar(http, banco)
    contas.trocar_nome(banco, Ator.cliente("u1"), "u1", "Ana Lima")  # cliente: histórico sim, auditoria não
    contas.suspender(banco, EQUIPE, "u1", "Uso indevido")
    linhas = banco.todos("SELECT equipe_id, papel, acao, alvo_tipo, alvo_id, motivo FROM auditoria ORDER BY id")
    assert [l["acao"] for l in linhas] == ["suspendeu_conta", "encerrou_sessoes"]
    assert linhas[0] == {"equipe_id": "e1", "papel": "financeiro", "acao": "suspendeu_conta", "alvo_tipo": "conta",
                         "alvo_id": "u1", "motivo": "pedido no chamado 1042"}
    with pytest.raises(ErroDeNegocio) as e:
        contas.reativar(banco, Ator("equipe", "e1", papel="admin"), "u1", "resolvido")  # equipe sem motivo no ator
    assert e.value.codigo == "motivo_obrigatorio"
    assert contas.situacao(banco, "u1") == "suspensa"  # e a ação não aconteceu


def test_auditoria_nao_se_edita_nem_se_apaga(api):
    http, _, banco = api
    entrar(http, banco)
    contas.suspender(banco, EQUIPE, "u1", "teste")
    with pytest.raises(sqlite3.IntegrityError):
        banco.executar("UPDATE auditoria SET motivo = 'outro'")
    with pytest.raises(sqlite3.IntegrityError):
        banco.executar("DELETE FROM auditoria")
    assert registro.conferir_auditoria(banco) is None


def test_cadeia_de_hashes_aponta_a_linha_alterada(api):
    http, _, banco = api
    entrar(http, banco)
    contas.suspender(banco, EQUIPE, "u1", "teste")
    contas.reativar(banco, EQUIPE, "u1", "resolvido")
    # Alguém com acesso ao arquivo tira o gatilho e muda o motivo da segunda linha.
    banco.executar("DROP TRIGGER auditoria_sem_edicao")
    alvo = banco.todos("SELECT id FROM auditoria ORDER BY id")[1]["id"]
    banco.executar("UPDATE auditoria SET motivo = 'outro motivo' WHERE id = ?", alvo)
    assert registro.conferir_auditoria(banco) == alvo


# ---------- PLAN-010 F0-T2 (RF-02): a auditoria na mesma transação da ação ----------
def _contar(banco, tabela):
    return banco.um(f"SELECT COUNT(*) AS n FROM {tabela}")["n"]


def test_registrar_falha_no_historico_desfaz_a_auditoria(api):
    http, _, banco = api
    entrar(http, banco)
    antes_a, antes_h = _contar(banco, "auditoria"), _contar(banco, "historico_conta")
    banco.executar(
        "CREATE TRIGGER teste_historico_falha BEFORE INSERT ON historico_conta WHEN new.acao = 'acao_de_teste' "
        "BEGIN SELECT RAISE(ABORT, 'falha simulada'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        registro.registrar(banco, EQUIPE, "u1", "acao_de_teste")
    assert _contar(banco, "auditoria") == antes_a  # nenhuma ação sem auditoria, nenhuma auditoria sem ação
    assert _contar(banco, "historico_conta") == antes_h
    assert not banco.con.in_transaction


def test_registrar_falha_na_auditoria_nao_deixa_historico(api):
    http, _, banco = api
    entrar(http, banco)
    antes_a, antes_h = _contar(banco, "auditoria"), _contar(banco, "historico_conta")
    banco.executar(
        "CREATE TRIGGER teste_auditoria_falha BEFORE INSERT ON auditoria WHEN new.acao = 'acao_de_teste' "
        "BEGIN SELECT RAISE(ABORT, 'falha simulada'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        registro.registrar(banco, EQUIPE, "u1", "acao_de_teste")
    assert _contar(banco, "auditoria") == antes_a
    assert _contar(banco, "historico_conta") == antes_h


def test_registrar_grava_historico_e_auditoria_juntos(api):
    http, _, banco = api
    entrar(http, banco)
    antes_a, antes_h = _contar(banco, "auditoria"), _contar(banco, "historico_conta")
    registro.registrar(banco, EQUIPE, "u1", "acao_de_teste", {"a": 1})
    assert _contar(banco, "auditoria") == antes_a + 1
    assert _contar(banco, "historico_conta") == antes_h + 1
    assert not banco.con.in_transaction
    assert registro.conferir_auditoria(banco) is None


def test_auditar_dentro_de_transacao_aberta_levanta_e_nao_confirma_o_trabalho_de_fora(api):
    http, _, banco = api
    entrar(http, banco)
    antes_a, antes_h = _contar(banco, "auditoria"), _contar(banco, "historico_conta")
    with banco.trava:
        banco.con.execute("BEGIN IMMEDIATE")
        banco.con.execute("INSERT INTO historico_conta (usuario_id, ator_tipo, acao) VALUES ('u1', 'sistema', 'de_fora')")
        with pytest.raises(RuntimeError):
            registro.auditar(banco, EQUIPE, "acao_de_teste", "conta", "u1")
        with pytest.raises(RuntimeError):
            registro.registrar(banco, EQUIPE, "u1", "acao_de_teste")
        assert banco.con.in_transaction  # nada foi confirmado nem desfeito por baixo dos panos
        banco.con.rollback()
    assert _contar(banco, "historico_conta") == antes_h
    assert _contar(banco, "auditoria") == antes_a


def test_auditar_em_fora_de_transacao_levanta(api):
    http, _, banco = api
    entrar(http, banco)
    assert not banco.con.in_transaction
    with pytest.raises(RuntimeError):
        registro.auditar_em(banco.con, equipe_id="e1", papel="financeiro", acao="x", alvo_tipo="conta", alvo_id="u1",
                            motivo="pedido no chamado 1042", ip=None, aparelho=None)
    assert _contar(banco, "auditoria") == 0


def test_auditar_em_na_transacao_do_chamador_encadeia_e_so_vale_com_o_commit(api):
    from app.db import transacao

    http, _, banco = api
    entrar(http, banco)
    with pytest.raises(ZeroDivisionError):
        with transacao(banco) as con:
            registro.auditar_em(con, equipe_id="e1", papel="admin", acao="x", alvo_tipo=None, alvo_id=None,
                                motivo="teste", ip="127.0.0.1", aparelho="a1")
            1 / 0
    assert _contar(banco, "auditoria") == 0
    for acao in ("x", "y"):
        with transacao(banco) as con:
            registro.auditar_em(con, equipe_id="e1", papel="admin", acao=acao, alvo_tipo=None, alvo_id=None,
                                motivo="teste", ip=None, aparelho=None)
    linhas = banco.todos("SELECT hash_anterior, hash FROM auditoria ORDER BY id")
    assert linhas[0]["hash_anterior"] == "" and linhas[1]["hash_anterior"] == linhas[0]["hash"]
    assert registro.conferir_auditoria(banco) is None


def test_cadeia_gravada_antes_da_mudanca_continua_conferindo(api):
    """Cadeia montada à mão com o formato antigo (campos unidos por \\x1f, sha256), sem usar o código novo."""
    import hashlib

    http, _, banco = api
    entrar(http, banco)
    anterior = ""
    for i, acao in enumerate(("suspendeu_conta", "reativou_conta", "encerrou_sessoes")):
        quando = f"2026-11-2{i} 10:00:00"
        campos = [anterior, quando, "e1", "admin", acao, "conta", "u1", "motivo antigo", "", ""]
        h = hashlib.sha256("\x1f".join(campos).encode()).hexdigest()
        banco.executar(
            "INSERT INTO auditoria (quando, equipe_id, papel, acao, alvo_tipo, alvo_id, motivo, ip, aparelho, hash_anterior, hash) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            quando, "e1", "admin", acao, "conta", "u1", "motivo antigo", None, None, anterior, h,
        )
        anterior = h
    assert registro.conferir_auditoria(banco) is None
    registro.auditar(banco, EQUIPE, "nova_acao", "conta", "u1")  # a linha nova continua a cadeia antiga
    assert banco.todos("SELECT hash_anterior FROM auditoria ORDER BY id DESC LIMIT 1")[0]["hash_anterior"] == anterior
    assert registro.conferir_auditoria(banco) is None
