"""Passo 7 da preparação: API da equipe em processo separado, origens por área, cookie por área e papel em cada rota.
Cobre a lista de admin.md, seção 8: sem sessão (401), sessão de cliente (401), sessão do suporte no admin (401),
papel errado (403) e sem reautenticação (403)."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import Settings, get_settings, problemas_da_equipe
from app.db import Banco
from app.equipe.main import ROTAS_PUBLICAS, create_equipe_app
from app.equipe.sessao import COOKIE, criar_sessao, exige_reautenticacao

S = get_settings()
SUP = {"Origin": S.suporte_url}
ADM = {"Origin": S.admin_url}


@pytest.fixture
def equipe(tmp_path):
    banco = Banco(str(tmp_path / "equipe.db"))
    http = TestClient(create_equipe_app(banco))
    banco.executar("INSERT INTO equipe (id, nome, email, papel) VALUES ('a1', 'Ana Admin', 'ana@orbita.test', 'admin')")
    banco.executar("INSERT INTO equipe (id, nome, email, papel) VALUES ('s1', 'Beto Suporte', 'beto@orbita.test', 'suporte')")
    return http, banco


def _get(http, origem, area=None, token=None, rota="/equipe/v1/eu"):
    h = dict(origem)
    if token:
        h["Cookie"] = f"{COOKIE[area]}={token}"
    return http.get(rota, headers=h)


def test_sem_origem_da_equipe_nada_passa(equipe):
    http, banco = equipe
    criar_sessao(banco, "a1", "suporte", "tok")
    assert http.get("/equipe/v1/eu", headers={"Cookie": f"{COOKIE['suporte']}=tok"}).status_code == 403
    assert _get(http, {"Origin": S.site_url}, "suporte", "tok").status_code == 403


def test_sem_sessao_ou_com_sessao_de_cliente_401(equipe):
    http, _ = equipe
    assert _get(http, SUP).status_code == 401
    r = http.get("/equipe/v1/eu", headers={**SUP, "Cookie": "orbita_sessao=qualquer"})
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "sem_sessao_equipe"


def test_sessao_vale_so_na_propria_area(equipe):
    http, banco = equipe
    criar_sessao(banco, "a1", "suporte", "tok-sup")
    r = _get(http, SUP, "suporte", "tok-sup")
    corpo = r.json()  # `/eu` agora também traz expira_em, ociosa_ate, reauth_ate e acoes (PLAN-010 §6)
    assert r.status_code == 200 and {k: corpo[k] for k in ("id", "nome", "papel", "area")} == {
        "id": "a1", "nome": "Ana Admin", "papel": "admin", "area": "suporte"}
    assert _get(http, ADM, "admin", "tok-sup").status_code == 401  # mesmo token no cookie do admin
    assert _get(http, ADM, "suporte", "tok-sup").status_code == 401  # cookie do suporte mandado ao admin
    # Regressão (achado no teste ao vivo): a tentativa na área errada apagava a sessão certa.
    assert _get(http, SUP, "suporte", "tok-sup").status_code == 200


def test_admin_so_para_o_papel_admin(equipe):
    http, banco = equipe
    criar_sessao(banco, "s1", "admin", "tok-s1")
    r = _get(http, ADM, "admin", "tok-s1")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "papel"
    criar_sessao(banco, "a1", "admin", "tok-a1")
    assert _get(http, ADM, "admin", "tok-a1").json()["area"] == "admin"


def test_sessao_cai_por_ociosidade_tempo_maximo_e_remocao(equipe):
    http, banco = equipe
    agora = time.time()
    criar_sessao(banco, "a1", "suporte", "ociosa", agora=agora - 31 * 60)
    assert _get(http, SUP, "suporte", "ociosa").status_code == 401
    # PLAN-015 C1 (ARES-SEC-051, Q-01 a): a ociosa segue 401, mas a linha NÃO é apagada antes das 8 h (o "Sair" precisa achar o `login_id`).
    assert banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes")["n"] == 1
    criar_sessao(banco, "a1", "suporte", "velha", agora=agora - 9 * 3600)
    banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ?", agora)
    assert _get(http, SUP, "suporte", "velha").status_code == 401
    assert banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes WHERE criada_em < ?", agora - 8 * 3600)["n"] == 0  # a de mais de 8 h é apagada
    criar_sessao(banco, "s1", "suporte", "removido")
    banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 's1'")
    assert _get(http, SUP, "suporte", "removido").status_code == 401


def test_toda_rota_da_equipe_exige_sessao(equipe):
    """Lista lida do próprio app: uma rota nova sem a dependência falha aqui."""
    http, _ = equipe
    rotas = [(r.path, m) for r in http.app.routes if r.path.startswith("/equipe") for m in getattr(r, "methods", [])]
    assert rotas
    for caminho, metodo in rotas:
        if f"{metodo} {caminho}" in ROTAS_PUBLICAS:  # login e logout são públicos por desenho (PLAN-010 §6)
            continue
        r = http.request(metodo, caminho, headers=SUP)
        assert r.status_code == 401, (metodo, caminho, r.status_code)


def test_app_da_equipe_guarda_o_cliente_do_asaas_por_padrao(tmp_path):
    """PLAN-010 F0-T4 (RF-04): sem `asaas`, o app da equipe monta o mesmo cliente padrão da API do cliente."""
    from app.asaas.client import AsaasClient

    app = create_equipe_app(Banco(str(tmp_path / "e.db")))
    assert isinstance(app.state.asaas, AsaasClient)


def test_app_da_equipe_usa_o_cliente_do_asaas_injetado(tmp_path):
    falso = object()
    app = create_equipe_app(Banco(str(tmp_path / "e.db")), asaas=falso)
    assert app.state.asaas is falso


def test_api_do_cliente_nao_tem_rotas_da_equipe(api):
    http, *_ = api
    assert not [p for p in (getattr(r, "path", "") for r in http.app.routes) if p.startswith("/equipe")]
    assert http.get("/equipe/v1/eu").status_code == 404


def test_cors_e_origem_so_das_areas_da_equipe(equipe):
    http, _ = equipe
    pre = {"Access-Control-Request-Method": "POST"}
    assert http.options("/equipe/v1/eu", headers={**SUP, **pre}).headers.get("access-control-allow-origin") == S.suporte_url
    assert "access-control-allow-origin" not in http.options("/equipe/v1/eu", headers={"Origin": S.site_url, **pre}).headers
    assert http.post("/equipe/v1/eu", headers={"Origin": S.site_url}).status_code == 403
    assert http.get("/saude").headers["x-robots-tag"] == "noindex, nofollow"
    assert http.get("/openapi.json").status_code == 404


def test_reautenticacao_vale_5_minutos():
    def req(ate):
        return SimpleNamespace(state=SimpleNamespace(sessao_equipe={"reauth_ate": ate}))

    with pytest.raises(HTTPException) as e:
        exige_reautenticacao(req(None))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        exige_reautenticacao(req(time.time() - 1))
    exige_reautenticacao(req(time.time() + 60))


def test_configuracao_de_producao_da_equipe():
    ok = Settings(orbita_env="production", suporte_url="https://suporte.orbita.test", admin_url="https://admin.orbita.test",
                  site_url="https://orbita.test",
                  # PLAN-010 F1-T4 (decisão do dono, 03/12/2026): produção completa também exige estes quatro.
                  cookie_secure=True, smtp_host="smtp.exemplo.test", admin_ips="203.0.113.0/24", equipe_chave_totp="k" * 40)
    assert problemas_da_equipe(ok) == []
    ruim = Settings(orbita_env="production", suporte_url="http://localhost:4322", admin_url="http://localhost:4322")
    erros = " ".join(problemas_da_equipe(ruim))
    assert "iguais" in erros and "sem https" in erros and "localhost" in erros
