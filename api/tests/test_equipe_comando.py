"""PLAN-010 F1-T5 (RF-11, DN-05): `python -m app.equipe.comando` (primeiro-admin e resetar-fator).

Tudo com banco temporário, a chave de teste injetada, relógio fixo e entrada/saída simuladas. Nenhum teste toca o banco real.
O código de confirmação é calculado a partir da CHAVE impressa na saída (prova que o que o dono vê funciona no app).
"""
from __future__ import annotations

import base64
import io
import logging
import re
import time

import pytest

from app import migracoes
from app.auth import confere_senha
from app.config import CHAVE_TOTP_TESTE, Settings
from app.db import Banco
from app.equipe import comando
from app.servicos import totp

AGORA = 1_900_000_000.0
CHAVE = CHAVE_TOTP_TESTE
EMAIL = "dono@orbita.test"
NOME = "Gestora Raquel"
SENHA = "Ressonancia-Quantica-77x"
RE_CHAVE = re.compile(r"Chave para digitar: ([A-Z2-7]+)")
RE_CODIGO = re.compile(r"\b[A-Z2-7]{4}(?:-[A-Z2-7]{4}){3}\b")


@pytest.fixture
def banco(tmp_path):
    b = Banco(str(tmp_path / "comando.db"))
    migracoes.aplicar(b.con)
    return b


def segredo_impresso(texto: str) -> bytes:
    b32 = RE_CHAVE.findall(texto)[-1]
    return base64.b32decode(b32 + "=" * (-len(b32) % 8))


class Cena:
    """Uma execução do comando com entrada simulada. `codigo` = None calcula o código certo a partir da chave impressa."""

    def __init__(self, banco, *, senhas=(SENHA, SENHA), codigos=None, agora=AGORA, chave=CHAVE):
        self.banco, self.agora, self.chave = banco, agora, chave
        self.senhas = list(senhas)
        self.codigos = None if codigos is None else list(codigos)
        self.saida, self.erro = io.StringIO(), io.StringIO()
        self.pedidos_de_codigo = 0
        self.pedidos_de_senha = 0

    def _entrada(self, prompt: str = "") -> str:
        self.pedidos_de_codigo += 1
        if self.codigos is not None:
            return self.codigos.pop(0)
        return totp.totp(segredo_impresso(self.saida.getvalue()), self.agora)

    def _senha(self, prompt: str = "") -> str:
        self.pedidos_de_senha += 1
        return self.senhas.pop(0)

    def rodar(self, *argv: str) -> int:
        return comando.main(
            list(argv), banco=self.banco, entrada=self._entrada, senha=self._senha, saida=self.saida, erro=self.erro,
            agora=self.agora, chave=self.chave,
        )

    @property
    def tudo(self) -> str:
        return self.saida.getvalue() + self.erro.getvalue()


def primeiro(banco, **k) -> tuple[int, Cena]:
    c = Cena(banco, **k)
    return c.rodar("primeiro-admin", "--email", EMAIL, "--nome", NOME), c


def contagens(banco) -> dict:
    return {t: banco.um(f"SELECT COUNT(*) AS n FROM {t}")["n"]
            for t in ("equipe", "equipe_fator", "equipe_recuperacao", "auditoria", "equipe_sessoes")}


VAZIO = {"equipe": 0, "equipe_fator": 0, "equipe_recuperacao": 0, "auditoria": 0, "equipe_sessoes": 0}


# --------------------------------------------------------------------------------------------------------------------
# primeiro-admin
# --------------------------------------------------------------------------------------------------------------------

def test_primeiro_admin_cria_admin_fator_codigos_e_auditoria(banco):
    cod, c = primeiro(banco)
    assert cod == 0, c.tudo
    m = banco.um("SELECT * FROM equipe")
    assert m["papel"] == "admin" and m["email"] == EMAIL and m["nome"] == NOME and m["removido_em"] is None
    assert m["senha_hash"].startswith("scrypt$") and confere_senha(SENHA, m["senha_hash"])
    assert SENHA not in m["senha_hash"]

    fator = banco.um("SELECT * FROM equipe_fator WHERE equipe_id = ?", m["id"])
    assert fator["versao"] == 1 and fator["sal"]
    # A chave impressa é a do fator: um código de um passo MAIS NOVO que o da confirmação é aceito.
    segredo = totp.derivar_segredo(CHAVE, m["id"], fator["sal"])
    assert segredo_impresso(c.saida.getvalue()) == segredo
    assert totp.verificar(segredo, totp.totp(segredo, AGORA + 60), AGORA + 60, fator["ultimo_passo"]) is not None
    # O código da confirmação já foi gasto (não serve para entrar de novo).
    assert totp.verificar(segredo, totp.totp(segredo, AGORA), AGORA, fator["ultimo_passo"]) is None

    impressos = RE_CODIGO.findall(c.saida.getvalue())
    assert len(impressos) == 10 and len(set(impressos)) == 10
    guardados = {r["codigo_hash"] for r in banco.todos("SELECT codigo_hash FROM equipe_recuperacao WHERE usado_em IS NULL")}
    assert guardados == {totp.hash_codigo_recuperacao(x) for x in impressos}
    for x in impressos:  # nunca o código em claro no banco
        assert not banco.todos("SELECT 1 FROM equipe_recuperacao WHERE codigo_hash = ?", x.replace("-", ""))

    a = banco.todos("SELECT * FROM auditoria")
    assert len(a) == 1
    assert a[0]["papel"] == "servidor" and a[0]["acao"] == "criou_primeiro_admin" and a[0]["equipe_id"] is None
    assert a[0]["alvo_tipo"] == "equipe" and a[0]["alvo_id"] == m["id"] and a[0]["motivo"] is None
    assert SENHA not in str(a) and EMAIL not in str(a)


def test_qr_e_chave_vao_para_stdout_e_nada_para_stderr(banco):
    cod, c = primeiro(banco)
    assert cod == 0
    assert RE_CHAVE.search(c.saida.getvalue())
    assert "otpauth" not in c.tudo  # a URI só vai dentro do QR
    assert c.erro.getvalue() == ""
    assert len(c.saida.getvalue().splitlines()) > 15  # o QR de terminal


def test_segundo_primeiro_admin_e_recusado_e_nada_muda(banco):
    assert primeiro(banco)[0] == 0
    antes = contagens(banco)
    cod, c = primeiro(banco, senhas=(SENHA, SENHA))
    assert cod != 0 and c.erro.getvalue().strip()
    assert contagens(banco) == antes
    assert c.pedidos_de_senha == 0  # recusou antes de pedir a senha


def test_admin_removido_nao_conta_e_o_comando_cria_outro(banco):
    banco.executar("INSERT INTO equipe (id, nome, email, papel, removido_em) VALUES ('x1','Antigo','antigo@orbita.test','admin', datetime('now'))")
    cod, _ = primeiro(banco)
    assert cod == 0
    assert banco.um("SELECT COUNT(*) AS n FROM equipe WHERE papel = 'admin' AND removido_em IS NULL")["n"] == 1


def test_senhas_diferentes_nada_gravado(banco):
    cod, c = primeiro(banco, senhas=(SENHA, SENHA + "x"))
    assert cod != 0 and c.erro.getvalue().strip()
    assert contagens(banco) == VAZIO
    assert SENHA not in c.tudo


@pytest.mark.parametrize("senha", ["curta1", "mimamamemima", "gestora-raquel-2026", "dono@orbita.test-123"])
def test_senha_fraca_vazada_ou_com_dados_pessoais_nada_gravado(banco, senha):
    cod, c = primeiro(banco, senhas=(senha, senha))
    assert cod != 0 and c.erro.getvalue().strip()
    assert contagens(banco) == VAZIO
    assert senha not in c.tudo


def test_confirmacao_errada_tres_vezes_nada_gravado(banco):
    cod, c = primeiro(banco, codigos=["000000", "000001", "000002"])
    assert cod != 0 and c.erro.getvalue().strip()
    assert c.pedidos_de_codigo == 3
    assert contagens(banco) == VAZIO
    assert not RE_CODIGO.findall(c.saida.getvalue())  # nenhum código de recuperação foi mostrado


def test_confirmacao_certa_na_terceira_tentativa(banco):
    c = Cena(banco)
    erradas = ["000000", "000001"]
    c.codigos = None
    original = c._entrada

    def entrada(prompt=""):
        if erradas:
            c.pedidos_de_codigo += 1
            return erradas.pop(0)
        return original(prompt)

    c._entrada = entrada
    assert c.rodar("primeiro-admin", "--email", EMAIL, "--nome", NOME) == 0, c.tudo
    assert contagens(banco)["equipe"] == 1


def test_chave_ausente_curta_ou_de_teste_e_recusada(banco, monkeypatch):
    def com(chave_cfg):
        s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp=chave_cfg)
        monkeypatch.setattr(comando, "get_settings", lambda: s)

    for cfg in ("", "curta-demais", CHAVE_TOTP_TESTE):
        com(cfg)
        c = Cena(banco)
        cod = comando.main(["primeiro-admin", "--email", EMAIL, "--nome", NOME], banco=banco, entrada=c._entrada,
                           senha=c._senha, saida=c.saida, erro=c.erro, agora=AGORA)  # sem `chave` injetada
        assert cod != 0 and c.erro.getvalue().strip(), cfg
        assert contagens(banco) == VAZIO
        assert c.pedidos_de_senha == 0
        assert CHAVE_TOTP_TESTE not in c.tudo


def test_chave_injetada_curta_e_recusada_mesmo_em_teste(banco):
    c = Cena(banco, chave="curta")
    assert c.rodar("primeiro-admin", "--email", EMAIL, "--nome", NOME) != 0
    assert contagens(banco) == VAZIO


def test_chave_do_ambiente_valida_funciona(banco, monkeypatch):
    s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp="k" * 40)
    monkeypatch.setattr(comando, "get_settings", lambda: s)
    c = Cena(banco)
    cod = comando.main(["primeiro-admin", "--email", EMAIL, "--nome", NOME], banco=banco, entrada=c._entrada,
                       senha=c._senha, saida=c.saida, erro=c.erro, agora=AGORA)
    assert cod == 0, c.tudo
    m = banco.um("SELECT id FROM equipe")
    sal = banco.um("SELECT sal FROM equipe_fator")["sal"]
    assert segredo_impresso(c.saida.getvalue()) == totp.derivar_segredo("k" * 40, m["id"], sal)


@pytest.mark.parametrize("email,nome", [("sem-arroba", NOME), ("", NOME), (EMAIL, ""), (EMAIL, "x" * 200)])
def test_email_ou_nome_invalidos_recusados_antes_de_pedir_senha(banco, email, nome):
    c = Cena(banco)
    assert c.rodar("primeiro-admin", "--email", email, "--nome", nome) != 0
    assert c.pedidos_de_senha == 0
    assert contagens(banco) == VAZIO


def test_comando_desconhecido_ou_sem_argumentos(banco):
    c = Cena(banco)
    assert c.rodar("apagar-tudo") != 0
    assert c.rodar() != 0
    assert contagens(banco) == VAZIO


# --------------------------------------------------------------------------------------------------------------------
# resetar-fator
# --------------------------------------------------------------------------------------------------------------------

def _admin_pronto(banco):
    cod, c = primeiro(banco)
    assert cod == 0, c.tudo
    m = banco.um("SELECT id FROM equipe")
    for i in range(2):
        banco.executar(
            "INSERT INTO equipe_sessoes (token_hash, equipe_id, area, criada_em, ultimo_uso) VALUES (?,?,?,?,?)",
            f"tok{i}", m["id"], "admin" if i else "suporte", AGORA, AGORA,
        )
    return m["id"], segredo_impresso(c.saida.getvalue()), RE_CODIGO.findall(c.saida.getvalue())


def test_resetar_fator_troca_segredo_codigos_sessoes_e_audita(banco):
    eid, segredo_velho, codigos_velhos = _admin_pronto(banco)
    antes = contagens(banco)
    depois = AGORA + 3600
    c = Cena(banco, agora=depois)
    assert c.rodar("resetar-fator", "--email", EMAIL) == 0, c.tudo
    assert c.pedidos_de_senha == 0  # operação de servidor: não pede a senha

    fator = banco.um("SELECT * FROM equipe_fator WHERE equipe_id = ?", eid)
    novo = totp.derivar_segredo(CHAVE, eid, fator["sal"])
    assert segredo_impresso(c.saida.getvalue()) == novo and novo != segredo_velho
    t = depois + 60
    assert totp.verificar(novo, totp.totp(novo, t), t, fator["ultimo_passo"]) is not None
    assert totp.verificar(novo, totp.totp(segredo_velho, t), t, fator["ultimo_passo"]) is None  # o app antigo morreu
    assert totp.verificar(novo, totp.totp(novo, depois), depois, fator["ultimo_passo"]) is None  # confirmação já gasta

    vivos = {r["codigo_hash"] for r in banco.todos("SELECT codigo_hash FROM equipe_recuperacao WHERE usado_em IS NULL")}
    novos = RE_CODIGO.findall(c.saida.getvalue())
    assert len(novos) == 10 and vivos == {totp.hash_codigo_recuperacao(x) for x in novos}
    assert not vivos & {totp.hash_codigo_recuperacao(x) for x in codigos_velhos}
    assert banco.um("SELECT COUNT(*) AS n FROM equipe_recuperacao")["n"] == 10  # os velhos saíram

    assert banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes")["n"] == 0
    assert contagens(banco)["equipe"] == antes["equipe"] == 1
    a = banco.todos("SELECT * FROM auditoria ORDER BY id")
    assert len(a) == 2 and a[-1]["acao"] == "resetou_fator" and a[-1]["papel"] == "servidor"
    assert a[-1]["alvo_tipo"] == "equipe" and a[-1]["alvo_id"] == eid and a[-1]["equipe_id"] is None and a[-1]["motivo"] is None
    # A senha continua a mesma.
    assert confere_senha(SENHA, banco.um("SELECT senha_hash FROM equipe")["senha_hash"])


def test_resetar_fator_confirmacao_errada_nao_muda_nada(banco):
    _admin_pronto(banco)
    foto = (banco.todos("SELECT * FROM equipe_fator"), banco.todos("SELECT * FROM equipe_recuperacao"), contagens(banco))
    c = Cena(banco, agora=AGORA + 3600, codigos=["000000", "000001", "000002"])
    assert c.rodar("resetar-fator", "--email", EMAIL) != 0 and c.erro.getvalue().strip()
    assert (banco.todos("SELECT * FROM equipe_fator"), banco.todos("SELECT * FROM equipe_recuperacao"), contagens(banco)) == foto


def test_resetar_fator_email_desconhecido_ou_removido(banco):
    _admin_pronto(banco)
    foto = contagens(banco)
    c = Cena(banco, agora=AGORA + 3600)
    assert c.rodar("resetar-fator", "--email", "ninguem@orbita.test") != 0 and c.erro.getvalue().strip()
    assert "ninguem@orbita.test" not in c.erro.getvalue()
    banco.executar("UPDATE equipe SET removido_em = datetime('now')")
    c = Cena(banco, agora=AGORA + 3600)
    assert c.rodar("resetar-fator", "--email", EMAIL) != 0
    assert contagens(banco) == foto


def test_resetar_fator_chave_invalida_recusada(banco):
    _admin_pronto(banco)
    foto = banco.todos("SELECT * FROM equipe_fator")
    c = Cena(banco, agora=AGORA + 3600, chave="curta")
    assert c.rodar("resetar-fator", "--email", EMAIL) != 0
    assert banco.todos("SELECT * FROM equipe_fator") == foto


# --------------------------------------------------------------------------------------------------------------------
# Logs
# --------------------------------------------------------------------------------------------------------------------

def test_nada_e_registrado_em_log(banco, caplog):
    caplog.set_level(logging.DEBUG)
    cod, c = primeiro(banco)
    assert cod == 0
    r = Cena(banco, agora=AGORA + 3600)
    assert r.rodar("resetar-fator", "--email", EMAIL) == 0
    primeiro(banco)  # recusa
    Cena(banco, senhas=("a", "b")).rodar("resetar-fator", "--email", "x@y.z")
    assert caplog.records == []
    assert caplog.text == ""


def test_codigo_fonte_do_comando_nao_usa_logging():
    import inspect

    fonte = inspect.getsource(comando)
    assert "logging" not in fonte and "getLogger" not in fonte


# --------------------------------------------------------------------------------------------------------------------
# Relógio que anda (ARES-QA-069): sem `agora=`, o instante é lido de novo a cada código digitado e na gravação
# --------------------------------------------------------------------------------------------------------------------

def _relogio_que_anda(monkeypatch, inicio: float) -> dict:
    """Troca `time.time` por um relógio controlado pelo teste (o comando, sem `agora=`, lê só dele)."""
    estado = {"t": inicio}
    monkeypatch.setattr(time, "time", lambda: estado["t"])
    return estado


def _rodar_sem_agora(banco, argv: list[str], entrada) -> tuple[int, io.StringIO, io.StringIO]:
    saida, erro = io.StringIO(), io.StringIO()
    rc = comando.main(argv, banco=banco, entrada=lambda p="": entrada(saida), senha=lambda p="": SENHA, saida=saida, erro=erro,
                      chave=CHAVE)
    return rc, saida, erro


@pytest.mark.parametrize("atraso", [90, 300])
def test_codigo_digitado_90s_depois_ainda_vale(banco, monkeypatch, atraso):
    """O dono lê o QR, abre o app e digita: o código vale no instante em que foi digitado, não no do início do comando."""
    estado = _relogio_que_anda(monkeypatch, AGORA)

    def entrada(saida):
        estado["t"] += atraso
        return totp.totp(segredo_impresso(saida.getvalue()), estado["t"])

    rc, _, erro = _rodar_sem_agora(banco, ["primeiro-admin", "--email", EMAIL, "--nome", NOME], entrada)
    assert rc == 0, erro.getvalue()
    assert banco.um("SELECT ultimo_passo FROM equipe_fator")["ultimo_passo"] == int((AGORA + atraso) // 30)


@pytest.mark.parametrize("atraso", [90, 300])
def test_resetar_fator_com_relogio_que_anda(banco, monkeypatch, atraso):
    _admin_pronto(banco)
    inicio = AGORA + 3600
    estado = _relogio_que_anda(monkeypatch, inicio)

    def entrada(saida):
        estado["t"] += atraso
        return totp.totp(segredo_impresso(saida.getvalue()), estado["t"])

    rc, _, erro = _rodar_sem_agora(banco, ["resetar-fator", "--email", EMAIL], entrada)
    assert rc == 0, erro.getvalue()
    assert banco.um("SELECT ultimo_passo FROM equipe_fator")["ultimo_passo"] == int((inicio + atraso) // 30)
    assert banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes")["n"] == 0


def test_confirmacao_le_o_relogio_a_cada_tentativa(banco, monkeypatch):
    """1ª tentativa errada aos 40 s, 2ª certa aos 100 s: cada código é conferido no instante em que foi digitado."""
    estado = _relogio_que_anda(monkeypatch, AGORA)
    tentativas = []

    def entrada(saida):
        segredo = segredo_impresso(saida.getvalue())
        estado["t"] += 40 if not tentativas else 60
        tentativas.append(estado["t"])
        if len(tentativas) == 1:
            validos = {totp.totp(segredo, estado["t"] + d) for d in (-30, 0, 30)}
            return next(c for c in (f"{i:06d}" for i in range(10)) if c not in validos)
        return totp.totp(segredo, estado["t"])

    rc, _, erro = _rodar_sem_agora(banco, ["primeiro-admin", "--email", EMAIL, "--nome", NOME], entrada)
    assert rc == 0, erro.getvalue()
    assert tentativas == [AGORA + 40, AGORA + 100]
    assert banco.um("SELECT ultimo_passo FROM equipe_fator")["ultimo_passo"] == int((AGORA + 100) // 30)
