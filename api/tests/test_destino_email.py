"""PLAN-002 T2 (ARES-SEC-009 e ARES-SEC-030, parte de código): um "e-mail" que na verdade é uma lista de destinatários
(`a,vitima@x.test`, `a<vitima@x.test>`, encoded-word que o `EmailMessage` decodifica em dois endereços) fazia a Órbita
mandar mensagem para um terceiro; o limite por destino se contornava com `+etiqueta`. Agora:
- a borda (contato, cadastro, troca de e-mail) só aceita um endereço ASCII simples (`email_valido`);
- o limite usa o destino normalizado (`normalizar_destino`);
- `correio.enviar` só manda se o `To` tem exatamente um endereço válido e fixa o envelope (`to_addrs`)."""
from __future__ import annotations

import email.utils
import logging
from email import message_from_bytes, policy
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient

from app import auth, correio
from app.config import get_settings
from tests.conftest import entrar

# Os payloads do REVIEW-006/007 (SEC-009). Cada um, hoje, vira mais de um destinatário ou engana o limite por destino.
PAYLOADS = [
    "a,vitima@x.test",
    "a<vitima@x.test>",
    '"a"@x.test',
    '"a b"@x.test',
    "a1@=?utf-8?q?x=2ecom=2cvitima=40y?=.com",
    "=?utf-8?q?vitima=40y=2ecom?=@x.com",
]

CONTATO = {
    "nome": "Ana Souza",
    "empresa": "Souza Contabilidade",
    "usuarios": "6 a 20",
    "mensagem": "Queremos o plano para a equipe toda.",
}


# ---------- Borda: contato, cadastro e troca de e-mail ----------

@pytest.mark.parametrize("ruim", PAYLOADS)
def test_contato_recusa_endereco_que_nao_e_um_so(api, monkeypatch, ruim):
    http, _, banco = api
    enviados = []
    monkeypatch.setattr(correio, "enviar", lambda m: enviados.append(m) or True)
    r = http.post("/contato/empresarial", json={**CONTATO, "email": ruim})
    assert r.status_code == 422 and r.json()["codigo"] == "dados_invalidos", (ruim, r.status_code)
    assert enviados == [] and banco.um("SELECT count(*) AS n FROM contatos")["n"] == 0


@pytest.mark.parametrize("ruim", PAYLOADS)
def test_cadastro_recusa_endereco_que_nao_e_um_so(api, monkeypatch, ruim):
    http, _, banco = api
    enviados = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: enviados.append(email))
    r = http.post("/auth/cadastro", json={"nome": "Ana", "email": ruim, "senha": "senha-forte-1"})
    assert r.status_code == 422 and r.json()["codigo"] == "dados_invalidos", (ruim, r.status_code)
    assert enviados == [] and banco.um("SELECT count(*) AS n FROM desafios")["n"] == 0


@pytest.mark.parametrize("ruim", PAYLOADS)
def test_troca_de_email_recusa_endereco_que_nao_e_um_so(api, monkeypatch, ruim):
    http, _, banco = api
    entrar(http, banco, "u1", "dono@exemplo.test")
    banco.executar("UPDATE usuarios SET senha_hash=? WHERE id='u1'", auth.hash_senha("senha-forte-1"))
    enviados = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: enviados.append(email))
    r = http.post("/auth/email/trocar", json={"email": ruim, "senha": "senha-forte-1"})
    assert r.status_code == 422 and r.json()["codigo"] == "dados_invalidos", (ruim, r.status_code)
    assert enviados == []


def test_enderecos_comuns_continuam_valendo(api, monkeypatch):
    http, *_ = api
    enviados = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: enviados.append(email))
    for i, ok in enumerate(("nome.sobrenome+tag@dominio.com.br", "a@xn--80ak6aa92e.com", "Ana@Exemplo.Test")):
        r = http.post("/auth/cadastro", json={"nome": "Ana", "email": ok, "senha": "senha-forte-1"})
        assert r.status_code == 202, (ok, r.status_code, r.text)
    assert enviados == ["nome.sobrenome+tag@dominio.com.br", "a@xn--80ak6aa92e.com", "ana@exemplo.test"]


# ---------- Unidades: email_valido e normalizar_destino ----------

@pytest.mark.parametrize("ok", ["ana@exemplo.com", "a.b+c@sub.dominio.com.br", "x@y.io", "nome.sobrenome+tag@dominio.com.br",
                                "a@xn--80ak6aa92e.com", "o'brien@exemplo.test", "a_b-c@exemplo.test"])
def test_email_valido_aceita(ok):
    assert auth.email_valido(ok), ok


@pytest.mark.parametrize("ruim", PAYLOADS + [
    "ana@exemplo", "ana@@exemplo.com", "ana @exemplo.com", "ana@.com", "ana@exemplo..com", "@exemplo.com", ".ana@exemplo.com",
    "ana.@exemplo.com", "a..b@exemplo.com", "ana@-x.com", "ana@x-.com", "ana@exemplo.c", "ana@exemplo.c0m", "ana@exemplo.çom",
    "ana@exémplo.com", "ana@exemplo.com\n", "ana@exemplo.com\r\nBcc: vitima@y.test", "ana@exemplo.com;vitima@y.test",
    "ana(c)@exemplo.com", "a" * 65 + "@exemplo.com", "ana@" + "a" * 64 + ".com", "a@" + "b." * 130 + "com", "",
])
def test_email_valido_recusa(ruim):
    assert not auth.email_valido(ruim), repr(ruim)


def test_email_valido_nao_aceita_o_que_nao_e_texto():
    assert not auth.email_valido(None) and not auth.email_valido(b"a@x.com") and not auth.email_valido(["a@x.com"])


def test_normalizar_destino():
    n = auth.normalizar_destino
    assert n("Vitima+1@Exemplo.Test") == n("vitima+99@exemplo.test") == n("vitima@exemplo.test") == "vitima@exemplo.test"
    assert n("v.i.t.i.m.a+x@gmail.com") == n("Vitima@GoogleMail.com") == "vitima@gmail.com"
    assert n("a.b@exemplo.test") == "a.b@exemplo.test"  # fora do Gmail, o ponto distingue caixas
    assert n("+x@exemplo.test") == "+x@exemplo.test"  # sem parte local depois do corte, mantém a original (sem colisão)
    assert n("a@exemplo.test") != n("b@exemplo.test")


def test_ip_do_cliente_e_unico_e_trata_ausencia():
    class Req:
        def __init__(self, client):
            self.client = client

    class Cli:
        host = "203.0.113.9"

    assert auth.ip_do_cliente(Req(Cli())) == "203.0.113.9"
    assert auth.ip_do_cliente(Req(None)) == "?"


# ---------- Limite por destino normalizado (contato) ----------

def test_contato_limite_por_destino_ignora_mais_etiqueta(api):
    """O 6º pedido para a mesma caixa (vitima+1 ... vitima+6), cada um de um IP diferente, é recusado."""
    http, *_ = api
    codigos = []
    for i in range(6):
        outro_ip = TestClient(http.app, client=(f"203.0.113.{i + 1}", 50000))
        codigos.append(outro_ip.post("/contato/empresarial", json={**CONTATO, "email": f"vitima+{i + 1}@exemplo.test"}).status_code)
    assert codigos == [202] * 5 + [429], codigos


def test_contato_limite_por_destino_ignora_pontos_do_gmail(api):
    http, *_ = api
    variantes = ["vitima@gmail.com", "v.itima@gmail.com", "vi.tima@gmail.com", "vit.ima@gmail.com", "viti.ma@gmail.com",
                 "vitim.a@googlemail.com"]
    codigos = [TestClient(http.app, client=(f"203.0.113.{i + 1}", 50000)).post(
        "/contato/empresarial", json={**CONTATO, "email": v}).status_code for i, v in enumerate(variantes)]
    assert codigos == [202] * 5 + [429], codigos


# ---------- correio.enviar: um destinatário e envelope fixo ----------

@pytest.fixture
def smtp(monkeypatch):
    """SMTP falso que calcula o RCPT TO como o smtplib de verdade: de `to_addrs`, ou dos cabeçalhos To/Cc/Bcc."""
    registro = {"conexoes": 0, "rcpt": [], "mensagens": []}

    class SMTPFalso:
        def __init__(self, host, port, timeout=None, context=None):
            registro["conexoes"] += 1

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context):
            pass

        def login(self, u, p):
            pass

        def send_message(self, msg, from_addr=None, mail_options=(), rcpt_options=(), to_addrs=None):
            if to_addrs is None:
                campos = [f for f in (msg[h] for h in ("To", "Bcc", "Cc")) if f is not None]
                to_addrs = [a[1] for a in email.utils.getaddresses(campos)]
            registro["rcpt"].append(list(to_addrs))
            registro["mensagens"].append(msg)
            return {}

    monkeypatch.setenv("SMTP_HOST", "smtp.teste.local")
    monkeypatch.setenv("SMTP_USER", "usuario")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    get_settings.cache_clear()
    monkeypatch.setattr(correio.smtplib, "SMTP", SMTPFalso)
    monkeypatch.setattr(correio.smtplib, "SMTP_SSL", SMTPFalso)
    yield registro
    get_settings.cache_clear()


def _msg(destino: str) -> EmailMessage:
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "Teste", "nao-responda@orbita.test", destino
    m.set_content("oi")
    return m


def test_correio_manda_so_para_um_destinatario_com_envelope_fixo(smtp):
    assert correio.enviar(_msg("a@x.test")) is True
    assert smtp["rcpt"] == [["a@x.test"]]


def test_correio_com_ponto_e_virgula_o_envelope_so_leva_o_primeiro_endereco(smtp):
    """O EmailMessage lê `a;b` como sintaxe de grupo e já descarta o resto do cabeçalho (o To vira só `a@x.test`):
    o destinatário extra não existe na mensagem nem no envelope fixo."""
    assert correio.enviar(_msg("a@x.test;vitima@y.test")) is True
    assert smtp["rcpt"] == [["a@x.test"]]


def test_correio_com_nome_de_exibicao_manda_so_o_endereco(smtp):
    assert correio.enviar(_msg("Ana Souza <ana@x.test>")) is True
    assert smtp["rcpt"] == [["ana@x.test"]]


@pytest.mark.parametrize("destino", [
    "a@x.test,vitima@y.test",
    "a@x.test, vitima@y.test",
    "a1@=?utf-8?q?x=2ecom=2cvitima=40y?=.com",  # o EmailMessage decodifica para dois endereços (REVIEW-007)
    "=?utf-8?q?a=40x.test=2cvitima=40y.test?=@z.com",
])
def test_correio_recusa_mais_de_um_destinatario(smtp, caplog, destino):
    with caplog.at_level(logging.WARNING, logger="orbita.email"):
        assert correio.enviar(_msg(destino)) is False
    assert smtp["conexoes"] == 0 and smtp["rcpt"] == []
    assert any("Destino recusado" in r.getMessage() for r in caplog.records)


def test_correio_recusa_destino_ausente_ou_invalido(smtp):
    sem_to = EmailMessage()
    sem_to["Subject"], sem_to["From"] = "Teste", "nao-responda@orbita.test"
    sem_to.set_content("oi")
    assert correio.enviar(sem_to) is False
    assert correio.enviar(_msg("sem-arroba")) is False
    assert correio.enviar(_msg("a@x")) is False
    assert smtp["conexoes"] == 0


def test_correio_recusa_na_fila_a_mensagem_gravada_com_dois_destinos(smtp):
    """A fila (servicos/emails.py) regrava a mensagem em bytes e reenvia pela mesma `correio.enviar`."""
    bruto = _msg("a@x.test").as_bytes().replace(b"To: a@x.test", b"To: a@x.test, vitima@y.test")
    msg = message_from_bytes(bruto, policy=policy.default)
    assert correio.enviar(msg) is False and smtp["rcpt"] == []


def test_correio_ssl_tambem_fixa_o_envelope(smtp, monkeypatch):
    monkeypatch.setenv("SMTP_SSL", "true")
    get_settings.cache_clear()
    assert correio.enviar(_msg("a@x.test")) is True
    assert correio.enviar(_msg("a@x.test,vitima@y.test")) is False
    assert smtp["rcpt"] == [["a@x.test"]]


def test_codigo_de_verificacao_sai_para_um_destinatario(smtp):
    correio.enviar_codigo("ana@exemplo.com", "123456")
    assert smtp["rcpt"] == [["ana@exemplo.com"]]
