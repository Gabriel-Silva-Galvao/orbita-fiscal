"""Item 17: a API não sobe com configuração perigosa (docs/backend-e-seguranca.md, S1, S2 e S4)."""
from __future__ import annotations

import pytest

from app.config import CHAVE_SIMULACAO, TOKEN_WEBHOOK_EXEMPLO, Settings, get_settings, problemas_de_producao


def conf(**k):
    base = dict(orbita_env="production", asaas_sim_enabled=False, cookie_secure=True, asaas_webhook_token="x" * 40,
                asaas_api_key="$aact_hmlg_chave_de_verdade", auth_codigo_na_resposta=False, smtp_host="smtp.exemplo.test",
                asaas_base_url="https://api-sandbox.asaas.com/v3")  # PLAN-015 C4: sem simulação, só o sandbox passa
    base.update(k)
    return Settings(_env_file=None, **base)


def test_producao_bem_configurada_sobe():
    assert problemas_de_producao(conf()) == []


def test_simulacao_nao_roda_em_producao():
    assert problemas_de_producao(conf(asaas_sim_enabled=True))


def test_segredos_de_exemplo_e_codigo_na_resposta_sao_recusados():
    assert problemas_de_producao(conf(asaas_webhook_token=TOKEN_WEBHOOK_EXEMPLO))
    assert problemas_de_producao(conf(asaas_webhook_token="curto"))
    assert problemas_de_producao(conf(asaas_api_key=CHAVE_SIMULACAO))
    assert problemas_de_producao(conf(auth_codigo_na_resposta=True))


def test_desenvolvimento_com_simulacao_sobe():
    assert problemas_de_producao(conf(orbita_env="development", smtp_host="", asaas_sim_enabled=True, cookie_secure=False, asaas_webhook_token=TOKEN_WEBHOOK_EXEMPLO,
                                      asaas_api_key=CHAVE_SIMULACAO, auth_codigo_na_resposta=True,
                                      asaas_base_url="http://127.0.0.1:8000/asaas-sim/v3")) == []


def test_create_app_recusa_subir(monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("ASAAS_SIM_ENABLED", "false")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="ASAAS_WEBHOOK_TOKEN"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_webhook_recusa_token_errado(api):
    http, *_ = api
    assert http.post("/webhooks/asaas", json={"id": "e1", "event": "PAYMENT_RECEIVED"}).status_code == 401
    r = http.post("/webhooks/asaas", json={"id": "e1", "event": "PAYMENT_RECEIVED"}, headers={"asaas-access-token": "errado"})
    assert r.status_code == 401


def test_simulacao_em_producao_e_recusada_mesmo_sem_cookie_secure():
    """Regressão ARES-SEC-006: com COOKIE_SECURE=false, a simulação (que libera acesso sem pagar e aceita o token
    público do webhook) subia sem erro num servidor de produção. Agora produção é declarada por ORBITA_ENV."""
    erros = problemas_de_producao(conf(orbita_env="production", asaas_sim_enabled=True, cookie_secure=False))
    assert any("ASAAS_SIM_ENABLED=true em produção" in e for e in erros)
    assert any("COOKIE_SECURE=false em produção" in e for e in erros)


def test_producao_e_o_padrao():
    import os

    antes = os.environ.pop("ORBITA_ENV", None)
    try:
        assert Settings(_env_file=None).orbita_env == "production"
    finally:
        if antes is not None:
            os.environ["ORBITA_ENV"] = antes


def test_simulacao_so_roda_em_localhost():
    base = dict(orbita_env="development", asaas_sim_enabled=True, cookie_secure=False, asaas_base_url="http://127.0.0.1:8000/asaas-sim/v3")
    assert any("fora de localhost" in e for e in problemas_de_producao(conf(**base, site_url="https://orbitafiscal.com.br")))
    assert any("fora de localhost" in e for e in problemas_de_producao(conf(**base, api_public_url="https://api.orbitafiscal.com.br")))


def test_producao_sem_smtp_nao_sobe():
    """Regressão ARES-QA-007 (S4): sem SMTP, o código do 2FA ia para o log; em produção a API se recusa a subir."""
    assert any("SMTP_HOST vazio" in e for e in problemas_de_producao(conf(smtp_host="")))
    assert problemas_de_producao(conf(orbita_env="development", smtp_host="", asaas_sim_enabled=True, cookie_secure=False,
                                      asaas_base_url="http://127.0.0.1:8000/asaas-sim/v3")) == []


def test_docs_fechados_em_producao(monkeypatch, tmp_path, api):
    """Regressão ARES-QA-005 (S6): /docs e /openapi.json mostravam todas as rotas a qualquer um, também em produção."""
    from fastapi.testclient import TestClient

    from app.db import Banco
    from app.main import create_app

    http, *_ = api  # desenvolvimento: continuam abertos
    assert http.get("/docs").status_code == 200 and http.get("/openapi.json").status_code == 200

    for k, v in {"ORBITA_ENV": "production", "ASAAS_SIM_ENABLED": "false", "COOKIE_SECURE": "true", "SMTP_HOST": "smtp.exemplo.test",
                 "ASAAS_WEBHOOK_TOKEN": "x" * 40, "ASAAS_API_KEY": "$aact_hmlg_chave_de_verdade", "AUTH_CODIGO_NA_RESPOSTA": "false",
                 "ASAAS_BASE_URL": "https://api-sandbox.asaas.com/v3"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    try:
        prod = TestClient(create_app(banco=Banco(str(tmp_path / "prod.db"))))
        for caminho in ("/docs", "/redoc", "/openapi.json"):
            assert prod.get(caminho).status_code == 404, caminho
        assert prod.get("/saude").status_code == 200
    finally:
        get_settings.cache_clear()


# --- PLAN-010 F1-T4: configuração do login da equipe (RNF-04, DN-07, DN-09, DN-12) ----------------------------------

def equipe(**k):
    base = dict(orbita_env="production", suporte_url="https://suporte.orbita.test", admin_url="https://admin.orbita.test",
                site_url="https://orbita.test", cookie_secure=True, smtp_host="smtp.exemplo.test", admin_ips="203.0.113.0/24",
                equipe_chave_totp="k" * 40)
    base.update(k)
    return Settings(_env_file=None, **base)


def test_equipe_em_producao_bem_configurada_sobe():
    from app.config import problemas_da_equipe

    assert problemas_da_equipe(equipe()) == []


@pytest.mark.parametrize("ambiente", ["production", "development"])
def test_chave_totp_curta_e_recusada_em_qualquer_ambiente(ambiente):
    from app.config import problemas_da_equipe

    for curta in ("curta", "k" * 31):
        assert any("EQUIPE_CHAVE_TOTP" in e and "32" in e for e in problemas_da_equipe(equipe(orbita_env=ambiente, equipe_chave_totp=curta)))
    assert not any("EQUIPE_CHAVE_TOTP" in e for e in problemas_da_equipe(equipe(orbita_env=ambiente, equipe_chave_totp="k" * 32)))


def test_chave_totp_de_teste_e_recusada_em_producao():
    from app.config import CHAVE_TOTP_TESTE, problemas_da_equipe

    assert len(CHAVE_TOTP_TESTE) >= 32  # a chave de teste respeita o mínimo; é recusada por ser pública
    assert any("chave de teste" in e for e in problemas_da_equipe(equipe(equipe_chave_totp=CHAVE_TOTP_TESTE)))
    assert not any("EQUIPE_CHAVE_TOTP" in e for e in problemas_da_equipe(equipe(orbita_env="development", equipe_chave_totp=CHAVE_TOTP_TESTE)))


def test_chave_totp_vazia_so_vale_no_desenvolvimento():
    from app.config import problemas_da_equipe

    assert any("EQUIPE_CHAVE_TOTP vazia" in e for e in problemas_da_equipe(equipe(equipe_chave_totp="")))
    assert problemas_da_equipe(equipe(orbita_env="development", equipe_chave_totp="", cookie_secure=False, smtp_host="", admin_ips="",
                                      suporte_url="http://localhost:4322", admin_url="http://localhost:4323", site_url="http://localhost:4321")) == []


def test_producao_da_equipe_recusa_sem_cookie_secure_smtp_ou_admin_ips():
    from app.config import problemas_da_equipe

    assert any("COOKIE_SECURE=false" in e for e in problemas_da_equipe(equipe(cookie_secure=False)))
    assert any("SMTP_HOST vazio" in e for e in problemas_da_equipe(equipe(smtp_host="")))
    assert any("ADMIN_IPS vazio" in e for e in problemas_da_equipe(equipe(admin_ips="")))
    assert any("ADMIN_IPS vazio" in e for e in problemas_da_equipe(equipe(admin_ips="  ")))


def test_desenvolvimento_da_equipe_sobe_sem_cookie_secure_smtp_nem_admin_ips():
    from app.config import problemas_da_equipe

    erros = problemas_da_equipe(equipe(orbita_env="development", cookie_secure=False, smtp_host="", admin_ips="",
                                       suporte_url="http://localhost:4322", admin_url="http://localhost:4323", site_url="http://localhost:4321"))
    assert erros == []


def test_admin_ips_com_faixa_invalida_e_recusado():
    from app.config import problemas_da_equipe

    for ruim in ("203.0.113.0/24, banana", "999.1.1.1", "203.0.113.0/99"):
        assert any("ADMIN_IPS tem uma faixa inválida" in e for e in problemas_da_equipe(equipe(orbita_env="development", admin_ips=ruim)))
    assert problemas_da_equipe(equipe(admin_ips="203.0.113.0/24, 2001:db8::/32, 198.51.100.7")) == []


@pytest.mark.parametrize("so_separadores", [",", ", ,", ",,,", " , "])
def test_ares_qa_080_admin_ips_so_de_separadores_e_recusado_em_producao(so_separadores):
    """ARES-QA-080: `ADMIN_IPS` só com vírgulas e espaços não tem faixa nenhuma; `rede.ip_permitido` deixaria todo IP entrar."""
    from app.config import problemas_da_equipe

    assert any("ADMIN_IPS vazio em produção" in e for e in problemas_da_equipe(equipe(admin_ips=so_separadores)))


@pytest.mark.parametrize("com_sobra", ["203.0.113.0/24,", ",203.0.113.0/24"])
def test_ares_qa_080_faixa_com_virgula_sobrando_e_aceita(com_sobra):
    """Guarda da QA-080: uma faixa válida com vírgula sobrando continua aceita em produção."""
    from app.config import problemas_da_equipe

    assert problemas_da_equipe(equipe(admin_ips=com_sobra)) == []


def test_limites_do_login_da_equipe_sao_configuraveis(monkeypatch):
    from app.config import problemas_da_equipe

    padrao = Settings(_env_file=None)
    assert (padrao.equipe_limite_conta, padrao.equipe_limite_ip, padrao.equipe_janela_s, padrao.equipe_bloqueio_s,
            padrao.equipe_retencao_tentativas_dias) == (5, 20, 900, 900, 30)
    assert padrao.admin_ips == ""
    for k, v in {"EQUIPE_LIMITE_CONTA": "3", "EQUIPE_LIMITE_IP": "7", "EQUIPE_JANELA_S": "60", "EQUIPE_BLOQUEIO_S": "120",
                 "EQUIPE_RETENCAO_TENTATIVAS_DIAS": "10", "ADMIN_IPS": "10.0.0.0/8"}.items():
        monkeypatch.setenv(k, v)
    s = Settings(_env_file=None)
    assert (s.equipe_limite_conta, s.equipe_limite_ip, s.equipe_janela_s, s.equipe_bloqueio_s, s.equipe_retencao_tentativas_dias) == (3, 7, 60, 120, 10)
    assert s.admin_ips == "10.0.0.0/8"
    # limite inválido é recusado
    assert any("EQUIPE_LIMITE_CONTA" in e for e in problemas_da_equipe(equipe(equipe_limite_conta=0)))


def test_alerta_da_conta_da_equipe_e_configuravel_e_validado(monkeypatch):
    """ARES-SEC-046: `EQUIPE_ALERTA_CONTA` (padrão 20) é o teto de falhas por conta+área, somando redes, que só AVISA os Admins."""
    from app.config import problemas_da_equipe

    assert Settings(_env_file=None).equipe_alerta_conta == 20
    monkeypatch.setenv("EQUIPE_ALERTA_CONTA", "12")
    assert Settings(_env_file=None).equipe_alerta_conta == 12
    assert problemas_da_equipe(equipe(equipe_alerta_conta=20)) == []
    assert any("EQUIPE_ALERTA_CONTA" in e for e in problemas_da_equipe(equipe(equipe_alerta_conta=0)))
    # o teto não pode ser menor que o limite por rede: avisaria antes de qualquer bloqueio
    assert any("EQUIPE_ALERTA_CONTA" in e for e in problemas_da_equipe(equipe(equipe_limite_conta=5, equipe_alerta_conta=4)))


def test_limite_fator_padrao_10_e_validado(monkeypatch):
    """ARES-SEC-047: `EQUIPE_LIMITE_FATOR` (padrão 10) é o limite de tentativas com a senha certa e o segundo fator recusado, por
    conta+área, somando as redes, na janela; precisa ser 1 ou mais."""
    from app.config import problemas_da_equipe

    assert Settings(_env_file=None).equipe_limite_fator == 10
    monkeypatch.setenv("EQUIPE_LIMITE_FATOR", "3")
    assert Settings(_env_file=None).equipe_limite_fator == 3
    assert problemas_da_equipe(equipe()) == []
    assert problemas_da_equipe(equipe(equipe_limite_fator=1)) == []
    for ruim in (0, -1):
        assert any("EQUIPE_LIMITE_FATOR precisa ser 1 ou mais." in e for e in problemas_da_equipe(equipe(equipe_limite_fator=ruim)))


def test_equipe_nao_sobe_com_chave_curta(tmp_path, monkeypatch):
    from app.db import Banco
    from app.equipe.main import create_equipe_app

    monkeypatch.setenv("EQUIPE_CHAVE_TOTP", "curta")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="EQUIPE_CHAVE_TOTP"):
            create_equipe_app(Banco(str(tmp_path / "e.db")))
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
