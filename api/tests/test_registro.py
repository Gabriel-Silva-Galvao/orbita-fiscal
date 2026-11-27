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
