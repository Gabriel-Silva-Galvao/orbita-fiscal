"""TOTP (RFC 6238), derivação do segredo e códigos de recuperação (PLAN-010, F1-T3)."""
from __future__ import annotations

import base64
import logging
import re
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from app.servicos import totp

SEGREDO_RFC = b"12345678901234567890"
CHAVE = "k" * 32

# RFC 6238 apêndice B, SHA-1 (8 dígitos).
VETORES_TOTP = [(59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (2000000000, "69279037")]
# RFC 4226 apêndice D (6 dígitos).
VETORES_HOTP = ["755224", "287082", "359152", "969429", "338314", "254676", "287922", "162583", "399871", "520489"]


@pytest.mark.parametrize("t,esperado", VETORES_TOTP)
def test_totp_vetores_rfc6238_8_digitos(t, esperado):
    assert totp.totp(SEGREDO_RFC, t, digitos=8) == esperado


@pytest.mark.parametrize("t,esperado", VETORES_TOTP)
def test_totp_vetores_rfc6238_6_digitos(t, esperado):
    assert totp.totp(SEGREDO_RFC, t) == esperado[-6:]


@pytest.mark.parametrize("contador,esperado", list(enumerate(VETORES_HOTP)))
def test_hotp_vetores_rfc4226(contador, esperado):
    assert totp.hotp(SEGREDO_RFC, contador) == esperado


# --- verificação / janela / reuso -------------------------------------------

T0 = 1_700_000_010.0
PASSO0 = int(T0 // 30)


def codigo_no_passo(passo: int) -> str:
    return totp.hotp(SEGREDO_RFC, passo)


def test_verificar_aceita_passo_atual_e_vizinhos():
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0), T0, 0) == PASSO0
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0 - 1), T0, 0) == PASSO0 - 1
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0 + 1), T0, 0) == PASSO0 + 1


def test_verificar_recusa_dois_passos_de_distancia():
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0 - 2), T0, 0) is None
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0 + 2), T0, 0) is None


def test_verificar_recusa_mesmo_passo_do_ultimo():
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0), T0, PASSO0) is None


def test_verificar_recusa_passo_anterior_ao_ultimo():
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0 - 1), T0, PASSO0) is None


def test_verificar_aceita_passo_posterior_ao_ultimo():
    assert totp.verificar(SEGREDO_RFC, codigo_no_passo(PASSO0 + 1), T0, PASSO0) == PASSO0 + 1


def test_verificar_com_segredo_errado_recusa():
    assert totp.verificar(b"outro-segredo-qualquer", codigo_no_passo(PASSO0), T0, 0) is None


@pytest.mark.parametrize("ruim", ["abcdef", "12345", "1234567", " 123456", "123 456", "123456 ", "12345\n", "", "１２３４５６", "12-456"])
def test_verificar_recusa_formato_invalido(ruim):
    assert totp.verificar(SEGREDO_RFC, ruim, T0, 0) is None


def test_verificar_recusa_nao_string():
    assert totp.verificar(SEGREDO_RFC, None, T0, 0) is None  # type: ignore[arg-type]
    assert totp.verificar(SEGREDO_RFC, 123456, T0, 0) is None  # type: ignore[arg-type]


# --- derivação do segredo ----------------------------------------------------

def test_derivar_segredo_tem_20_bytes_e_e_deterministico():
    a = totp.derivar_segredo(CHAVE, "eq1", "sal1")
    assert isinstance(a, bytes) and len(a) == 20
    assert a == totp.derivar_segredo(CHAVE, "eq1", "sal1")
    assert a == totp.derivar_segredo(CHAVE.encode(), b"eq1", b"sal1")


def test_derivar_segredo_usa_o_rotulo_do_plano():
    import hashlib
    import hmac
    esperado = hmac.new(CHAVE.encode(), b"orbita-totp-v1|eq1|sal1", hashlib.sha256).digest()[:20]
    assert totp.derivar_segredo(CHAVE, "eq1", "sal1") == esperado


def test_derivar_segredo_varia_com_equipe_sal_e_chave():
    base = totp.derivar_segredo(CHAVE, "eq1", "sal1")
    assert totp.derivar_segredo(CHAVE, "eq2", "sal1") != base
    assert totp.derivar_segredo(CHAVE, "eq1", "sal2") != base
    assert totp.derivar_segredo("j" * 32, "eq1", "sal1") != base


@pytest.mark.parametrize("chave", ["", "curta", "k" * 31, b"", b"k" * 31])
def test_derivar_segredo_recusa_chave_curta_ou_vazia(chave):
    with pytest.raises(ValueError):
        totp.derivar_segredo(chave, "eq1", "sal1")


def test_derivar_segredo_recusa_versao_desconhecida():
    with pytest.raises(ValueError):
        totp.derivar_segredo(CHAVE, "eq1", "sal1", versao=2)


def test_novo_sal_e_aleatorio_e_nao_vazio():
    sais = {totp.novo_sal() for _ in range(20)}
    assert len(sais) == 20
    assert all(len(s) >= 16 for s in sais)


# --- URI otpauth -------------------------------------------------------------

def test_uri_otpauth_formato_e_ida_e_volta():
    segredo = totp.derivar_segredo(CHAVE, "eq1", "sal1")
    uri = totp.uri_otpauth(segredo, "ana@orbita.test")
    partes = urlsplit(uri)
    assert partes.scheme == "otpauth" and partes.netloc == "totp"
    assert "Órbita:ana@orbita.test" == unquote(partes.path.lstrip("/"))
    q = parse_qs(partes.query)
    assert q["issuer"] == ["Órbita"]
    assert q["algorithm"] == ["SHA1"] and q["digits"] == ["6"] and q["period"] == ["30"]
    b32 = q["secret"][0]
    assert "=" not in b32 and b32 == b32.upper()
    assert base64.b32decode(b32 + "=" * (-len(b32) % 8)) == segredo


def test_uri_otpauth_codifica_caracteres_especiais():
    uri = totp.uri_otpauth(SEGREDO_RFC, "a b&c=d@x.test", emissor="Órbita & Cia")
    assert " " not in uri and "&c=d" not in uri
    q = parse_qs(urlsplit(uri).query)
    assert q["issuer"] == ["Órbita & Cia"]
    assert unquote(urlsplit(uri).path.lstrip("/")) == "Órbita & Cia:a b&c=d@x.test"


# --- códigos de recuperação --------------------------------------------------

ALFABETO = re.compile(r"^[A-Z2-7]{16}$")


def test_gerar_codigos_recuperacao_10_unicos_com_alfabeto_base32():
    codigos = totp.gerar_codigos_recuperacao()
    assert len(codigos) == 10 and len(set(codigos)) == 10
    for c in codigos:
        assert ALFABETO.match(totp.normalizar_codigo_recuperacao(c))


def test_gerar_codigos_recuperacao_aceita_n():
    assert len(totp.gerar_codigos_recuperacao(3)) == 3
    with pytest.raises(ValueError):
        totp.gerar_codigos_recuperacao(0)


def test_normalizar_aceita_minusculas_hifens_e_espacos():
    assert totp.normalizar_codigo_recuperacao("abcd-efgh-2345-67ab") == "ABCDEFGH234567AB"
    assert totp.normalizar_codigo_recuperacao(" ABCD EFGH 2345 67AB ") == "ABCDEFGH234567AB"


@pytest.mark.parametrize("ruim", ["", "ABCD", "ABCDEFGH234567A", "ABCDEFGH234567ABC", "ABCDEFGH23456781", "ABCDEFGH2345670!", "ABCDEFGH234567AÉ"])
def test_normalizar_recusa_invalidos(ruim):
    with pytest.raises(ValueError):
        totp.normalizar_codigo_recuperacao(ruim)


def test_hash_codigo_e_estavel_e_ignora_formatacao():
    h = totp.hash_codigo_recuperacao("abcd-efgh-2345-67ab")
    assert h == totp.hash_codigo_recuperacao("ABCDEFGH234567AB")
    assert re.fullmatch(r"[0-9a-f]{64}", h)
    assert h != totp.hash_codigo_recuperacao("ABCDEFGH234567AC")


def test_codigos_gerados_sao_aceitos_pelo_hash():
    for c in totp.gerar_codigos_recuperacao():
        totp.hash_codigo_recuperacao(c)


# --- helpers com SQLite ------------------------------------------------------

@pytest.fixture
def con():
    c = sqlite3.connect(":memory:", isolation_level=None)
    c.executescript(
        """
        CREATE TABLE equipe_fator (
          equipe_id TEXT PRIMARY KEY,
          versao INTEGER NOT NULL DEFAULT 1,
          sal TEXT NOT NULL,
          ultimo_passo INTEGER NOT NULL DEFAULT 0,
          ativado_em REAL NOT NULL);
        CREATE TABLE equipe_recuperacao (
          id INTEGER PRIMARY KEY AUTOINCREMENT, equipe_id TEXT NOT NULL,
          codigo_hash TEXT NOT NULL UNIQUE, criado_em REAL NOT NULL, usado_em REAL);
        INSERT INTO equipe_fator (equipe_id, sal, ultimo_passo, ativado_em) VALUES ('eq1', 's', 0, 1.0);
        """
    )
    yield c
    c.close()


def test_registrar_passo_so_avanca(con):
    con.execute("BEGIN IMMEDIATE")
    assert totp.registrar_passo(con, "eq1", 100) is True
    assert totp.registrar_passo(con, "eq1", 100) is False
    assert totp.registrar_passo(con, "eq1", 99) is False
    assert totp.registrar_passo(con, "eq1", 101) is True
    con.execute("COMMIT")
    assert con.execute("SELECT ultimo_passo FROM equipe_fator").fetchone()[0] == 101


def test_registrar_passo_equipe_inexistente(con):
    con.execute("BEGIN IMMEDIATE")
    assert totp.registrar_passo(con, "nao-existe", 5) is False
    con.execute("ROLLBACK")


def test_registrar_passo_exige_transacao(con):
    with pytest.raises(RuntimeError):
        totp.registrar_passo(con, "eq1", 100)


def test_queimar_codigo_uma_unica_vez(con):
    codigo = totp.gerar_codigos_recuperacao(1)[0]
    con.execute(
        "INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES ('eq1', ?, 1.0)",
        (totp.hash_codigo_recuperacao(codigo),),
    )
    con.execute("BEGIN IMMEDIATE")
    assert totp.queimar_codigo(con, "eq1", codigo.lower(), 50.0) is True
    assert totp.queimar_codigo(con, "eq1", codigo, 51.0) is False
    con.execute("COMMIT")
    assert con.execute("SELECT usado_em FROM equipe_recuperacao").fetchone()[0] == 50.0


def test_queimar_codigo_de_outra_equipe_ou_formato_ruim_nao_queima(con):
    codigo = totp.gerar_codigos_recuperacao(1)[0]
    con.execute(
        "INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES ('eq1', ?, 1.0)",
        (totp.hash_codigo_recuperacao(codigo),),
    )
    con.execute("BEGIN IMMEDIATE")
    assert totp.queimar_codigo(con, "eq2", codigo, 50.0) is False
    assert totp.queimar_codigo(con, "eq1", "lixo", 50.0) is False
    con.execute("ROLLBACK")
    assert con.execute("SELECT usado_em FROM equipe_recuperacao").fetchone()[0] is None


# --- nada é logado -----------------------------------------------------------

def test_modulo_nao_loga(caplog):
    with caplog.at_level(logging.DEBUG):
        s = totp.derivar_segredo(CHAVE, "eq1", "sal1")
        totp.uri_otpauth(s, "ana@orbita.test")
        totp.verificar(s, "123456", T0, 0)
        cs = totp.gerar_codigos_recuperacao()
        totp.hash_codigo_recuperacao(cs[0])
    assert caplog.records == []
    assert not hasattr(totp, "logger") and not hasattr(totp, "log")
