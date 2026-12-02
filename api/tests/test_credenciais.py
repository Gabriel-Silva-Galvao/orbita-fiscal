"""PLAN-009 / B3: credencial do plugin por plano (`app/servicos/acesso_plugin.py`), no nível de serviço (rotas = B4).

Escritos ANTES do código (vermelho esperado). Cobrem a §9.2 e a §5.1 do plano: emissão por plano (só o hash no banco,
varredura do banco e do log sem o token), a validação na ORDEM FIXA da §5.1 (inexistente = revogado = vencido com a mesma
resposta, reuso da rotação, conta suspensa, Demo encerrado com a data, plano pago sem acesso, troca de plano), a renovação
(nova funciona, antiga morre), o reuso dentro e fora da graça, a contagem de perguntas e o plano efetivo.

Relógio sempre injetado (`agora`); só e-mails @exemplo.com; chave anti-abuso fictícia só de teste.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from app import migracoes
from app.config import get_settings
from app.db import Banco
from app.servicos import acesso_plugin, demo
from app.servicos.base import Ator, ErroDeNegocio

ANTIABUSO = "chave-antiabuso-ficticia-so-de-teste-0001"
SETE_DIAS = 7 * 24 * 3600
TRINTA_DIAS = 30 * 24 * 3600
GRACA = 30  # s (GRACA_ROTACAO)
T0 = 1_800_000_000.0
MSG_INVALIDA = "Credencial inválida ou vencida. Conecte a Órbita de novo."


# ---------- ajudas ----------
@pytest.fixture
def banco(tmp_path):
    b = Banco(str(tmp_path / "cred.db"))
    with b.trava:
        migracoes.aplicar(b.con)
    return b


@pytest.fixture(autouse=True)
def _limpa_limite_por_ip():
    demo.LIMITADOR_IP.filas.clear()
    yield
    demo.LIMITADOR_IP.filas.clear()


@pytest.fixture
def ligado(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", True)


def conta(banco, uid="u1"):
    if not banco.um("SELECT 1 FROM usuarios WHERE id = ?", uid):
        banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Teste Silva', 'x')", uid, f"{uid}@exemplo.com")


def dar_plano(banco, uid="u1", plano="bronze", status="ativo"):
    conta(banco, uid)
    banco.executar(
        "INSERT OR IGNORE INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?, ?, 'Teste Silva', '52998224725', ?)",
        uid, f"{uid}@exemplo.com", f"cus_{uid}",
    )
    banco.executar(
        "INSERT OR REPLACE INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em)"
        " VALUES (?, ?, ?, 'pix', ?, '2026-11-01', '2026-11-01')",
        uid, f"sub_{uid}", plano, status,
    )


def mudar_assinatura(banco, uid="u1", **campos):
    for k, v in campos.items():
        banco.executar(f"UPDATE assinaturas SET {k} = ? WHERE usuario_id = ?", v, uid)


def preparar(banco, plano, uid="u1", agora=T0):
    """Conta com o plano pedido; "demo" ativa o Demo (precisa do fixture `ligado`)."""
    if plano == "demo":
        conta(banco, uid)
        demo.ativar(banco, Ator.cliente(uid), uid, f"{uid}@exemplo.com", "10.0.0.1", agora)
    else:
        dar_plano(banco, uid, plano)


def emitir(banco, uid="u1", ia="claude", agora=T0):
    return acesso_plugin.emitir_credencial(banco, Ator.cliente(uid), uid, ia=ia, agora=agora)


def erro(chamada, *args, **kw) -> ErroDeNegocio:
    with pytest.raises(ErroDeNegocio) as e:
        chamada(*args, **kw)
    return e.value


def trio(e: ErroDeNegocio):
    return (e.status, e.codigo, e.mensagem)


def sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def despejo(banco) -> str:
    return "\n".join(banco.con.iterdump())


def emails(banco, tipo):
    return banco.todos("SELECT destino, assunto FROM emails_saida WHERE tipo = ?", tipo)


def historico(banco, acao, uid="u1"):
    return banco.todos("SELECT ator_tipo, detalhe FROM historico_conta WHERE usuario_id = ? AND acao = ? ORDER BY id", uid, acao)


def brasilia(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone(timedelta(hours=-3))).strftime("%d/%m/%Y")


# =====================================================================================================================
# 1. Emissão por plano (RF-B08, T-09)
# =====================================================================================================================
@pytest.mark.parametrize("plano", ["demo", "bronze", "prata", "ouro"])
def test_emissao_grava_o_plano_efetivo_so_o_hash_e_a_validade_certa(banco, ligado, plano):
    preparar(banco, plano)
    token, aparelho_id = emitir(banco, agora=T0 + 10)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token), token  # secrets.token_urlsafe(32): 256 bits, sem prefixo de plano
    c = banco.um("SELECT * FROM plugin_credenciais")
    assert c["token_hash"] == sha(token) and c["aparelho_id"] == aparelho_id and c["usuario_id"] == "u1"
    assert c["plano"] == plano and c["emitida_em"] == T0 + 10 and c["revogada_em"] is None and c["motivo_revogacao"] is None
    esperado = (T0 + SETE_DIAS) if plano == "demo" else (T0 + 10 + TRINTA_DIAS)  # Demo: vence junto; pago: 30 dias
    assert c["expira_em"] == esperado
    a = banco.um("SELECT * FROM plugin_aparelhos WHERE id = ?", aparelho_id)
    assert (a["usuario_id"], a["vaga"], a["nome"], a["ia"], a["conectado_em"], a["ultimo_uso"], a["liberado_em"]) == ("u1", 1, "Claude", "claude", T0 + 10, None, None)


def test_o_formato_do_token_e_igual_em_todos_os_planos(banco, ligado):
    tokens = []
    for i, plano in enumerate(["demo", "bronze", "prata", "ouro"]):
        preparar(banco, plano, uid=f"u{i}")
        tokens.append(emitir(banco, uid=f"u{i}")[0])
    assert {len(t) for t in tokens} == {43} and len(set(tokens)) == 4
    assert not any(t.lower().startswith(p) for t in tokens for p in ("demo", "bronze", "prata", "ouro"))


def test_varredura_do_banco_e_do_log_sem_o_token_nem_o_hash_completo_nem_email_nem_ip(banco, ligado, caplog):
    caplog.set_level(logging.DEBUG)
    preparar(banco, "bronze")
    token, ap = emitir(banco, ia="claude")
    acesso_plugin.validar(banco, token, "claude", T0 + 5)
    novo = acesso_plugin.renovar(banco, token, T0 + 6)["token"]
    acesso_plugin.validar(banco, novo, "claude", T0 + 7)
    erro(acesso_plugin.validar, banco, token, "claude", T0 + 6 + GRACA + 5)  # reuso: revoga e avisa
    saida = despejo(banco)
    for t in (token, novo):
        assert t not in saida and t not in caplog.text  # nunca em claro, em lugar nenhum
        assert sha(t) in saida  # o hash é o que fica
        assert sha(t) not in caplog.text and sha(t)[:16] not in caplog.text
    for sujeira in ("u1@exemplo.com", "10.0.0.1"):
        assert sujeira not in caplog.text
    assert not any(token in h["detalhe"] or novo in h["detalhe"] for h in banco.todos("SELECT detalhe FROM historico_conta WHERE detalhe IS NOT NULL"))
    assert not any(token in str(m["mensagem"]) for m in banco.todos("SELECT mensagem FROM emails_saida"))  # nem nos e-mails


def test_emitir_exige_plano_efetivo(banco, ligado):
    conta(banco)
    e = erro(emitir, banco)
    assert (e.status, e.codigo) == (403, "sem_acesso")
    assert banco.um("SELECT 1 FROM plugin_aparelhos") is None and banco.um("SELECT 1 FROM plugin_credenciais") is None


@pytest.mark.parametrize("status", ["pendente", "suspenso", "atrasado", "cancelado", "reembolsado", "reembolso_em_analise"])
def test_emitir_com_assinatura_sem_acesso_403(banco, status):
    dar_plano(banco, status=status)
    e = erro(emitir, banco)
    assert (e.status, e.codigo) == (403, "sem_acesso")


def test_emitir_para_conta_suspensa_403_conta_suspensa(banco):
    dar_plano(banco)
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    e = erro(emitir, banco)
    assert (e.status, e.codigo) == (403, "conta_suspensa")


def test_emitir_para_outra_conta_e_recusado_pelo_ator(banco):
    dar_plano(banco, "u1"), conta(banco, "u2")
    e = erro(acesso_plugin.emitir_credencial, banco, Ator.cliente("u2"), "u1", ia="claude", agora=T0)
    assert (e.status, e.codigo) == (403, "outra_conta")
    assert banco.um("SELECT 1 FROM plugin_aparelhos") is None


def test_emitir_com_demo_vencido_ou_desligado_403(banco, ligado, monkeypatch):
    preparar(banco, "demo")
    e = erro(emitir, banco, agora=T0 + SETE_DIAS + 1)
    assert e.status == 403 and e.codigo in {"demo_encerrado", "sem_acesso"}
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    assert erro(emitir, banco, agora=T0 + 10).status == 403


@pytest.mark.parametrize("ia,nome,gravada", [("claude", "Claude", "claude"), ("chatgpt", "ChatGPT", "chatgpt"), ("copilot", "Copilot", "copilot"),
                                              ("gemini", "Gemini", "gemini"), ("outra-qualquer", "Outra IA", None), (None, "Outra IA", None)])
def test_o_rotulo_e_a_ia_da_lista_ou_outra_ia(banco, ia, nome, gravada):
    dar_plano(banco)
    _, ap = emitir(banco, ia=ia)
    a = banco.um("SELECT nome, ia FROM plugin_aparelhos WHERE id = ?", ap)
    assert a == {"nome": nome, "ia": gravada}


def test_a_conexao_nao_guarda_ip_user_agent_nem_impressao_digital(banco):
    colunas = {c[1].lower() for c in banco.con.execute("PRAGMA table_info(plugin_aparelhos)")}
    assert colunas == {"id", "usuario_id", "vaga", "nome", "ia", "conectado_em", "ultimo_uso", "liberado_em", "motivo_liberacao"}


def test_emitir_registra_conectou_aparelho_so_com_a_ia(banco):
    dar_plano(banco)
    _, ap = emitir(banco, ia="claude")
    [h] = historico(banco, "conectou_aparelho")
    assert h["ator_tipo"] == "cliente" and '"claude"' in h["detalhe"] and "@" not in h["detalhe"]


def test_aparelho_id_e_aleatorio_hex_e_nao_sequencial(banco):
    dar_plano(banco)
    ids = []
    for _ in range(2):
        ids.append(emitir(banco)[1])
    assert all(re.fullmatch(r"[0-9a-f]{16}", i) for i in ids) and len(set(ids)) == 2


# =====================================================================================================================
# 2. Plano efetivo (§3): a regra única
# =====================================================================================================================
def test_plano_efetivo_nenhum_sem_plano_nem_demo(banco, ligado):
    conta(banco)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0) is None
    assert acesso_plugin.plano_efetivo(banco, "naoexiste", T0) is None


@pytest.mark.parametrize("plano", ["bronze", "prata", "ouro"])
def test_plano_efetivo_pago_com_acesso(banco, plano):
    dar_plano(banco, plano=plano)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0).plano == plano


@pytest.mark.parametrize("status", ["pendente", "suspenso", "atrasado", "cancelado", "reembolsado", "reembolso_em_analise"])
def test_plano_efetivo_pago_sem_acesso_e_nenhum(banco, status):
    dar_plano(banco, status=status)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0) is None


def test_plano_efetivo_cancelado_a_pedido_vale_ate_acesso_ate(banco):
    dar_plano(banco)
    dia = datetime.fromtimestamp(T0).date()
    mudar_assinatura(banco, cancelada_em=dia.isoformat(), acesso_ate=(dia + timedelta(days=3)).isoformat())
    assert acesso_plugin.plano_efetivo(banco, "u1", T0).plano == "bronze"
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 5 * 86400) is None  # o relógio injetado vale também para o pago


def test_plano_efetivo_pago_prevalece_sobre_demo_vigente(banco, ligado):
    preparar(banco, "demo")
    dar_plano(banco, plano="prata")
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 10).plano == "prata"


def test_plano_efetivo_demo_so_vigente_e_habilitado(banco, ligado, monkeypatch):
    preparar(banco, "demo")
    e = acesso_plugin.plano_efetivo(banco, "u1", T0 + 10)
    assert (e.plano, e.demo_termina_em) == ("demo", T0 + SETE_DIAS)
    banco.executar("UPDATE demos SET encerrado_em = ?, motivo_fim = 'equipe'", T0 + 20)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 30) is None  # encerrado
    banco.executar("UPDATE demos SET encerrado_em = NULL, motivo_fim = NULL")
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 30) is None  # desligado


def test_plano_efetivo_conta_suspensa_e_nenhum_mesmo_com_plano(banco):
    dar_plano(banco)
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    assert acesso_plugin.plano_efetivo(banco, "u1", T0) is None


def test_limites_e_recursos_por_plano():
    assert acesso_plugin.LIMITE_APARELHOS == {"demo": 1, "bronze": 2, "prata": 2, "ouro": 2}
    assert set(acesso_plugin.RECURSOS) == {"demo", "bronze", "prata", "ouro"}
    assert acesso_plugin.RECURSOS["ouro"]["alertas_por_tema"] is True and acesso_plugin.RECURSOS["ouro"]["resumo_semanal"] is True
    for p in ("demo", "bronze", "prata"):
        assert acesso_plugin.RECURSOS[p]["alertas_por_tema"] is False and acesso_plugin.RECURSOS[p]["resumo_semanal"] is False
    assert all(r["limite_de_perguntas"] is None for r in acesso_plugin.RECURSOS.values())  # DN-07: "a definir", nenhum número inventado
    assert acesso_plugin.RECURSOS["demo"]["bases"] == "todas"
    assert (acesso_plugin.CREDENCIAL_DIAS, acesso_plugin.GRACA_ROTACAO, acesso_plugin.APARELHO_PARADO_DIAS) == (30, 30, 30)
    assert (acesso_plugin.LIBERACOES_MAX, acesso_plugin.LIBERACOES_JANELA) == (3, 30 * 86400)


# =====================================================================================================================
# 3. Validação: a ordem fixa da §5.1
# =====================================================================================================================
def test_passo_7_ok_devolve_o_contrato_sem_email_nem_nome(banco):
    dar_plano(banco, plano="prata")
    token, ap = emitir(banco, agora=T0)
    r = acesso_plugin.validar(banco, token, "claude", T0 + 5)
    assert set(r) == {"plano", "recursos", "expira_em", "aparelho_id"}
    assert (r["plano"], r["aparelho_id"], r["expira_em"]) == ("prata", ap, T0 + TRINTA_DIAS)
    assert r["recursos"] == acesso_plugin.RECURSOS["prata"]
    assert "exemplo.com" not in repr(r) and "Teste" not in repr(r)


def test_passo_1_inexistente_revogado_e_vencido_tem_exatamente_a_mesma_resposta(banco):
    dar_plano(banco)
    t_revogado, ap1 = emitir(banco, agora=T0)
    t_vencido, _ = emitir(banco, agora=T0)
    acesso_plugin.liberar_aparelho(banco, Ator.cliente("u1"), "u1", ap1, T0 + 1)
    respostas = [
        erro(acesso_plugin.validar, banco, t, "claude", T0 + TRINTA_DIAS + 5)
        for t in ("nunca-existiu-" + "x" * 29, t_revogado, t_vencido)
    ]
    assert {trio(r) for r in respostas} == {(401, "token_invalido", MSG_INVALIDA)}


@pytest.mark.parametrize("lixo", ["", " ", "a", "a" * 500, "\x00", "../../etc/passwd", "' OR '1'='1"])
def test_token_de_lixo_e_401_token_invalido_sem_excecao_inesperada(banco, lixo):
    dar_plano(banco)
    assert trio(erro(acesso_plugin.validar, banco, lixo, "claude", T0)) == (401, "token_invalido", MSG_INVALIDA)


def test_token_que_nao_e_texto_e_401(banco):
    for t in (None, 123, b"x", ["a"]):
        assert erro(acesso_plugin.validar, banco, t, "claude", T0).status == 401


def test_passo_1_vence_o_passo_3_revogado_em_conta_suspensa_responde_401_e_nao_403(banco):
    dar_plano(banco)
    token, ap = emitir(banco)
    acesso_plugin.liberar_aparelho(banco, Ator.cliente("u1"), "u1", ap, T0 + 1)
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 2).status == 401  # sem oráculo sobre a conta


def test_passo_3_conta_suspensa_403(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    e = erro(acesso_plugin.validar, banco, token, "claude", T0 + 1)
    assert (e.status, e.codigo) == (403, "conta_suspensa")
    banco.executar("UPDATE usuarios SET situacao = 'ativa' WHERE id = 'u1'")
    assert acesso_plugin.validar(banco, token, "claude", T0 + 2)["plano"] == "bronze"  # reativada: volta sem reemitir


def test_passo_3_vence_o_5_conta_suspensa_e_sem_acesso_responde_conta_suspensa(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    mudar_assinatura(banco, status_acesso="atrasado")
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 1).codigo == "conta_suspensa"


def test_passo_3_conta_excluida_com_credencial_viva_e_401(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    banco.executar("DELETE FROM usuarios WHERE id = 'u1'")
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 1).status == 401


def test_passo_4_demo_vencido_403_demo_encerrado_na_hora_com_a_data_de_brasilia(banco, ligado):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    e = erro(acesso_plugin.validar, banco, token, "claude", T0 + SETE_DIAS + 1)  # rotina ainda não rodou
    assert (e.status, e.codigo) == (403, "demo_encerrado")
    assert e.mensagem == f"Seu Demo da Órbita terminou em {brasilia(T0 + SETE_DIAS)}. Para continuar, escolha um plano em orbitafiscal.com.br/planos."


def test_passo_4_um_segundo_antes_do_fim_ainda_vale_e_no_instante_do_fim_nao(banco, ligado):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    assert acesso_plugin.validar(banco, token, "claude", T0 + SETE_DIAS - 1)["plano"] == "demo"
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + SETE_DIAS).codigo == "demo_encerrado"


def test_passo_4_demo_encerrado_pela_equipe_ou_prazo_tambem_403_demo_encerrado(banco, ligado):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    banco.executar("UPDATE demos SET encerrado_em = ?, motivo_fim = 'equipe'", T0 + 20)
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 30).codigo == "demo_encerrado"


def test_passo_4_demo_desligado_nega_sem_mentir_a_data(banco, ligado, monkeypatch):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    e = erro(acesso_plugin.validar, banco, token, "claude", T0 + 30)
    assert e.status == 403 and e.codigo == "sem_acesso"
    monkeypatch.setattr(get_settings(), "demo_habilitado", True)
    assert acesso_plugin.validar(banco, token, "claude", T0 + 31)["plano"] == "demo"  # ligar de novo restabelece


def test_passo_4_vence_o_5_demo_vencido_e_sem_assinatura_diz_demo_encerrado_nao_sem_acesso(banco, ligado):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + SETE_DIAS + 99).codigo == "demo_encerrado"


@pytest.mark.parametrize(
    "status,trecho",
    [
        ("atrasado", "pagamento"),
        ("suspenso", "pagamento"),
        ("pendente", "pagamento"),
        ("reembolso_em_analise", "reembolso"),
        ("cancelado", "encerrada"),
        ("reembolsado", "encerrada"),
    ],
)
def test_passo_5_pago_sem_acesso_403_com_o_motivo_em_linguagem_do_cliente(banco, status, trecho):
    dar_plano(banco)
    token, _ = emitir(banco)
    mudar_assinatura(banco, status_acesso=status)
    e = erro(acesso_plugin.validar, banco, token, "claude", T0 + 1)
    assert (e.status, e.codigo) == (403, "sem_acesso")
    assert trecho in e.mensagem.lower() and "u1" not in e.mensagem


def test_passo_5_volta_a_valer_quando_o_pagamento_e_regularizado(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    mudar_assinatura(banco, status_acesso="suspenso")
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 1).codigo == "sem_acesso"
    mudar_assinatura(banco, status_acesso="ativo")
    assert acesso_plugin.validar(banco, token, "claude", T0 + 2)["plano"] == "bronze"


def test_passo_5_vence_o_6_sem_acesso_e_plano_trocado_diz_sem_acesso(banco):
    dar_plano(banco, plano="bronze")
    token, _ = emitir(banco)
    mudar_assinatura(banco, plano="prata", status_acesso="atrasado")
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 1).codigo == "sem_acesso"


def test_passo_6_troca_de_plano_demo_para_pago_401_token_desatualizado(banco, ligado):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    assert acesso_plugin.validar(banco, token, "claude", T0 + 11)["plano"] == "demo"
    dar_plano(banco, plano="bronze")
    e = erro(acesso_plugin.validar, banco, token, "claude", T0 + 12)
    assert (e.status, e.codigo) == (401, "token_desatualizado")


@pytest.mark.parametrize("de,para", [("bronze", "prata"), ("bronze", "ouro"), ("prata", "ouro")])
def test_passo_6_upgrade_invalida_a_credencial_antiga(banco, de, para):
    dar_plano(banco, plano=de)
    token, _ = emitir(banco)
    mudar_assinatura(banco, plano=para)
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 1).codigo == "token_desatualizado"


def test_passo_6_o_token_desatualizado_nao_e_revogado_nem_o_aparelho_liberado(banco):
    dar_plano(banco, plano="bronze")
    token, ap = emitir(banco)
    mudar_assinatura(banco, plano="prata")
    erro(acesso_plugin.validar, banco, token, "claude", T0 + 1)
    assert banco.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", ap)["liberado_em"] is None
    mudar_assinatura(banco, plano="bronze")  # voltou: a credencial segue valendo
    assert acesso_plugin.validar(banco, token, "claude", T0 + 2)["plano"] == "bronze"


def test_passo_7_ultimo_uso_so_grava_uma_vez_por_minuto(banco):
    dar_plano(banco)
    token, ap = emitir(banco, agora=T0)

    def ultimo():
        return banco.um("SELECT ultimo_uso FROM plugin_aparelhos WHERE id = ?", ap)["ultimo_uso"]

    assert ultimo() is None
    acesso_plugin.validar(banco, token, "claude", T0 + 100)
    assert ultimo() == T0 + 100
    acesso_plugin.validar(banco, token, "claude", T0 + 130)  # dentro dos 60 s: sem escrita
    assert ultimo() == T0 + 100
    acesso_plugin.validar(banco, token, "claude", T0 + 161)
    assert ultimo() == T0 + 161


def test_passo_7_a_contagem_de_perguntas_segue_em_plugin_uso_ia_e_plugin_conexoes(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    acesso_plugin.validar(banco, token, "claude", T0 + 1)
    acesso_plugin.validar(banco, token, "claude", T0 + 2)
    acesso_plugin.validar(banco, token, "ia-desconhecida", T0 + 3)
    acesso_plugin.validar(banco, token, None, T0 + 4)
    uso = {r["ia"]: r["perguntas"] for r in banco.todos("SELECT ia, perguntas FROM plugin_uso_ia WHERE usuario_id = 'u1'")}
    assert uso == {"claude": 2, "outra": 2}
    assert banco.um("SELECT ia FROM plugin_conexoes WHERE usuario_id = 'u1'")["ia"] == "claude"


def test_a_pergunta_recusada_nao_conta(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    mudar_assinatura(banco, status_acesso="suspenso")
    erro(acesso_plugin.validar, banco, token, "claude", T0 + 1)
    assert banco.um("SELECT 1 FROM plugin_uso_ia") is None


def test_validar_faz_no_maximo_poucas_consultas(banco):
    """RNF-02: até 3 consultas indexadas e 1 escrita por minuto por credencial (a contagem de perguntas é o passo 7)."""
    dar_plano(banco)
    token, _ = emitir(banco)
    consultas = []
    banco.con.set_trace_callback(lambda sql: consultas.append(sql) if sql.lstrip().upper().startswith("SELECT") else None)
    acesso_plugin.validar(banco, token, "claude", T0 + 100)
    banco.con.set_trace_callback(None)
    assert len(consultas) <= 5, consultas  # credencial+aparelho, situação da conta, e as leituras de registrar_conexao


# =====================================================================================================================
# 4. Renovação (rotação, RF-B10)
# =====================================================================================================================
def test_renovar_devolve_token_novo_no_mesmo_aparelho_e_a_antiga_morre(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco, agora=T0)
    r = acesso_plugin.renovar(banco, antigo, T0 + 100)
    assert set(r) == {"token", "expira_em"} and r["token"] != antigo and re.fullmatch(r"[A-Za-z0-9_-]{43}", r["token"])
    assert r["expira_em"] == T0 + 100 + TRINTA_DIAS
    assert acesso_plugin.validar(banco, r["token"], "claude", T0 + 101)["aparelho_id"] == ap  # nova funciona
    assert erro(acesso_plugin.validar, banco, antigo, "claude", T0 + 102).status == 401  # antiga morre
    velha = banco.um("SELECT revogada_em, motivo_revogacao FROM plugin_credenciais WHERE token_hash = ?", sha(antigo))
    assert velha == {"revogada_em": T0 + 100, "motivo_revogacao": "rotacao"}
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais WHERE aparelho_id = ? AND revogada_em IS NULL", ap)["n"] == 1
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_aparelhos")["n"] == 1  # a rotação não ocupa outra vaga


def test_a_credencial_renovada_usa_o_plano_efetivo_atual_e_so_o_hash_fica(banco):
    dar_plano(banco, plano="bronze")
    antigo, ap = emitir(banco)
    r = acesso_plugin.renovar(banco, antigo, T0 + 10)
    nova = banco.um("SELECT plano, emitida_em FROM plugin_credenciais WHERE token_hash = ?", sha(r["token"]))
    assert nova == {"plano": "bronze", "emitida_em": T0 + 10}
    assert r["token"] not in despejo(banco)


def test_renovar_credencial_do_demo_vence_junto_com_o_demo(banco, ligado):
    preparar(banco, "demo")
    antigo, _ = emitir(banco, agora=T0 + 10)
    r = acesso_plugin.renovar(banco, antigo, T0 + 5000)
    assert r["expira_em"] == T0 + SETE_DIAS


def test_renovar_dentro_da_graca_a_antiga_da_401_sem_revogar_o_aparelho(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco, agora=T0)
    nova = acesso_plugin.renovar(banco, antigo, T0 + 100)["token"]
    for dt in (1, 15, GRACA):  # resposta perdida / corrida do cliente: a antiga ainda aparece
        e = erro(acesso_plugin.validar, banco, antigo, "claude", T0 + 100 + dt)
        assert trio(e) == (401, "token_invalido", MSG_INVALIDA)
    assert banco.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", ap)["liberado_em"] is None
    assert acesso_plugin.validar(banco, nova, "claude", T0 + 100 + GRACA + 1)["aparelho_id"] == ap  # a nova segue viva
    assert emails(banco, "credencial_reutilizada") == [] and historico(banco, "credencial_reutilizada") == []


def test_renovar_de_novo_com_a_antiga_dentro_da_graca_401_e_nao_gira_outra(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco)
    acesso_plugin.renovar(banco, antigo, T0 + 100)
    e = erro(acesso_plugin.renovar, banco, antigo, T0 + 101)
    assert (e.status, e.codigo) == (401, "token_invalido")
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais WHERE aparelho_id = ?", ap)["n"] == 2


def test_reuso_fora_da_graca_revoga_o_aparelho_registra_historico_e_enfileira_email(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco, agora=T0)
    nova = acesso_plugin.renovar(banco, antigo, T0 + 100)["token"]
    e = erro(acesso_plugin.validar, banco, antigo, "claude", T0 + 100 + GRACA + 1)  # o atacante guardou a antiga
    assert trio(e) == (401, "token_invalido", MSG_INVALIDA)  # ao atacante: a mesma resposta de sempre
    a = banco.um("SELECT liberado_em, motivo_liberacao FROM plugin_aparelhos WHERE id = ?", ap)
    assert a == {"liberado_em": T0 + 100 + GRACA + 1, "motivo_liberacao": "reuso_de_credencial"}
    viva = banco.um("SELECT revogada_em, motivo_revogacao FROM plugin_credenciais WHERE token_hash = ?", sha(nova))
    assert viva == {"revogada_em": T0 + 100 + GRACA + 1, "motivo_revogacao": "reuso"}  # a credencial nova também morre
    assert erro(acesso_plugin.validar, banco, nova, "claude", T0 + 100 + GRACA + 2).status == 401
    [h] = historico(banco, "credencial_reutilizada")
    assert h["ator_tipo"] == "sistema" and antigo not in (h["detalhe"] or "") and nova not in (h["detalhe"] or "")
    [m] = emails(banco, "credencial_reutilizada")
    assert m["destino"] == "u1@exemplo.com"


def test_reuso_repetido_nao_repete_historico_nem_email(banco):
    dar_plano(banco)
    antigo, _ = emitir(banco)
    acesso_plugin.renovar(banco, antigo, T0 + 100)
    for dt in (60, 61, 120):
        erro(acesso_plugin.validar, banco, antigo, "claude", T0 + 100 + dt)
    assert len(historico(banco, "credencial_reutilizada")) == 1 and len(emails(banco, "credencial_reutilizada")) == 1


def test_o_reuso_pela_renovacao_tambem_revoga(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco)
    acesso_plugin.renovar(banco, antigo, T0 + 100)
    e = erro(acesso_plugin.renovar, banco, antigo, T0 + 100 + GRACA + 5)
    assert (e.status, e.codigo) == (401, "token_invalido")
    assert banco.um("SELECT motivo_liberacao FROM plugin_aparelhos WHERE id = ?", ap)["motivo_liberacao"] == "reuso_de_credencial"


def test_credencial_rotacionada_e_vencida_nao_conta_como_reuso(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco)
    acesso_plugin.renovar(banco, antigo, T0 + 100)
    erro(acesso_plugin.validar, banco, antigo, "claude", T0 + 100 + TRINTA_DIAS + 99)  # a antiga venceria de qualquer modo (passo 1)
    assert banco.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", ap)["liberado_em"] is None


def test_renovar_pago_vencido_401_e_antes_do_vencimento_estende(banco):
    dar_plano(banco)
    token, _ = emitir(banco, agora=T0)
    assert erro(acesso_plugin.renovar, banco, token, T0 + TRINTA_DIAS + 1).status == 401
    outro, _ = emitir(banco, agora=T0)
    r = acesso_plugin.renovar(banco, outro, T0 + TRINTA_DIAS - 10)
    assert r["expira_em"] == T0 + TRINTA_DIAS - 10 + TRINTA_DIAS


def test_renovar_com_troca_de_plano_401_token_desatualizado(banco, ligado):
    preparar(banco, "demo")
    token, _ = emitir(banco, agora=T0 + 10)
    dar_plano(banco, plano="bronze")
    e = erro(acesso_plugin.renovar, banco, token, T0 + 20)
    assert (e.status, e.codigo) == (401, "token_desatualizado")
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais")["n"] == 1  # nada girou


def test_renovar_conta_suspensa_403_e_demo_vencido_403_sem_girar(banco, ligado):
    dar_plano(banco, "u1")
    t_pago, _ = emitir(banco, "u1")
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    assert erro(acesso_plugin.renovar, banco, t_pago, T0 + 5).codigo == "conta_suspensa"
    preparar(banco, "demo", uid="u2")
    t_demo, _ = emitir(banco, "u2", agora=T0 + 10)
    assert erro(acesso_plugin.renovar, banco, t_demo, T0 + SETE_DIAS + 1).codigo == "demo_encerrado"
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais")["n"] == 2


def test_renovar_token_desconhecido_401(banco):
    assert erro(acesso_plugin.renovar, banco, "nunca-existiu-" + "x" * 29, T0).codigo == "token_invalido"


def test_duas_renovacoes_simultaneas_em_dois_bancos_so_uma_gira(banco, tmp_path):
    dar_plano(banco)
    antigo, ap = emitir(banco)
    bancos = [banco, Banco(str(tmp_path / "cred.db"))]
    barreira = threading.Barrier(2)
    saidas: list = [None, None]

    def roda(i):
        barreira.wait(10)
        try:
            saidas[i] = acesso_plugin.renovar(bancos[i], antigo, T0 + 100)
        except BaseException as e:  # noqa: BLE001
            saidas[i] = e

    ts = [threading.Thread(target=roda, args=(i,)) for i in range(2)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    ok = [s for s in saidas if isinstance(s, dict)]
    falhas = [s for s in saidas if isinstance(s, ErroDeNegocio)]
    assert len(ok) == 1 and len(falhas) == 1, saidas
    assert (falhas[0].status, falhas[0].codigo) in {(401, "token_invalido"), (409, "renovacao_em_andamento")}
    assert banco.um("SELECT liberado_em FROM plugin_aparelhos WHERE id = ?", ap)["liberado_em"] is None  # a graça não revoga
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais WHERE aparelho_id = ? AND revogada_em IS NULL", ap)["n"] == 1
    assert acesso_plugin.validar(banco, ok[0]["token"], "claude", T0 + 101)["aparelho_id"] == ap


def test_a_rotacao_e_atomica_se_a_gravacao_da_nova_falhar_a_antiga_continua_valendo(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco)
    banco.executar(  # DDL não aceita parâmetros: o instante entra como literal numérico fixo do teste
        f"CREATE TRIGGER cred_falha BEFORE INSERT ON plugin_credenciais WHEN new.emitida_em = {T0 + 100!r} "
        "BEGIN SELECT RAISE(ABORT, 'falha de teste'); END"
    )
    with pytest.raises(Exception):
        acesso_plugin.renovar(banco, antigo, T0 + 100)
    assert banco.um("SELECT revogada_em FROM plugin_credenciais WHERE token_hash = ?", sha(antigo))["revogada_em"] is None
    assert acesso_plugin.validar(banco, antigo, "claude", T0 + 101)["aparelho_id"] == ap
