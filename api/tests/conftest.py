"""Monta a API inteira para os testes: banco temporário, simulação do Asaas e entrega real
dos webhooks da simulação para a rota /webhooks/asaas da própria API."""
from __future__ import annotations

import ipaddress
import os
import socket

# Os testes rodam contra a simulação do Asaas, que fica desligada por padrão (item 17).
os.environ.setdefault("ASAAS_SIM_ENABLED", "true")
os.environ.setdefault("ORBITA_ENV", "development")  # ARES-SEC-006: produção é o padrão
# PLAN-010 F1-T4: chave TOTP FALSA, só dos testes (constante pública em app.config; `problemas_da_equipe` a recusa em produção).
from app.config import CHAVE_TOTP_TESTE  # noqa: E402

os.environ.setdefault("EQUIPE_CHAVE_TOTP", CHAVE_TOTP_TESTE)

import pytest  # noqa: E402
from fastapi.testclient import TestClient

from app.asaas.client import AsaasClient
from app.asaas_sim.store import Store
from app.config import get_settings
from app.db import Banco
from app.main import create_app


def pytest_configure(config):
    """Marcadores do PLAN-009 / B5 (rodar separado: `-m corridas` ou `-m desempenho`)."""
    config.addinivalue_line("markers", "corridas: corridas com processos de verdade (spawn) sobre um SQLite compartilhado")
    config.addinivalue_line("markers", "desempenho: medicao de desempenho, nao bloqueante")


HOSTS_PERMITIDOS = {"localhost", "127.0.0.1", "::1", "testserver"}


class RedeBloqueada(AssertionError):
    """Um teste tentou falar com fora de loopback. É AssertionError para não ser engolida como erro de conexão."""


class Guarda:
    def __init__(self) -> None:
        self.tentativas: list[str] = []
        self.esperadas = False


def _host_local(host: object) -> bool:
    if host in (None, "") or str(host).lower() in HOSTS_PERMITIDOS:
        return True
    try:
        return ipaddress.ip_address(str(host).strip("[]")).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def guarda_de_rede(monkeypatch):
    """PLAN-015 C4, guarda de rede GLOBAL: DNS de nome que não seja local e `connect` para IP que não seja loopback levantam
    RedeBloqueada em qualquer teste. No fim, qualquer tentativa registrada derruba o teste, mesmo que o código tenha engolido a
    exceção (`g.esperadas = True` só nos testes que provam a própria guarda). Vale só no processo do pytest (os processos de corrida
    filhos não carregam o conftest)."""
    g = Guarda()
    getaddrinfo_original = socket.getaddrinfo
    connect_original, connect_ex_original = socket.socket.connect, socket.socket.connect_ex

    def getaddrinfo(host, *a, **k):
        if not _host_local(host):
            g.tentativas.append(f"dns:{host}")
            raise RedeBloqueada(f"consulta DNS externa bloqueada: {host!r}")
        return getaddrinfo_original(host, *a, **k)

    def checar(endereco):
        if isinstance(endereco, tuple) and endereco and not _host_local(endereco[0]):
            g.tentativas.append(f"connect:{endereco[0]}")
            raise RedeBloqueada(f"conexão externa bloqueada: {endereco[0]!r}")

    def connect(self, endereco):
        checar(endereco)
        return connect_original(self, endereco)

    def connect_ex(self, endereco):
        checar(endereco)
        return connect_ex_original(self, endereco)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    yield g
    if not g.esperadas:
        assert not g.tentativas, f"teste abriu conexão externa: {g.tentativas}"


@pytest.fixture(autouse=True)
def sem_espera_nas_novas_tentativas(monkeypatch):
    """PLAN-015 C4: o cliente do Asaas repete GET com espera de 0,5 s e 1,5 s; nos testes ninguém espera de verdade."""
    monkeypatch.setattr("app.asaas.client._dormir", lambda segundos: None)


@pytest.fixture
def api(tmp_path):
    settings = get_settings()
    store = Store()
    holder: dict = {}

    def enviar(url: str, corpo: dict, headers: dict) -> int:
        # A simulação "chama" o webhook: entrega direto na API sob teste.
        caminho = url.split(settings.api_public_url, 1)[-1]
        return holder["http"].post(caminho, json=corpo, headers=headers).status_code

    store.enviar = enviar
    banco = Banco(str(tmp_path / "teste.db"))
    app = create_app(store=store, banco=banco, asaas=None)
    http = TestClient(app)
    holder["http"] = http
    app.state.asaas = AsaasClient("http://testserver/asaas-sim/v3", settings.asaas_api_key, http=http)
    return http, store, banco


@pytest.fixture
def equipe_como(tmp_path):
    """PLAN-010 F0-T5: `equipe_como(papel, area)` cria um membro fictício da equipe (e-mail @orbita.test) e devolve um
    cliente HTTP da API da equipe já com o cookie de sessão da `area` ("suporte" ou "admin") e a `Origin` dessa área.
    O cliente expõe `.banco` e `.membro_id`. Chamadas repetidas na mesma função de teste compartilham o banco."""
    import secrets

    from app.equipe.main import create_equipe_app
    from app.equipe.sessao import COOKIE, criar_sessao

    settings = get_settings()
    banco = Banco(str(tmp_path / "equipe.db"))
    app = create_equipe_app(banco)

    def fabrica(papel: str, area: str) -> TestClient:
        membro_id = "m" + secrets.token_hex(4)
        banco.executar(
            "INSERT INTO equipe (id, nome, email, papel) VALUES (?, ?, ?, ?)",
            membro_id, f"Membro {papel}", f"{membro_id}@orbita.test", papel,
        )
        token = secrets.token_urlsafe(16)
        criar_sessao(banco, membro_id, area, token)
        origem = settings.suporte_url if area == "suporte" else settings.admin_url
        http = TestClient(app, headers={"Origin": origem, "Cookie": f"{COOKIE[area]}={token}"})
        http.banco = banco
        http.membro_id = membro_id
        return http

    return fabrica


SENHA_EQUIPE_TESTE = "Cavalo-Bateria-Grampo-42"  # fictícia, só dos testes; passa por `validar_senha_nova`


class EquipeSemeada:
    """PLAN-010 F1-T4: banco com a equipe fictícia `a1` (admin), `f1` (financeiro) e `s1` (suporte), todos `@orbita.test`, com a
    mesma senha (`SENHA_EQUIPE_TESTE`), fator TOTP cadastrado e 10 códigos de recuperação cada. `codigo(id, agora)` dá o TOTP
    certo para o instante `agora`; `recuperacao[id]` lista os códigos de recuperação (em claro, só no teste)."""

    def __init__(self, banco: Banco):
        from app import auth, migracoes
        from app.servicos import totp

        self.banco = banco
        self.senha = SENHA_EQUIPE_TESTE
        self.recuperacao: dict[str, list[str]] = {}
        self._totp = totp
        with banco.trava:
            migracoes.aplicar(banco.con)
        senha_hash = auth.hash_senha(self.senha)
        for id_, nome, papel in (("a1", "Ana Admin", "admin"), ("f1", "Fabio Financeiro", "financeiro"), ("s1", "Sara Suporte", "suporte")):
            banco.executar(
                "INSERT INTO equipe (id, nome, email, papel, senha_hash) VALUES (?, ?, ?, ?, ?)",
                id_, nome, f"{id_}@orbita.test", papel, senha_hash,
            )
            banco.executar(
                "INSERT INTO equipe_fator (equipe_id, versao, sal, ultimo_passo, ativado_em) VALUES (?, 1, ?, 0, ?)",
                id_, totp.novo_sal(), 1.0,
            )
            codigos = totp.gerar_codigos_recuperacao(10)
            self.recuperacao[id_] = codigos
            for c in codigos:
                banco.executar(
                    "INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES (?, ?, ?)",
                    id_, totp.hash_codigo_recuperacao(c), 1.0,
                )

    def email(self, id_: str) -> str:
        return f"{id_}@orbita.test"

    def codigo(self, id_: str, agora: float) -> str:
        sal = self.banco.um("SELECT sal FROM equipe_fator WHERE equipe_id = ?", id_)["sal"]
        return self._totp.totp(self._totp.derivar_segredo(os.environ["EQUIPE_CHAVE_TOTP"], id_, sal), agora)


@pytest.fixture
def equipe_semeada(tmp_path):
    return EquipeSemeada(Banco(str(tmp_path / "identidade.db")))


def entrar(http, banco, uid: str = "u1", email: str = "teste@exemplo.com") -> None:
    """Cria a conta e a sessão direto no banco e põe o cookie no cliente (o login em si é testado em test_auth)."""
    import secrets
    import time

    from app import auth

    if not banco.um("SELECT 1 FROM usuarios WHERE id = ?", uid):
        banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Teste Silva', 'x')", uid, email)
    token = secrets.token_urlsafe(16)
    banco.executar("INSERT INTO sessoes (token_hash, usuario_id, expira, id) VALUES (?, ?, ?, ?)", auth._sha(token), uid, time.time() + 3600, uid[:16])
    http.cookies.set(auth.COOKIE_SESSAO, token)
