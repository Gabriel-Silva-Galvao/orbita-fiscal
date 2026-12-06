"""PLAN-010 F1-T5 (RF-11, DN-05): `python -m app.equipe.comando` (primeiro-admin, resetar-fator e, desde o ciclo 1 de
remediação, desbloquear: ARES-QA-070).

Tudo com banco temporário, a chave de teste injetada, relógio fixo e entrada/saída simuladas. Nenhum teste toca o banco real.
O código de confirmação é calculado a partir da CHAVE impressa na saída (prova que o que o dono vê funciona no app).
"""
from __future__ import annotations

import base64
import hashlib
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
from app.servicos import identidade_equipe as ide
from app.servicos import registro, totp
from app.servicos.base import ErroDeNegocio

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


# --------------------------------------------------------------------------------------------------------------------
# desbloquear (ARES-QA-070): a saída de emergência do bloqueio por conta + área + rede (ARES-SEC-046)
# --------------------------------------------------------------------------------------------------------------------
# Antes do ciclo 1 não havia como destravar uma conta: `resetar-fator` não mexe em `equipe_bloqueios`/`equipe_tentativas` e nada
# mais o fazia. O subcomando apaga, de conta+área (as duas áreas), toda linha cujo prefixo de 64 hex é `sha(conta:<id>:<área>)`:
# chaves por rede, linhas do teto e marcadores do aviso. Não toca o IP (`sha(ip:...)`), outro membro, o fator, os códigos nem as
# sessões. Usa a equipe fictícia da fixture `equipe_semeada` (a1 admin, f1 financeiro, s1 suporte).

REDE_A, REDE_B, REDE_C, REDE_D = "203.0.113.7", "192.0.2.7", "100.64.0.7", "198.18.0.7"  # quatro /24 diferentes
ERRADA = "Senha-errada-123456"
TABELAS_DA_FALHA = ("equipe_bloqueios", "equipe_tentativas")


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _prefixo(id_: str, area: str) -> str:
    """Os 64 hex da conta+área (o prefixo de toda chave de bloqueio, de tentativa, de teto e de marcador dela)."""
    return _sha(f"conta:{id_}:{area}")


def _login(eq, id_: str, ip: str, t: float, *, area: str = "suporte", senha: str | None = None):
    return ide.entrar(eq.banco, email=eq.email(id_), senha=senha or eq.senha, codigo=eq.codigo(id_, t), area=area, ip=ip,
                      aparelho="Teste", agora=t)


def _errar(eq, id_: str, ip: str, inicio: float, *, vezes: int = 5, area: str = "suporte") -> None:
    for i in range(vezes):
        with pytest.raises(ErroDeNegocio) as e:
            _login(eq, id_, ip, inicio + i, area=area, senha=ERRADA)
        assert (e.value.status, e.value.codigo) == (401, "credenciais_invalidas")


def _recusado(eq, id_: str, ip: str, t: float, *, area: str = "suporte") -> bool:
    """True se o login com TUDO certo foi recusado (a rede está trancada). Se entrou, devolve False (e criou uma sessão)."""
    try:
        _login(eq, id_, ip, t, area=area)
    except ErroDeNegocio as e:
        assert (e.status, e.codigo) == (401, "credenciais_invalidas")
        return True
    return False


def _linhas(eq, tabela: str, id_: str | None = None, area: str | None = None) -> list[dict]:
    """Linhas de `equipe_bloqueios`/`equipe_tentativas`, todas ou só as da conta+área (prefixo de 64 hex)."""
    if id_ is None:
        return eq.banco.todos(f"SELECT * FROM {tabela} ORDER BY chave_hash, quando" if tabela == "equipe_tentativas"
                              else f"SELECT * FROM {tabela} ORDER BY chave_hash")
    return eq.banco.todos(f"SELECT * FROM {tabela} WHERE substr(chave_hash, 1, 64) = ? ORDER BY chave_hash", _prefixo(id_, area))


def _da_conta(eq, id_: str) -> int:
    """Quantas linhas de bloqueio e de tentativa a conta tem, nas duas áreas, em todas as redes."""
    return sum(len(_linhas(eq, t, id_, a)) for t in TABELAS_DA_FALHA for a in ("suporte", "admin"))


def _identidade(eq) -> dict:
    """Tudo o que o `desbloquear` NÃO pode mexer: membros, fator, códigos de recuperação e sessões."""
    return {t: eq.banco.todos(f"SELECT * FROM {t} ORDER BY 1, 2") for t in ("equipe", "equipe_fator", "equipe_recuperacao", "equipe_sessoes")}


def _fora_da_conta(eq, id_: str) -> dict:
    """As linhas de falha (bloqueio e tentativa) que NÃO são desta conta (outros membros, IPs, e-mails inexistentes)."""
    chaves = (_prefixo(id_, "suporte"), _prefixo(id_, "admin"))
    return {t: eq.banco.todos(f"SELECT * FROM {t} WHERE substr(chave_hash, 1, 64) NOT IN (?, ?) ORDER BY chave_hash, 1", *chaves)
            for t in TABELAS_DA_FALHA}


def _desbloquear(eq, email: str | None = None, **k) -> tuple[int, Cena]:
    c = Cena(eq.banco, agora=k.pop("agora", AGORA + 400), **k)
    return c.rodar("desbloquear", "--email", email or eq.email("a1")), c


def test_desbloquear_destrava_a_conta_nas_duas_areas_e_em_todas_as_redes(equipe_semeada):
    eq = equipe_semeada
    redes = ((REDE_A, "suporte"), (REDE_B, "suporte"), (REDE_A, "admin"))  # 2 redes no suporte, 1 no admin
    _errar(eq, "a1", REDE_A, AGORA)
    _errar(eq, "a1", REDE_B, AGORA + 10)
    _errar(eq, "a1", REDE_A, AGORA + 20, area="admin")
    for k, (ip, area) in enumerate(redes):  # o bloqueio existe: nem o login certo passa
        assert _recusado(eq, "a1", ip, AGORA + 100 + 31 * k, area=area), (ip, area)

    cod, c = _desbloquear(eq, " A1@Orbita.TEST ")  # e-mail normalizado como no login
    assert cod == 0, c.tudo

    for k, (ip, area) in enumerate(redes):  # depois: o login certo entra, de cada rede e de cada área
        r = _login(eq, "a1", ip, AGORA + 500 + 31 * k, area=area)
        assert (r.equipe_id, r.area) == ("a1", area)


def _errar_fator(eq, id_: str, inicio: float, *, area: str = "suporte", vezes: int = 10) -> None:
    """ARES-SEC-047: `vezes` entradas, cada uma de uma /24 diferente, com a senha CERTA e o código do app ERRADO (o 10º tranca a
    conta+área em todas as redes)."""
    for i in range(vezes):
        t = inicio + i
        validos = {eq.codigo(id_, t + d) for d in (-30, 0, 30)}
        errado = next(c for c in (f"{n:06d}" for n in range(111111, 999999, 111111)) if c not in validos)
        try:
            ide.entrar(eq.banco, email=eq.email(id_), senha=eq.senha, codigo=errado, area=area, ip=f"203.0.{i + 1}.7",
                       aparelho="Teste", agora=t)
        except ErroDeNegocio as e:
            assert (e.status, e.codigo) == (401, "credenciais_invalidas")
        else:
            raise AssertionError("o código errado entrou")


def test_desbloquear_limpa_o_bloqueio_do_fator(equipe_semeada):
    """ARES-SEC-047: o bloqueio do contador do segundo fator (`sha(conta:<id>:<área>)/sha("fator")`) tem o mesmo prefixo de 64 hex:
    o `desbloquear`, sem mudança, o apaga junto com as linhas do contador, só da conta pedida."""
    eq = equipe_semeada
    fator = _prefixo("a1", "suporte") + "/" + _sha("fator")
    _errar_fator(eq, "a1", AGORA)
    _errar_fator(eq, "f1", AGORA + 20, vezes=3)  # outro membro: contador parcial que não pode sumir
    tinha_f1 = [l for l in _linhas(eq, "equipe_tentativas", "f1", "suporte")]
    assert len(tinha_f1) >= 3
    assert any(b["chave_hash"] == fator for b in eq.banco.todos("SELECT * FROM equipe_bloqueios")), "o fator de a1 deveria estar trancado"
    assert _recusado(eq, "a1", "198.51.100.7", AGORA + 100)  # trancado em qualquer rede, até a que nunca errou

    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo

    assert [b for b in eq.banco.todos("SELECT * FROM equipe_bloqueios") if b["chave_hash"] == fator] == []
    assert _linhas(eq, "equipe_tentativas", "a1", "suporte") == [] and _linhas(eq, "equipe_bloqueios", "a1", "suporte") == []
    assert _linhas(eq, "equipe_tentativas", "f1", "suporte") == tinha_f1
    assert not _recusado(eq, "a1", "198.51.100.7", AGORA + 500)  # entra de uma rede nova


def test_desbloquear_apaga_chaves_por_rede_teto_e_marcador_do_aviso_das_duas_areas(equipe_semeada):
    eq = equipe_semeada
    for k, ip in enumerate((REDE_A, REDE_B, REDE_C, REDE_D)):  # 4 redes x 5 erros = 20: tranca as 4 e dispara o aviso do teto
        _errar(eq, "a1", ip, AGORA + 10 * k)
    _errar(eq, "a1", REDE_A, AGORA + 100, area="admin")
    # Estado de partida: 5 linhas de bloqueio no suporte (4 redes + o marcador do teto), 1 no admin; as linhas do teto e as por rede.
    assert len(_linhas(eq, "equipe_bloqueios", "a1", "suporte")) == 5
    assert eq.banco.um("SELECT 1 AS x FROM equipe_bloqueios WHERE chave_hash = ?", _prefixo("a1", "suporte"))  # marcador
    assert len(_linhas(eq, "equipe_bloqueios", "a1", "admin")) == 1
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ?", _prefixo("a1", "suporte"))["n"] == 20  # teto
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ?", _prefixo("a1", "admin"))["n"] == 5

    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    for tabela in TABELAS_DA_FALHA:
        for area in ("suporte", "admin"):
            assert _linhas(eq, tabela, "a1", area) == [], (tabela, area)
    assert _da_conta(eq, "a1") == 0


def test_desbloquear_nao_toca_as_linhas_por_ip(equipe_semeada):
    eq = equipe_semeada
    _errar(eq, "a1", REDE_A, AGORA)
    _errar(eq, "a1", REDE_B, AGORA + 10, vezes=3)
    por_ip = {ip: eq.banco.todos("SELECT * FROM equipe_tentativas WHERE chave_hash = ? ORDER BY id", _sha("ip:" + ip))
              for ip in (REDE_A, REDE_B)}
    assert len(por_ip[REDE_A]) == 5 and len(por_ip[REDE_B]) == 3

    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    for ip, antes in por_ip.items():
        assert eq.banco.todos("SELECT * FROM equipe_tentativas WHERE chave_hash = ? ORDER BY id", _sha("ip:" + ip)) == antes
    assert _da_conta(eq, "a1") == 0


def test_desbloquear_nao_toca_outro_membro_nem_e_mail_inexistente(equipe_semeada):
    eq = equipe_semeada
    _errar(eq, "a1", REDE_A, AGORA)
    _errar(eq, "s1", REDE_A, AGORA + 10)  # outra conta, na mesma rede e na mesma área
    _errar(eq, "f1", REDE_B, AGORA + 20, vezes=2)
    with pytest.raises(ErroDeNegocio):
        ide.entrar(eq.banco, email="ninguem@orbita.test", senha=ERRADA, codigo="000000", area="suporte", ip=REDE_C, aparelho="T", agora=AGORA + 30)
    fora = _fora_da_conta(eq, "a1")
    assert fora["equipe_bloqueios"] and fora["equipe_tentativas"]  # há o que preservar: s1 bloqueada, f1, os IPs e o e-mail inexistente

    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    assert _fora_da_conta(eq, "a1") == fora
    assert _da_conta(eq, "a1") == 0
    assert _recusado(eq, "s1", REDE_A, AGORA + 200)  # a Sara continua trancada nessa rede


def test_desbloquear_nao_mexe_no_fator_nos_codigos_nem_nas_sessoes(equipe_semeada):
    eq = equipe_semeada
    _login(eq, "a1", REDE_C, AGORA)  # sessão 1 (TOTP: grava o passo)
    ide.entrar(eq.banco, email=eq.email("a1"), senha=eq.senha, recuperacao=eq.recuperacao["a1"][0], area="admin", ip=REDE_C,
               aparelho="Teste", agora=AGORA + 40)  # sessão 2 (gasta 1 código de recuperação)
    _errar(eq, "a1", REDE_A, AGORA + 100)
    antes = _identidade(eq)
    assert len(antes["equipe_sessoes"]) == 2 and any(r["usado_em"] for r in antes["equipe_recuperacao"])

    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    assert _identidade(eq) == antes
    assert _da_conta(eq, "a1") == 0


def test_desbloquear_audita_com_papel_servidor_na_cadeia_de_hashes(equipe_semeada):
    eq = equipe_semeada
    _errar(eq, "a1", REDE_A, AGORA)
    antes = eq.banco.todos("SELECT * FROM auditoria ORDER BY id")
    assert registro.conferir_auditoria(eq.banco) is None

    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    depois = eq.banco.todos("SELECT * FROM auditoria ORDER BY id")
    assert depois[:len(antes)] == antes and len(depois) == len(antes) + 1  # só uma linha nova, as velhas intactas
    a = depois[-1]
    assert (a["acao"], a["papel"], a["equipe_id"], a["alvo_tipo"], a["alvo_id"], a["motivo"]) == (
        "desbloqueou_conta", "servidor", None, "equipe", "a1", None)
    assert a["ip"] is None and a["aparelho"] is None
    assert eq.email("a1") not in str(a)
    assert a["hash_anterior"] == antes[-1]["hash"]
    assert registro.conferir_auditoria(eq.banco) is None  # a cadeia continua íntegra


def test_desbloquear_sem_nada_bloqueado_e_inofensivo_e_ainda_audita(equipe_semeada):
    eq = equipe_semeada
    antes = _identidade(eq)
    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    assert _identidade(eq) == antes
    assert [a["acao"] for a in eq.banco.todos("SELECT acao FROM auditoria")] == ["desbloqueou_conta"]


@pytest.mark.parametrize("email", ["ninguem@orbita.test", "sem-arroba", ""])
def test_desbloquear_email_desconhecido_ou_invalido_recusa_e_nao_muda_nada(equipe_semeada, email):
    eq = equipe_semeada
    _errar(eq, "a1", REDE_A, AGORA)
    foto = (_linhas(eq, "equipe_bloqueios"), _linhas(eq, "equipe_tentativas"), eq.banco.todos("SELECT * FROM auditoria"), _identidade(eq))
    cod, c = _desbloquear(eq, email or " ")
    assert cod == 1 and c.erro.getvalue().strip() and c.saida.getvalue() == ""  # recusa = 1, como no resetar-fator
    assert (_linhas(eq, "equipe_bloqueios"), _linhas(eq, "equipe_tentativas"), eq.banco.todos("SELECT * FROM auditoria"), _identidade(eq)) == foto
    assert "orbita.test" not in c.tudo and "ninguem" not in c.tudo


def test_desbloquear_membro_removido_recusa_e_nao_muda_nada(equipe_semeada):
    eq = equipe_semeada
    _errar(eq, "s1", REDE_A, AGORA)
    eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 's1'")
    foto = (_linhas(eq, "equipe_bloqueios"), _linhas(eq, "equipe_tentativas"), eq.banco.todos("SELECT * FROM auditoria"))
    cod, c = _desbloquear(eq, eq.email("s1"))
    assert cod == 1 and c.erro.getvalue().strip()
    assert (_linhas(eq, "equipe_bloqueios"), _linhas(eq, "equipe_tentativas"), eq.banco.todos("SELECT * FROM auditoria")) == foto
    assert eq.email("s1") not in c.tudo


def test_desbloquear_nao_pede_senha_nem_codigo_e_confirma_em_portugues(equipe_semeada):
    eq = equipe_semeada
    _errar(eq, "a1", REDE_A, AGORA)
    cod, c = _desbloquear(eq)
    assert cod == 0 and c.erro.getvalue() == ""
    assert (c.pedidos_de_senha, c.pedidos_de_codigo) == (0, 0)  # operação do servidor: nada a digitar
    assert "desbloqueada" in c.saida.getvalue().lower()
    assert eq.email("a1") not in c.tudo and "a1" not in c.saida.getvalue().split()  # nem o e-mail nem o id interno


def test_desbloquear_tambem_exige_chave_valida_do_servidor(equipe_semeada):
    """O plano mantém a exigência de EQUIPE_CHAVE_TOTP para os três comandos (admin.md, seção 9): chave curta = recusa, nada muda."""
    eq = equipe_semeada
    _errar(eq, "a1", REDE_A, AGORA)
    foto = (_linhas(eq, "equipe_bloqueios"), _linhas(eq, "equipe_tentativas"), eq.banco.todos("SELECT * FROM auditoria"))
    cod, c = _desbloquear(eq, chave="curta")
    assert cod == 1 and c.erro.getvalue().strip()
    assert (_linhas(eq, "equipe_bloqueios"), _linhas(eq, "equipe_tentativas"), eq.banco.todos("SELECT * FROM auditoria")) == foto


def test_desbloquear_sem_email_e_uso_errado(equipe_semeada):
    c = Cena(equipe_semeada.banco)
    assert c.rodar("desbloquear") == 2
    assert "Uso incorreto" in c.erro.getvalue()


def test_desbloquear_nao_registra_nada_em_log(equipe_semeada, caplog):
    eq = equipe_semeada
    caplog.set_level(logging.DEBUG)
    _errar(eq, "a1", REDE_A, AGORA)
    caplog.clear()  # o login da equipe loga eventos próprios (sem e-mail); aqui vale só o que o comando faz
    cod, c = _desbloquear(eq)
    assert cod == 0, c.tudo
    assert _desbloquear(eq, "ninguem@orbita.test")[0] == 1
    assert caplog.records == [] and caplog.text == ""
    assert eq.email("a1") not in c.tudo


# ---------------------------------------------------------------------------------------------------------------------
# PLAN-012 / C1 (Q-11): `semente-exemplo`. Banco temporário e simulação do Asaas em memória; nada toca banco ou arquivo reais.
# ---------------------------------------------------------------------------------------------------------------------
import uuid  # noqa: E402
from datetime import date  # noqa: E402

from app.asaas_sim.store import Store  # noqa: E402
from app.documentos import cnpj_valido, cpf_valido  # noqa: E402
from app.equipe import semente  # noqa: E402
from app.servicos import assinaturas  # noqa: E402

HOJE = date(2026, 12, 7)  # segunda-feira


def _semente(banco, *, ambiente="development", store=None):
    c = Cena(banco)
    st = store if store is not None else Store()
    cod = comando.main(["semente-exemplo"], banco=banco, saida=c.saida, erro=c.erro, ambiente=ambiente, store=st, hoje=HOJE)
    return cod, c, st


def test_semente_cria_6_clientes_ficticios_e_6_pedidos(banco):
    cod, c, st = _semente(banco)
    assert cod == 0, c.tudo
    us = banco.todos("SELECT id, email FROM usuarios ORDER BY email")
    assert len(us) == 6 and all(u["email"].endswith("@exemplo.com.br") for u in us)
    for u in us:
        assert str(uuid.UUID(u["id"], version=4)) == u["id"]                 # formato real do app (auth.py), sem `cli_`
        assert not u["id"].startswith("cli_") and "exemplo" not in u["id"]
    # documentos com dígito verificador INVÁLIDO; os de Carla e Diego são o mesmo documento
    docs = {r["usuario_id"]: r["cpf_cnpj"] for r in banco.todos("SELECT usuario_id, cpf_cnpj FROM assinantes")}
    assert len(docs) == 6
    for d in docs.values():
        assert len(d) in (11, 14) and not (cpf_valido(d) if len(d) == 11 else cnpj_valido(d)), d
    assert len(set(docs.values())) == 5
    # a senha não é utilizável e a assinatura existe no asaas_sim
    assert all(r["senha_hash"].startswith("!") for r in banco.todos("SELECT senha_hash FROM usuarios"))
    for a in banco.todos("SELECT subscription_id FROM assinaturas"):
        assert st.assinatura(a["subscription_id"])["status"] == "ACTIVE"
        assert [x["status"] for x in st.cobrancas_da_assinatura(a["subscription_id"])] == ["RECEIVED"]
    for ass in banco.todos("SELECT customer_id FROM assinantes"):
        assert ass["customer_id"] in st.clientes

    p = banco.todos("SELECT p.*, u.email FROM pedidos_reembolso p JOIN usuarios u ON u.id = p.usuario_id ORDER BY p.id")
    assert len(p) == 6
    por = {(r["email"].split("@")[0], r["situacao"], r["origem"]): r for r in p}
    abertos = [r for r in p if r["situacao"] == "em_analise"]
    assert len(abertos) == 4 and len({r["usuario_id"] for r in abertos}) == 4    # índice parcial: um aberto por conta
    assert por[("comum", "em_analise", "cliente")]["revisao_manual"] == 0
    assert por[("comum", "em_analise", "cliente")]["prazo"] >= HOJE.isoformat()
    assert por[("vencido", "em_analise", "cliente")]["prazo"] < HOJE.isoformat()
    assert por[("mesma.conta", "em_analise", "cliente")]["revisao_manual"] == 1
    assert por[("mesmo.documento", "em_analise", "cliente")]["revisao_manual"] == 1
    assert ("mesma.conta", "aprovado", "cliente") in por                         # o pedido já decidido
    assert ("externo", "aprovado", "externo") in por
    # a revisão manual é coerente com a regra real (SEC-021): mesma conta e mesmo documento enxergam um aprovado
    for chave in ("mesma.conta", "mesmo.documento"):
        uid = por[(chave, "em_analise", "cliente")]["usuario_id"]
        assert assinaturas._tem_reembolso_aprovado(banco.con, uid) is True
    for chave in ("comum", "vencido"):
        assert assinaturas._tem_reembolso_aprovado(banco.con, por[(chave, "em_analise", "cliente")]["usuario_id"]) is False
    # nada de decisão em curso e nenhum dado fora do domínio de exemplo
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso WHERE decisao_estado IS NOT NULL")["n"] == 0
    assert all("@exemplo.com.br" in r["email"] for r in banco.todos("SELECT email FROM assinantes"))
    assert "@exemplo.com.br" in c.saida.getvalue() and "Nada" not in c.erro.getvalue()


def test_semente_recusa_em_producao_sem_gravar_nem_abrir_o_banco(tmp_path, monkeypatch):
    caminho = tmp_path / "nao-deve-existir.db"
    monkeypatch.setattr(comando, "get_settings", lambda: Settings(database_path=str(caminho), orbita_env="production"))
    c = Cena(None)
    assert comando.main(["semente-exemplo"], saida=c.saida, erro=c.erro, store=Store(), hoje=HOJE) == 1
    assert "production" in c.erro.getvalue() and not caminho.exists()
    # também pelo parâmetro explícito, com banco já migrado
    b = Banco(str(tmp_path / "p.db"))
    migracoes.aplicar(b.con)
    cod, c2, st = _semente(b, ambiente="production")
    assert cod == 1 and "production" in c2.erro.getvalue()
    assert b.um("SELECT COUNT(*) AS n FROM usuarios")["n"] == 0 and not st.clientes


def test_semente_recusa_com_usuario_fora_do_dominio_de_exemplo(banco):
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'cliente@orbita.test', 'Real', 'h')")
    cod, c, st = _semente(banco)
    assert cod == 1 and "fora do domínio" in c.erro.getvalue()
    assert banco.um("SELECT COUNT(*) AS n FROM usuarios")["n"] == 1
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 0 and not st.clientes and not st.assinaturas


@pytest.mark.parametrize("email", [
    "X@EXEMPLO.COM.BR",                    # maiúsculas
    "x@exemplo.com.br ",                   # espaço no fim
    "x@sub.exemplo.com.br",                # subdomínio
    "x@exemplo.com.br.evil.test",          # sufixo a mais
    "x@exemplo.com",                       # domínio parecido
    "x@exemplо.com.br",               # 'о' cirílico no lugar do 'o'
])
def test_semente_recusa_dominios_parecidos(banco, email):
    """C1-4: só o sufixo EXATO "@exemplo.com.br" conta como exemplo; qualquer parecido é usuário de fora."""
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u2', ?, 'X', 'h')", email)
    cod, c, st = _semente(banco)
    assert cod == 1 and "fora do domínio" in c.erro.getvalue()
    assert banco.um("SELECT COUNT(*) AS n FROM usuarios")["n"] == 1
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 0 and not st.clientes


def test_semente_contas_nao_aceitam_nenhuma_senha(banco):
    from app.auth import confere_senha

    assert _semente(banco)[0] == 0
    hashes = [r["senha_hash"] for r in banco.todos("SELECT senha_hash FROM usuarios")]
    assert len(hashes) == 6
    for h in hashes:
        for tentativa in ("", "!exemplo-sem-login", h, "senha-qualquer-123", "exemplo"):
            assert confere_senha(tentativa, h) is False


def test_semente_checa_dentro_da_transacao_de_escrita(banco):
    """C1-2: a conferência do banco roda com o bloqueio de escrita já tomado (BEGIN IMMEDIATE)."""
    vistos = []
    original = semente.transacao

    class Espia:
        def __init__(self, b):
            self.cm = original(b)

        def __enter__(self):
            con = self.cm.__enter__()
            vistos.append(con.in_transaction)
            return con

        def __exit__(self, *a):
            return self.cm.__exit__(*a)

    semente.transacao = Espia
    try:
        assert _semente(banco)[0] == 0
    finally:
        semente.transacao = original
    assert vistos == [True]


def test_semente_recusa_a_segunda_execucao_sem_duplicar(banco):
    assert _semente(banco)[0] == 0
    antes = [banco.um(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("usuarios", "assinantes", "assinaturas", "pedidos_reembolso", "historico_conta")]
    st2 = Store()
    cod, c, _ = _semente(banco, store=st2)
    assert cod == 1 and "já foi aplicada" in c.erro.getvalue()
    assert antes == [banco.um(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("usuarios", "assinantes", "assinaturas", "pedidos_reembolso", "historico_conta")]
    assert antes[0] == 6 and antes[3] == 6 and not st2.clientes


def test_semente_sem_simulacao_do_asaas_recusa(banco, monkeypatch):
    monkeypatch.setattr(comando, "get_settings", lambda: Settings(orbita_env="development", asaas_sim_enabled=False))
    c = Cena(banco)
    assert comando.main(["semente-exemplo"], banco=banco, saida=c.saida, erro=c.erro, hoje=HOJE) == 1
    assert "ASAAS_SIM_ENABLED" in c.erro.getvalue() and banco.um("SELECT COUNT(*) AS n FROM usuarios")["n"] == 0


def test_semente_falha_no_meio_nao_deixa_nada_no_banco(banco, monkeypatch):
    original = semente.json.dumps
    chamadas = {"n": 0}

    def quebra(*a, **k):
        chamadas["n"] += 1
        if chamadas["n"] == 4:
            raise RuntimeError("falha de teste")
        return original(*a, **k)

    monkeypatch.setattr(semente.json, "dumps", quebra)
    with pytest.raises(RuntimeError):
        semente.aplicar(banco, Store(), HOJE)
    assert not banco.con.in_transaction
    assert banco.um("SELECT COUNT(*) AS n FROM usuarios")["n"] == 0
    assert banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 0
