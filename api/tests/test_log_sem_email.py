"""ARES-QA-041 (REVIEW-014 / PLAN-009-REMEDIATION R3): nenhum endereço de e-mail de cliente vai para o log.

Captura em DEBUG e olha tudo o que o `caplog` guarda: mensagem formatada, `exc_text` e o traceback (`SMTPRecipientsRefused`
carrega o endereço no texto da exceção). Só e-mails @exemplo.com.
"""
from __future__ import annotations

import logging
import smtplib

import pytest

from app import correio, migracoes
from app.config import get_settings
from app.db import Banco
from app.servicos import emails

DESTINO = "cliente.sigiloso@exemplo.com"
ANTIGO = "antigo.sigiloso@exemplo.com"
NOVO = "novo.sigiloso@exemplo.com"
PARTES = ("sigiloso", "@exemplo.com")


def _tudo_o_que_foi_logado(caplog) -> str:
    """Texto formatado + `exc_text` + traceback de cada registro (o `caplog.text` já inclui o traceback)."""
    partes = [caplog.text]
    for r in caplog.records:
        partes.append(r.getMessage())
        partes.append(r.exc_text or "")
        if r.exc_info:
            import traceback

            partes.append("".join(traceback.format_exception(*r.exc_info)))
    return "\n".join(partes)


def _sem_endereco(caplog, *enderecos):
    saida = _tudo_o_que_foi_logado(caplog)
    for e in enderecos:
        assert e not in saida
    for p in PARTES:
        assert p not in saida
    return saida


@pytest.fixture(autouse=True)
def _debug(caplog):
    caplog.set_level(logging.DEBUG)


@pytest.fixture
def banco(tmp_path):
    b = Banco(str(tmp_path / "log.db"))
    with b.trava:
        migracoes.aplicar(b.con)
    return b


class _SmtpQueRecusa:
    """Troca de `smtplib.SMTP` que recusa o destinatário e carrega o endereço na exceção, como o servidor de verdade."""

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, **k):
        pass

    def login(self, *a):
        pass

    def send_message(self, msg, to_addrs=None, **k):
        raise smtplib.SMTPRecipientsRefused({to_addrs[0]: (550, b"mailbox unavailable")})


def test_falha_smtp_nao_loga_endereco(monkeypatch, caplog):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.exemplo.test")
    monkeypatch.setattr(s, "smtp_ssl", False)
    monkeypatch.setattr(s, "smtp_user", "")
    monkeypatch.setattr(correio.smtplib, "SMTP", _SmtpQueRecusa)
    assert correio.enviar(correio.montar(DESTINO, "123456")) is False
    saida = _sem_endereco(caplog, DESTINO)
    assert "SMTPRecipientsRefused" in saida  # o diagnóstico útil (tipo da falha) continua
    assert all(r.exc_info is None for r in caplog.records)  # sem traceback


@pytest.mark.parametrize("destino", [f"{DESTINO},vitima.sigilosa@exemplo.com", "sigiloso-sem-arroba"])
def test_destino_recusado_nao_loga_endereco(caplog, destino):
    assert correio.enviar(correio.texto_simples(destino, "Teste", "oi")) is False
    saida = _tudo_o_que_foi_logado(caplog)
    assert "Destino recusado" in saida
    assert "sigilos" not in saida


def test_aviso_troca_email_nao_loga_enderecos(banco, caplog, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    correio.avisar_troca_de_email(ANTIGO, NOVO)  # sem fila (envio direto)
    correio.avisar_troca_de_email(ANTIGO, NOVO, banco)  # pela fila
    assert any("troca de e-mail" in r.getMessage() for r in caplog.records)  # o aviso continua no log
    _sem_endereco(caplog, ANTIGO, NOVO)


def test_codigo_sem_smtp_nao_loga_endereco(caplog, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    correio.enviar_codigo(DESTINO, "654321")
    _sem_endereco(caplog, DESTINO)


def test_fila_loga_o_id_e_nao_o_endereco(banco, caplog):
    msg = correio.texto_simples(DESTINO, "Assunto", "corpo")
    assert emails.enviar_agora(banco, msg, "aviso_teste", enviar=lambda m: False) is False
    id_ = banco.um("SELECT id FROM emails_saida")["id"]
    saida = _sem_endereco(caplog, DESTINO)
    assert f"id={id_}" in saida and "tipo=aviso_teste" in saida
    caplog.clear()
    # a nova tentativa pela rotina também só loga o id e o tipo
    assert emails.enviar_pendentes(banco, enviar=lambda m: False, agora=10**11)["falhas"] == 1
    saida = _sem_endereco(caplog, DESTINO)
    assert f"id={id_}" in saida and "tipo=aviso_teste" in saida


def test_pedido_de_troca_de_senha_nao_loga_email(api, caplog):
    http, _, banco = api
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'sigiloso@exemplo.com', 'Teste Silva', 'x')")
    assert http.post("/auth/senha/esqueci", json={"email": "Sigiloso@Exemplo.com"}).status_code == 202
    saida = _tudo_o_que_foi_logado(caplog)
    assert "Pedido de troca de senha" in saida  # o pedido continua registrado
    assert "sigiloso" not in saida and "@exemplo.com" not in saida
