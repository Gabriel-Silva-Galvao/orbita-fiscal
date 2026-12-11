"""PLAN-015 C4 (A4-1, L-01, L-10, A4-7): o endereço do Asaas só vem de uma lista fixa; a fábrica do cliente falha fechada.

Nenhum teste lê `api/.env`: todas as configurações são `Settings(_env_file=None, ...)` e `get_settings` é trocado por monkeypatch.
Nenhuma conexão é aberta (a guarda de rede do conftest derruba o teste se abrir).
"""
from __future__ import annotations

import logging

import httpx
import pytest

from app.config import CHAVE_SIMULACAO, Settings, problemas_de_producao

SIM = "http://127.0.0.1:8000/asaas-sim/v3"
SANDBOX = "https://api-sandbox.asaas.com/v3"
PRODUCAO = "https://api.asaas.com/v3"
CHAVE_HMLG = "$aact_hmlg_chave_de_teste_0000000000"


def conf(**k) -> Settings:
    """Sandbox bem configurado, em produção da Órbita; `k` troca os campos."""
    base = dict(orbita_env="production", asaas_sim_enabled=False, cookie_secure=True, asaas_webhook_token="x" * 40,
                asaas_api_key=CHAVE_HMLG, asaas_base_url=SANDBOX, auth_codigo_na_resposta=False, smtp_host="smtp.exemplo.test")
    base.update(k)
    return Settings(_env_file=None, **base)


def conf_sim(**k) -> Settings:
    base = dict(orbita_env="development", asaas_sim_enabled=True, cookie_secure=False, asaas_base_url=SIM,
                asaas_api_key=CHAVE_SIMULACAO, auth_codigo_na_resposta=True)
    base.update(k)
    return Settings(_env_file=None, **base)


def so_endereco(erros: list[str]) -> list[str]:
    return [e for e in erros if "ASAAS_BASE_URL" in e or "Asaas de produção" in e]


# ------------------------------------------------------------------------------------------------------------- A4-1
def test_sandbox_e_simulacao_nas_formas_exatas_sobem():
    assert problemas_de_producao(conf()) == []
    assert problemas_de_producao(conf(asaas_base_url=SANDBOX + "/")) == []
    assert problemas_de_producao(conf_sim()) == []
    assert problemas_de_producao(conf_sim(asaas_base_url="http://127.0.0.1:9123/asaas-sim/v3")) == []


@pytest.mark.parametrize("url", [
    "https://api-sandbox.asaas.com/v2", "http://api-sandbox.asaas.com/v3", "https://api-sandbox.asaas.com:8443/v3",
    "https://usuario:senha@api-sandbox.asaas.com/v3", "https://api-sandbox.asaas.com/v3/extra", "https://api-sandbox.asaas.com/v3?x=1",
    "https://api-sandbox.asaas.com/v3#x", "https://evil.example/v3", "https://api-sandbox.asaas.com.evil.example/v3",
    "https://api-sandbox.asaas.com@evil.example/v3", "ftp://api-sandbox.asaas.com/v3", "", "nao-e-url", "http://127.0.0.1:8000/asaas-sim/v3",
    "https://localhost/v3", "https://203.0.113.7/v3",
])
def test_sem_simulacao_so_o_sandbox_passa(url):
    assert so_endereco(problemas_de_producao(conf(asaas_base_url=url))), url


def test_producao_do_asaas_e_recusada_com_a_frase_do_plano():
    erros = problemas_de_producao(conf(asaas_base_url=PRODUCAO))
    assert any("Asaas de produção só no PLAN-021" in e for e in erros)
    assert not problemas_de_producao(conf(asaas_base_url=PRODUCAO + "/", asaas_api_key="$aact_prod_chave_de_verdade")) == []


@pytest.mark.parametrize("url", [
    SANDBOX, PRODUCAO, "http://localhost:8000/asaas-sim/v3", "https://127.0.0.1:8000/asaas-sim/v3", "http://127.0.0.1/asaas-sim/v3",
    "http://usuario@127.0.0.1:8000/asaas-sim/v3", "http://127.0.0.1:8000/outro", "http://127.0.0.1:8000/asaas-sim/v3/x",
    "http://127.0.0.1:8000@evil.example/asaas-sim/v3", "http://[::1]:8000/asaas-sim/v3", "http://127.0.0.1:0/asaas-sim/v3",
    "http://127.0.0.1:8000/asaas-sim/v3?a=1",
])
def test_com_simulacao_so_o_loopback_exato_passa(url):
    assert so_endereco(problemas_de_producao(conf_sim(asaas_base_url=url))), url


def test_simulacao_fora_do_desenvolvimento_segue_recusada():
    assert any("ASAAS_SIM_ENABLED=true em produção" in e for e in problemas_de_producao(conf_sim(orbita_env="production")))
    assert any("ASAAS_SIM_ENABLED=true" in e for e in problemas_de_producao(conf_sim(cookie_secure=True)))


def test_chave_sem_o_prefixo_do_sandbox_e_so_aviso():
    from app.config import avisos_do_asaas

    assert avisos_do_asaas(conf()) == []
    assert avisos_do_asaas(conf_sim()) == []
    avisos = avisos_do_asaas(conf(asaas_api_key="$aact_prod_chave_de_verdade"))
    assert len(avisos) == 1 and "$aact_hmlg_" in avisos[0] and "chave_de_verdade" not in avisos[0]
    assert problemas_de_producao(conf(asaas_api_key="$aact_prod_chave_de_verdade")) == []  # só aviso: não recusa


def test_mensagem_de_erro_nao_ecoa_usuario_nem_senha_da_url():
    erros = problemas_de_producao(conf(asaas_base_url="https://usuario:senha-secreta@api-sandbox.asaas.com/v3"))
    assert so_endereco(erros) and not any("senha-secreta" in e or "usuario" in e for e in erros)


# ------------------------------------------------------------------------------------------------------ fábrica (L-01, L-10, A4-2)
def test_fabrica_cria_o_cliente_com_tempos_tls_e_sem_redirecionamento_nem_proxy(monkeypatch):
    from app.asaas import client as modulo

    visto: dict = {}
    original = httpx.Client

    class Espiao(original):
        def __init__(self, *a, **k):
            visto.update(k)
            super().__init__(*a, **k)

    monkeypatch.setattr(modulo.httpx, "Client", Espiao)
    cli = modulo.criar_cliente_asaas(conf())
    assert visto["timeout"] == httpx.Timeout(connect=5, read=15, write=10, pool=5)
    assert visto["verify"] is True and visto["follow_redirects"] is False and visto["trust_env"] is False
    assert cli.base_url == SANDBOX and cli.headers["access_token"] == CHAVE_HMLG
    assert cli.http.follow_redirects is False and cli.http.trust_env is False


def test_fabrica_ignora_proxy_do_ambiente(monkeypatch):
    from app.asaas.client import criar_cliente_asaas

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalido:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.invalido:3128")
    cli = criar_cliente_asaas(conf())
    assert cli.http.trust_env is False and cli.http._mounts == {}  # sem proxy montado a partir do ambiente


def test_fabrica_falha_fechada_com_configuracao_invalida():
    from app.asaas.client import ConfiguracaoAsaasInvalida, criar_cliente_asaas

    for ruim in (conf(asaas_base_url="https://evil.example/v3"), conf(asaas_base_url=PRODUCAO), conf(asaas_webhook_token="curto"),
                 conf(asaas_api_key=CHAVE_SIMULACAO), conf_sim(orbita_env="production")):
        with pytest.raises(ConfiguracaoAsaasInvalida) as e:
            criar_cliente_asaas(ruim)
        assert isinstance(e.value, RuntimeError)
        assert "evil.example" not in str(e.value) and CHAVE_SIMULACAO not in str(e.value)


def test_fabrica_registra_so_o_aviso_da_chave_sem_a_chave(caplog):
    from app.asaas.client import criar_cliente_asaas

    with caplog.at_level(logging.WARNING):
        criar_cliente_asaas(conf(asaas_api_key="$aact_prod_chave_de_verdade"))
    assert "$aact_hmlg_" in caplog.text and "chave_de_verdade" not in caplog.text


def test_api_do_cliente_nao_sobe_com_endereco_fora_da_lista(monkeypatch, tmp_path):
    from app import main
    from app.db import Banco

    monkeypatch.setattr(main, "get_settings", lambda: conf(asaas_base_url="https://evil.example/v3"))
    with pytest.raises(RuntimeError):
        main.create_app(banco=Banco(str(tmp_path / "a.db")))


def test_api_da_equipe_nao_sobe_com_endereco_fora_da_lista(monkeypatch, tmp_path):
    """L-01: a API da equipe (que estorna) não passava por `problemas_de_producao`."""
    from app.db import Banco
    from app.equipe import main

    ruim = Settings(_env_file=None, orbita_env="development", asaas_sim_enabled=False, asaas_base_url="https://evil.example/v3",
                    asaas_api_key=CHAVE_HMLG, asaas_webhook_token="x" * 40, equipe_chave_totp="k" * 40)
    monkeypatch.setattr(main, "get_settings", lambda: ruim)
    with pytest.raises(RuntimeError, match="Asaas"):
        main.create_equipe_app(banco=Banco(str(tmp_path / "e.db")))


def test_api_da_equipe_sobe_com_o_sandbox_e_usa_a_fabrica(monkeypatch, tmp_path):
    from app.db import Banco
    from app.equipe import main

    bom = Settings(_env_file=None, orbita_env="development", asaas_sim_enabled=False, asaas_base_url=SANDBOX, asaas_api_key=CHAVE_HMLG,
                   asaas_webhook_token="x" * 40, equipe_chave_totp="k" * 40)
    monkeypatch.setattr(main, "get_settings", lambda: bom)
    app = main.create_equipe_app(banco=Banco(str(tmp_path / "e.db")))
    assert app.state.asaas.http.follow_redirects is False and app.state.asaas.http.trust_env is False


def test_rotinas_nao_criam_cliente_com_endereco_fora_da_lista(monkeypatch):
    from app import config, rotinas

    monkeypatch.setattr(config, "get_settings", lambda: conf(asaas_base_url="https://evil.example/v3"))
    with pytest.raises(RuntimeError):
        rotinas.cliente_das_rotinas()
    monkeypatch.setattr(config, "get_settings", lambda: conf())
    cli = rotinas.cliente_das_rotinas()
    assert cli.http.follow_redirects is False and cli.http.trust_env is False


# --------------------------------------------------------------------------------------------------------------- A4-7
def test_saude_devolve_so_o_tipo_nunca_a_url(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.db import Banco

    for settings, esperado in ((conf(), "sandbox"), (conf_sim(), "simulacao")):
        monkeypatch.setattr(main, "get_settings", lambda s=settings: s)
        http = TestClient(main.create_app(banco=Banco(str(tmp_path / f"{esperado}.db"))))
        r = http.get("/saude")
        assert r.json() == {"ok": True, "asaas": esperado}
        assert "http" not in r.text and "asaas.com" not in r.text


def test_ambiente_asaas():
    from app.config import ambiente_asaas

    assert ambiente_asaas(conf()) == "sandbox" and ambiente_asaas(conf_sim()) == "simulacao"
    assert ambiente_asaas(conf(asaas_base_url=PRODUCAO)) == "producao"
