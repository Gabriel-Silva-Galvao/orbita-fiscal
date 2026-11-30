"""Passo 5 da preparação: fila de e-mail e rotinas agendadas."""
from __future__ import annotations

import time

from app import rotinas
from app.correio import texto_simples
from app.servicos import emails
from tests.conftest import entrar


def _msg(para="ana@exemplo.test"):
    return texto_simples(para, "Assunto", "Corpo")


def test_falha_fica_pendente_e_a_rotina_repete_com_espera(api):
    _, _, banco = api
    assert emails.enviar_agora(banco, _msg(), "teste", enviar=lambda m: False) is False
    l = banco.um("SELECT * FROM emails_saida")
    assert l["situacao"] == "pendente" and l["tentativas"] == 1 and l["mensagem"]
    agora = time.time()
    # antes da hora da próxima tentativa, nada
    assert emails.enviar_pendentes(banco, enviar=lambda m: True, agora=agora + 10) == {"enviados": 0, "falhas": 0}
    saidos = []
    r = emails.enviar_pendentes(banco, enviar=lambda m: saidos.append(m) or True, agora=agora + 61)
    assert r == {"enviados": 1, "falhas": 0} and saidos[0]["To"] == "ana@exemplo.test"
    l = banco.um("SELECT situacao, tentativas, mensagem FROM emails_saida")
    assert l == {"situacao": "enviado", "tentativas": 2, "mensagem": None}  # enviado: o corpo não fica guardado


def test_desiste_depois_de_5_tentativas(api):
    _, _, banco = api
    emails.enviar_agora(banco, _msg(), "teste", enviar=lambda m: False)
    agora = time.time()
    for _ in range(10):
        agora += 2 * 3600
        emails.enviar_pendentes(banco, enviar=lambda m: False, agora=agora)
    l = banco.um("SELECT situacao, tentativas, mensagem FROM emails_saida")
    assert l == {"situacao": "falhou", "tentativas": 5, "mensagem": None}


def test_sem_smtp_fica_pendente_sem_gastar_tentativa(api):
    _, _, banco = api
    assert emails.enviar_agora(banco, _msg(), "teste") is False
    assert emails.enviar_pendentes(banco)["sem_smtp"] is True
    assert banco.um("SELECT situacao, tentativas FROM emails_saida") == {"situacao": "pendente", "tentativas": 0}


def test_codigo_e_registrado_sem_o_codigo(api, monkeypatch):
    from app import auth

    http, _, banco = api
    caixa = {}
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: caixa.__setitem__(email, codigo))
    http.post("/auth/cadastro", json={"nome": "Ana", "email": "ana@exemplo.test", "senha": "senha-forte-1"})
    codigo = caixa["ana@exemplo.test"]
    l = banco.um("SELECT * FROM emails_saida")
    assert l["tipo"].startswith("codigo:") and l["situacao"] == "direto" and l["mensagem"] is None
    assert codigo not in str(l)


def test_rotinas_rodam_no_intervalo_e_com_trava(api):
    _, _, banco = api
    agora = time.time()
    feito = rotinas.rodar(banco, agora=agora)
    assert set(feito) == {"emails", "online", "reembolsos", "limpeza"}
    assert rotinas.rodar(banco, agora=agora + 30) == {}  # nenhuma venceu
    assert set(rotinas.rodar(banco, agora=agora + 61)) == {"emails"}
    # outra execução segurando a trava: esta não roda
    banco.executar("UPDATE rotinas_trava SET dono='outro', ate=? WHERE id=1", agora + 9999)
    assert rotinas.rodar(banco, agora=agora + 400) == {"ocupado": True}


def test_contar_online_e_limpeza(api):
    http, _, banco = api
    entrar(http, banco)
    assert http.get("/auth/sessao").status_code == 200
    agora = time.time()
    assert rotinas.contar_online(banco, agora)["online"] == 1
    assert rotinas.contar_online(banco, agora + 3600)["online"] == 0
    banco.executar("INSERT INTO online_contagens (momento, quantos) VALUES (?, 3)", int(agora - 100 * 86400))
    banco.executar("INSERT INTO sessoes (id, token_hash, usuario_id, expira) VALUES ('velha', 'h', 'u1', 1)")
    feito = rotinas.limpeza(banco, agora)
    assert feito["online"] == 1 and feito["sessoes"] >= 1
    assert banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE id='velha'")["n"] == 0
