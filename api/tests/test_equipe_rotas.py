"""PLAN-010 F0-T5 (RF-05): toda rota da API da equipe exige sessão, salvo as públicas declaradas em `ROTAS_PUBLICAS`.
A varredura lê as rotas do próprio app: uma rota nova sem a dependência de sessão falha aqui sem editar este arquivo."""
from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import Banco
from app.equipe.main import ROTAS_PUBLICAS, create_equipe_app

S = get_settings()
ORIGENS = {"suporte": S.suporte_url, "admin": S.admin_url}
ESCRITAS = {"POST", "PUT", "PATCH", "DELETE"}


def _preencher(caminho: str) -> str:
    return re.sub(r"\{[^}]+\}", "x1", caminho)


def varrer_sem_sessao(app, area: str) -> list[tuple[str, int]]:
    """Chama cada "METODO /caminho" não público sem cookie, na Origin da área; devolve (rota, status) dos que não deram 401."""
    http = TestClient(app, headers={"Origin": ORIGENS[area]})
    falhas = []
    for rota in app.routes:
        if not isinstance(rota, APIRoute):
            continue
        for metodo in sorted(rota.methods - {"HEAD", "OPTIONS"}):
            nome = f"{metodo} {rota.path}"
            if nome in ROTAS_PUBLICAS:
                continue
            kwargs = {"json": {}} if metodo in ESCRITAS else {}
            status = http.request(metodo, _preencher(rota.path), **kwargs).status_code
            if status != 401:
                falhas.append((nome, status))
    return falhas


@pytest.fixture
def app_equipe(tmp_path):
    return create_equipe_app(Banco(str(tmp_path / "rotas.db")))


def test_rotas_publicas_sao_exatamente_as_declaradas_no_plano():
    # PLAN-014 C8 (D-12): + o resgate do bilhete de troca de área (público por desenho: quem autentica é o bilhete no corpo).
    assert ROTAS_PUBLICAS == frozenset({"GET /saude", "POST /equipe/v1/sessao", "DELETE /equipe/v1/sessao", "POST /equipe/v1/sessao/area/resgate"})


@pytest.mark.parametrize("area", ["suporte", "admin"])
def test_toda_rota_nao_publica_responde_401_sem_sessao(app_equipe, area):
    assert varrer_sem_sessao(app_equipe, area) == []


def test_varredura_enxerga_rotas_protegidas(app_equipe):
    nomes = {f"{m} {r.path}" for r in app_equipe.routes if isinstance(r, APIRoute) for m in r.methods}
    assert "GET /equipe/v1/eu" in nomes and "GET /saude" in nomes and "GET /equipe/eu" not in nomes


def test_varredura_acusa_rota_nova_sem_sessao(app_equipe):
    """Verificação negativa: uma rota sem a dependência de sessão, mesmo só de escrita, precisa ser acusada."""
    @app_equipe.get("/equipe/aberta")
    def aberta():
        return {"ok": True}

    @app_equipe.post("/equipe/v1/clientes/{cliente_id}/nota")
    def escrita_aberta(cliente_id: str):
        return {"ok": True}

    falhas = dict(varrer_sem_sessao(app_equipe, "suporte"))
    assert falhas == {"GET /equipe/aberta": 200, "POST /equipe/v1/clientes/{cliente_id}/nota": 200}


@pytest.mark.parametrize("papel,area", [("suporte", "suporte"), ("admin", "suporte"), ("admin", "admin")])
def test_rota_protegida_responde_200_com_sessao_valida(equipe_como, papel, area):
    http = equipe_como(papel, area)
    r = http.get("/equipe/v1/eu")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["id"] == http.membro_id and corpo["papel"] == papel and corpo["area"] == area


def test_equipe_como_sessao_de_uma_area_nao_vale_na_outra(equipe_como):
    http = equipe_como("admin", "suporte")
    assert http.get("/equipe/v1/eu", headers={"Origin": S.admin_url}).status_code == 401
