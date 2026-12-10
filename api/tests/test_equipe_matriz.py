"""PLAN-010 F1-T7 (secao 6 contrato, secao 7 matriz, secao 9 "Matriz HTTP"): matriz HTTP da API da equipe e contrato versionado.

Verificacao sobre codigo existente, sem codigo de producao novo. O login real (senha + TOTP) e os helpers vem de `test_equipe_v1`
(importados, nao copiados). Pessoas e e-mails ficticios (`@orbita.test`).

Contrato (`contrato_equipe.json`): `app.openapi()` e gerado em memoria (a API da equipe tem `openapi_url=None`, entao nao ha
`/openapi.json`) e comparado ao snapshot. Para atualizar o snapshot DE PROPOSITO depois de uma mudanca de contrato revisada:
`python -c "import tests.test_equipe_matriz as m; m.escrever_snapshot('<arquivo>')"` (em `api/`, com `PYTHONPATH=.`), revise o diff e
commite junto com o plano que muda o contrato.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings
from app.equipe.main import ROTAS_PUBLICAS, create_equipe_app
from app.equipe.sessao import COOKIE
from app.servicos import permissoes
from tests.conftest import entrar
from tests.test_equipe_v1 import (  # noqa: F401  (`v1` e fixture: precisa estar no namespace deste modulo)
    EU, ORIGEM, REAUTH, SESSAO, com_cookie, configurar, cookie_de, corpo, liberar_passo, login, n_sessoes, n_tentativas, reauth, v1,
)

S = get_settings()
SNAPSHOT = Path(__file__).with_name("contrato_equipe.json")
ID_DO_PAPEL = {"suporte": "s1", "financeiro": "f1", "admin": "a1"}
CELULAS = [(p, a) for a in ("suporte", "admin") for p in ("suporte", "financeiro", "admin")]  # papel x area = 6 celulas
PERMITIDAS = [c for c in CELULAS if c[1] == "suporte" or c[0] == "admin"]  # `admin.` so aceita o papel admin
RECUSADAS = [c for c in CELULAS if c not in PERMITIDAS]
ids_celula = lambda c: f"{c[0]}-em-{c[1]}"  # noqa: E731
ACOES_DA_CELULA = lambda papel, area: [a for a in permissoes.ACOES if permissoes.pode(papel, area, a)]  # noqa: E731


def visto(r):
    """Invariantes de TODA resposta da equipe: `Cache-Control: no-store` e, em erro, `detail.{codigo,mensagem}` (e so isso)."""
    assert r.headers.get("cache-control") == "no-store", (r.request.method, r.request.url.path, r.status_code)
    if r.status_code >= 400:
        d = r.json().get("detail")
        # `campos` (so nomes de campo, nunca valores) e o unico extra permitido, so no 422 (erros.py)
        assert isinstance(d, dict) and {"codigo", "mensagem"} <= set(d) <= {"codigo", "mensagem", "campos"}, (r.request.method, r.request.url.path, r.status_code, r.text)
        assert "campos" not in d or (r.status_code == 422 and all(isinstance(c, str) and re.match(r"^(body|query|path|header|cookie)\.", c) for c in d["campos"]))
        assert isinstance(d["codigo"], str) and d["codigo"] and isinstance(d["mensagem"], str) and d["mensagem"]
    return r


def codigo_de(r) -> str:
    return r.json()["detail"]["codigo"]


# ----------------------------------------------------------------------------------------------------------------------
# Celulas papel x area (6): sessao semeada direto no banco (`equipe_como`) e login real
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("celula", CELULAS, ids=ids_celula)
def test_eu_por_celula_200_com_acoes_da_matriz_ou_403_papel(equipe_como, celula):
    papel, area = celula
    http = equipe_como(papel, area)
    r = visto(http.get(EU))
    if celula in PERMITIDAS:
        assert r.status_code == 200, r.text
        d = r.json()
        assert set(d) == {"id", "nome", "papel", "area", "expira_em", "ociosa_ate", "reauth_ate", "acoes"}
        assert d["papel"] == papel and d["area"] == area and d["id"] == http.membro_id and d["reauth_ate"] is None
        assert d["acoes"] == ACOES_DA_CELULA(papel, area)  # `/eu` espelha `permissoes.pode` para esta celula
        assert {"ver_propria_sessao", "sair", "reautenticar"} <= set(d["acoes"])
    else:
        assert r.status_code == 403 and codigo_de(r) == "papel"  # defesa em profundidade: sessao forcada no banco, mesmo assim 403


@pytest.mark.parametrize("celula", CELULAS, ids=ids_celula)
def test_reautenticar_por_celula_corpo_invalido_422_ou_403(equipe_como, celula):
    http = equipe_como(*celula)
    esperado = 422 if celula in PERMITIDAS else 403  # a dependencia de sessao/papel roda antes da validacao do corpo
    for ruim in ({}, {"senha": "x", "codigo": "123456", "admin": True}):
        r = visto(http.post(REAUTH, json=ruim))
        assert r.status_code == esperado, (celula, ruim, r.text)
    if celula in RECUSADAS:
        assert codigo_de(r) == "papel"
    else:
        assert codigo_de(r) == "entrada_invalida"


@pytest.mark.parametrize("celula", CELULAS, ids=ids_celula)
def test_logout_por_celula_e_sempre_204_idempotente(equipe_como, celula):
    http = equipe_como(*celula)
    for _ in range(2):
        r = visto(http.delete(SESSAO))
        assert r.status_code == 204 and r.content == b""
    assert visto(http.get(EU)).status_code == 401  # a sessao morreu, qualquer que seja o papel


@pytest.mark.parametrize("celula", CELULAS, ids=ids_celula)
def test_login_real_por_celula_200_ou_403_papel_e_eu_confere_com_a_matriz(v1, celula):
    papel, area = celula
    http, eq = v1
    r = visto(login(http, eq, ID_DO_PAPEL[papel], area))
    if celula in RECUSADAS:
        assert r.status_code == 403 and codigo_de(r) == "papel"
        assert "set-cookie" not in r.headers and n_sessoes(eq) == 0 and n_tentativas(eq) == 0
        return
    assert r.status_code == 200, r.text
    nome, token = cookie_de(r)
    assert nome == COOKIE[area]
    eu = visto(http.get(EU, headers=com_cookie(area, token)))
    assert eu.status_code == 200 and eu.json()["acoes"] == ACOES_DA_CELULA(papel, area)
    re_ = visto(reauth(http, eq, area, token, ID_DO_PAPEL[papel]))
    assert re_.status_code == 200 and set(re_.json()) == {"reauth_ate"}
    _, novo = cookie_de(re_)
    assert visto(http.get(EU, headers=com_cookie(area, token))).status_code == 401  # token antigo revogado
    assert visto(http.delete(SESSAO, headers=com_cookie(area, novo))).status_code == 204
    assert visto(http.get(EU, headers=com_cookie(area, novo))).status_code == 401  # logout revoga no servidor


# ----------------------------------------------------------------------------------------------------------------------
# Varredura de TODA rota/metodo do app (derivada do proprio app) x area, sem sessao
# ----------------------------------------------------------------------------------------------------------------------

def rotas_do_app(app) -> list[tuple[str, str]]:
    """(metodo, caminho) de cada rota, achando tambem as de `include_router` (que `app.routes` aninha em `_IncludedRouter`)."""
    achadas = set()
    for caminho, ops in app.openapi()["paths"].items():
        for metodo in ops:
            achadas.add((metodo.upper(), caminho))
    return sorted(achadas)


@pytest.fixture
def app_equipe(v1):
    return v1[0].app


@pytest.mark.parametrize("area", ["suporte", "admin"])
def test_toda_rota_e_metodo_sem_sessao_publica_ou_401(app_equipe, area):
    http = TestClient(app_equipe)
    rotas = rotas_do_app(app_equipe)
    assert len(rotas) == 17  # 5 do PLAN-010 + 4 de Clientes (PLAN-012 C3) + 2 de leitura de Reembolsos (PLAN-012 C5) + 1 de decisão (PLAN-012 C6) + 3 de Auditoria (PLAN-014 C4) + 2 da troca de área (PLAN-014 C8)
    for metodo, caminho in rotas:
        r = visto(http.request(metodo, caminho, headers={"Origin": ORIGEM[area]}, **({"json": {}} if metodo == "POST" else {})))
        if f"{metodo} {caminho}" in ROTAS_PUBLICAS:
            assert r.status_code in (200, 204, 422), (metodo, caminho, r.status_code)
        else:
            assert r.status_code == 401 and codigo_de(r) == "sem_sessao_equipe", (metodo, caminho, r.status_code)


@pytest.mark.parametrize("caminho,definidos", [
    ("/saude", {"GET"}), (SESSAO, {"POST", "DELETE"}), (REAUTH, {"POST"}), (EU, {"GET"}),
])
def test_metodo_nao_declarado_leva_405_com_formato_de_erro(app_equipe, caminho, definidos):
    http = TestClient(app_equipe)
    for metodo in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        if metodo in definidos:
            continue
        r = visto(http.request(metodo, caminho, headers={"Origin": ORIGEM["suporte"]}))
        assert r.status_code == 405, (metodo, caminho, r.status_code)  # 405 nao esta na lista da secao 6, mas e o status correto


def test_rota_antiga_equipe_eu_nao_existe(app_equipe):
    r = visto(TestClient(app_equipe).get("/equipe/eu", headers={"Origin": ORIGEM["suporte"]}))
    assert r.status_code == 404  # DN-08: `GET /equipe/eu` saiu


# ----------------------------------------------------------------------------------------------------------------------
# Fronteiras: origem, cookie de outro sistema, cookie de outra area
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("origem", ["site", "estranha", "vazia"])
@pytest.mark.parametrize("metodo,caminho", [("POST", SESSAO), ("DELETE", SESSAO), ("POST", REAUTH), ("GET", EU)])
def test_origem_fora_das_areas_leva_403_origem_recusada(app_equipe, origem, metodo, caminho):
    cabecalho = {"site": {"Origin": S.site_url}, "estranha": {"Origin": "https://evil.test"}, "vazia": {}}[origem]
    r = visto(TestClient(app_equipe).request(metodo, caminho, headers=cabecalho, **({"json": {}} if metodo == "POST" else {})))
    assert r.status_code == 403 and codigo_de(r) == "origem_recusada", (r.status_code, r.text)


@pytest.mark.parametrize("area", ["suporte", "admin"])
@pytest.mark.parametrize("nome_do_cookie", ["cliente", "da_area"])
def test_cookie_de_sessao_da_api_do_cliente_leva_401_na_api_da_equipe(api, v1, area, nome_do_cookie):
    cliente, _store, banco_cliente = api
    entrar(cliente, banco_cliente)
    token = cliente.cookies.get(auth.COOKIE_SESSAO)
    assert token
    http, _eq = v1
    nome = auth.COOKIE_SESSAO if nome_do_cookie == "cliente" else COOKIE[area]
    for metodo, caminho in (("GET", EU), ("POST", REAUTH)):
        r = visto(http.request(metodo, caminho, headers={"Origin": ORIGEM[area], "Cookie": f"{nome}={token}"},
                               **({"json": {"senha": "x", "codigo": "123456"}} if metodo == "POST" else {})))
        assert r.status_code == 401 and codigo_de(r) == "sem_sessao_equipe", (metodo, nome, r.status_code)


@pytest.mark.parametrize("origem_area,papel", [("suporte", "admin"), ("suporte", "suporte"), ("admin", "admin")])
def test_cookie_de_uma_area_nao_vale_na_outra(v1, origem_area, papel):
    http, eq = v1
    outra = "admin" if origem_area == "suporte" else "suporte"
    _, token = cookie_de(login(http, eq, ID_DO_PAPEL[papel], origem_area))
    # 1) o cookie da area X (com o token) em pedido da Origin Y: o servidor so le o cookie da area Y, que nao existe
    r1 = visto(http.get(EU, headers={"Origin": ORIGEM[outra], "Cookie": f"{COOKIE[origem_area]}={token}"}))
    # 2) o token da area X posto no NOME do cookie da area Y, na Origin Y
    r2 = visto(http.get(EU, headers=com_cookie(outra, token)))
    assert (r1.status_code, r2.status_code) == (401, 401)
    assert codigo_de(r1) == codigo_de(r2) == "sem_sessao_equipe"
    assert visto(http.get(EU, headers=com_cookie(origem_area, token))).status_code == 200  # a sessao de origem segue valida
    assert n_sessoes(eq) == 1  # recusar nao derruba a sessao legitima


def test_admin_com_ip_fora_de_admin_ips_leva_403_ip_recusado_e_o_suporte_nao_e_afetado(v1, monkeypatch):
    http, eq = v1
    configurar(monkeypatch, admin_ips="203.0.113.0/24")
    r = visto(login(http, eq, "a1", "admin"))
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado" and "set-cookie" not in r.headers
    assert n_tentativas(eq) == 0 and n_sessoes(eq) == 0
    assert visto(login(http, eq, "a1", "suporte")).status_code == 200  # `ADMIN_IPS` so vale em `admin.`
    dentro = TestClient(http.app, client=("203.0.113.9", 5000))
    assert visto(login(dentro, eq, "a1", "admin")).status_code == 200


@pytest.mark.parametrize("papel", ["suporte", "financeiro"])
def test_papel_que_nao_e_admin_nao_entra_em_admin_403_papel_mesmo_com_senha_errada(v1, papel):
    http, eq = v1
    r = visto(login(http, eq, ID_DO_PAPEL[papel], "admin", senha="Senha-Errada-12345"))
    assert r.status_code == 403 and codigo_de(r) == "papel"  # conferido antes da senha: nao vira 401
    assert n_tentativas(eq) == 0


# ----------------------------------------------------------------------------------------------------------------------
# Corpo: 413, campos extras (422), 429
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("area", ["suporte", "admin"])
@pytest.mark.parametrize("caminho", [SESSAO, REAUTH])
def test_corpo_grande_leva_413_com_ou_sem_sessao(v1, area, caminho):
    http, eq = v1
    _, token = cookie_de(login(http, eq, "a1", area))
    grande = b'{"senha":"' + b"a" * (65 * 1024) + b'"}'
    for extra in ({"Origin": ORIGEM[area]}, com_cookie(area, token)):
        r = visto(http.post(caminho, content=grande, headers={**extra, "Content-Type": "application/json"}))
        assert r.status_code == 413 and codigo_de(r) == "pedido_grande"
    # no limite (64 KB) o corpo passa do middleware: o que sobra e o 422 do JSON, nunca 413
    exato = b'{"senha":"' + b"a" * (64 * 1024 - 30) + b'"}'
    assert visto(http.post(caminho, content=exato, headers={**com_cookie(area, token), "Content-Type": "application/json"})).status_code == 422


@pytest.mark.parametrize("area", ["suporte", "admin"])
def test_login_com_campo_extra_leva_422_e_nao_conta_tentativa(v1, area):
    http, eq = v1
    for extra in ({"papel": "admin"}, {"is_admin": True}, {"area": area}, {"equipe_id": "a1"}):
        r = visto(http.post(SESSAO, json={**corpo(eq, "a1"), **extra}, headers={"Origin": ORIGEM[area]}))
        assert r.status_code == 422 and codigo_de(r) == "entrada_invalida", (extra, r.text)
    assert n_tentativas(eq) == 0 and n_sessoes(eq) == 0


@pytest.mark.parametrize("celula", PERMITIDAS, ids=ids_celula)
def test_reautenticar_com_campo_extra_leva_422(v1, celula):
    papel, area = celula
    http, eq = v1
    _, token = cookie_de(login(http, eq, ID_DO_PAPEL[papel], area))
    liberar_passo(eq)
    c = {"senha": eq.senha, "codigo": eq.codigo(ID_DO_PAPEL[papel], time.time())}
    antes = n_tentativas(eq)
    for extra in ({"papel": "admin"}, {"recuperacao": "ABCDEFGHIJKLMNOP"}, {"reauth_ate": 9999999999}):
        r = visto(http.post(REAUTH, json={**c, **extra}, headers=com_cookie(area, token)))
        assert r.status_code == 422 and codigo_de(r) == "entrada_invalida", (extra, r.text)
    assert n_tentativas(eq) == antes
    assert visto(http.get(EU, headers=com_cookie(area, token))).json()["reauth_ate"] is None  # nada foi gravado


@pytest.mark.parametrize("area", ["suporte", "admin"])
def test_falhas_repetidas_levam_a_429_sem_tempo_no_login(v1, monkeypatch, area):
    http, eq = v1
    configurar(monkeypatch, equipe_limite_ip=2)
    assert [visto(login(http, eq, "a1", area, senha="Senha-Errada-12345")).status_code for _ in range(2)] == [401, 401]
    r = visto(login(http, eq, "a1", area, senha="Senha-Errada-12345"))
    assert r.status_code == 429 and codigo_de(r) == "muitas_tentativas"
    assert "retry-after" not in r.headers and not any(ch.isdigit() for ch in r.json()["detail"]["mensagem"])  # DN-09
    assert "set-cookie" not in r.headers
    # mesmo com tudo certo, o IP bloqueado nao entra
    assert visto(login(http, eq, "a1", area)).status_code == 429


def test_falhas_repetidas_na_reautenticacao_levam_a_429_sem_tempo(v1, monkeypatch):
    http, eq = v1
    configurar(monkeypatch, equipe_limite_ip=3, equipe_limite_conta=50)
    _, token = cookie_de(login(http, eq, "a1", "suporte"))  # conta como tentativa do IP
    estados = [visto(reauth(http, eq, "suporte", token, "a1", codigo="000000")).status_code for _ in range(4)]
    assert estados[0] == 401 and 429 in estados, estados
    r = visto(reauth(http, eq, "suporte", token, "a1", codigo="000000"))
    assert r.status_code == 429 and codigo_de(r) == "muitas_tentativas"
    assert "retry-after" not in r.headers and not any(ch.isdigit() for ch in r.json()["detail"]["mensagem"])
    assert visto(http.get(EU, headers=com_cookie("suporte", token))).status_code == 200  # a sessao em si segue valida


# ----------------------------------------------------------------------------------------------------------------------
# Cache-Control e formato de erro, rota por rota
# ----------------------------------------------------------------------------------------------------------------------

def test_toda_resposta_e_todo_erro_seguem_as_invariantes_em_uma_bateria_completa(v1, monkeypatch):
    http, eq = v1
    o = {"Origin": ORIGEM["suporte"]}
    _, tok = cookie_de(login(http, eq, "s1", "suporte"))
    respostas = [
        http.get("/saude"),
        http.get(EU, headers=com_cookie("suporte", tok)),
        http.get(EU, headers=o),  # 401
        http.get(EU, headers={"Origin": "https://evil.test"}),  # 403 origem
        http.post(SESSAO, json={}, headers=o),  # 422
        http.post(SESSAO, json=corpo(eq, "s1", senha="Senha-Errada-12345"), headers=o),  # 401
        http.post(SESSAO, json=corpo(eq, "s1"), headers={"Origin": ORIGEM["admin"]}),  # 403 papel
        http.post(REAUTH, json={}, headers=com_cookie("suporte", tok)),  # 422
        http.get("/nao-existe", headers=o),  # 404
        http.put(SESSAO, headers=o),  # 405
        http.post(SESSAO, content=b"x" * (70 * 1024), headers={**o, "Content-Type": "application/json"}),  # 413
        http.post(SESSAO, content=b"{nao e json", headers={**o, "Content-Type": "application/json"}),  # 422 json invalido
        http.delete(SESSAO, headers=com_cookie("suporte", tok)),  # 204
    ]
    for r in respostas:
        visto(r)
    assert [r.status_code for r in respostas] == [200, 200, 401, 403, 422, 401, 403, 422, 404, 405, 413, 422, 204]
    configurar(monkeypatch, equipe_limite_ip=1)
    liberar_passo(eq)
    http.post(SESSAO, json=corpo(eq, "s1", senha="Senha-Errada-12345"), headers=o)
    assert visto(http.post(SESSAO, json=corpo(eq, "s1"), headers=o)).status_code == 429


# ----------------------------------------------------------------------------------------------------------------------
# Contrato versionado (`contrato_equipe.json`)
# ----------------------------------------------------------------------------------------------------------------------

def _resolver(no, componentes):
    """Troca cada `$ref` pelo schema referenciado e tira `title` (texto gerado, nao e contrato)."""
    if isinstance(no, dict):
        if "$ref" in no:
            return _resolver(componentes[no["$ref"].rsplit("/", 1)[-1]], componentes)
        return {k: _resolver(v, componentes) for k, v in no.items() if k != "title"}
    if isinstance(no, list):
        return [_resolver(v, componentes) for v in no]
    return no


def snapshot(app) -> dict:
    """Forma normalizada do contrato: por caminho e metodo, o schema do corpo do pedido e os codigos de resposta; mais as rotas
    publicas. Gerado em memoria por `app.openapi()` (nao ha `/openapi.json` na API da equipe)."""
    esquema = app.openapi()
    comps = esquema.get("components", {}).get("schemas", {})
    paths: dict = {}
    for caminho, ops in sorted(esquema["paths"].items()):
        for metodo, op in sorted(ops.items()):
            corpo_ = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            paths.setdefault(caminho, {})[metodo.upper()] = {
                "corpo": _resolver(corpo_, comps) if corpo_ else None,
                "respostas": sorted(op["responses"]),
            }
    return json.loads(json.dumps({"versao": 1, "rotas_publicas": sorted(ROTAS_PUBLICAS), "paths": paths}, sort_keys=True))


def escrever_snapshot(destino: str) -> None:
    """Ajudante manual (nao e teste): grava o snapshot atual em `destino`. Ver o texto no topo do modulo."""
    import tempfile

    from app.db import Banco

    app = create_equipe_app(Banco(str(Path(tempfile.mkdtemp()) / "contrato.db")))
    Path(destino).write_text(json.dumps(snapshot(app), indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def test_contrato_da_equipe_confere_com_o_snapshot_versionado(app_equipe):
    esperado = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    atual = snapshot(app_equipe)
    assert atual == esperado, (
        "O contrato da API da equipe mudou em relacao a tests/contrato_equipe.json. Se a mudanca e intencional (plano aprovado), "
        "atualize o snapshot DE PROPOSITO: rode `escrever_snapshot` (ver o topo de tests/test_equipe_matriz.py), revise o diff "
        "e commite junto com a mudanca. Se nao e intencional, corrija o codigo."
    )


def test_snapshot_cobre_as_rotas_do_plano_e_so_elas(app_equipe):
    atual = snapshot(app_equipe)
    assert sorted(atual["paths"]) == [
        "/equipe/v1/auditoria", "/equipe/v1/auditoria/cadeia", "/equipe/v1/auditoria/opcoes", "/equipe/v1/clientes/busca", "/equipe/v1/clientes/{cliente_id}", "/equipe/v1/clientes/{cliente_id}/documento",
        "/equipe/v1/clientes/{cliente_id}/sessoes/encerrar", "/equipe/v1/eu", "/equipe/v1/reembolsos", "/equipe/v1/reembolsos/{pedido_id}",
        "/equipe/v1/reembolsos/{pedido_id}/decisao", "/equipe/v1/sessao", "/equipe/v1/sessao/area", "/equipe/v1/sessao/area/resgate", "/equipe/v1/sessao/reautenticar", "/saude"]
    assert set(atual["paths"][SESSAO]) == {"POST", "DELETE"} and set(atual["paths"][EU]) == {"GET"}
    assert atual["paths"][SESSAO]["POST"]["corpo"]["additionalProperties"] is False  # extra="forbid" aparece no contrato
    assert atual["paths"][REAUTH]["POST"]["corpo"]["additionalProperties"] is False
    assert atual["rotas_publicas"] == ["DELETE /equipe/v1/sessao", "GET /saude", "POST /equipe/v1/sessao", "POST /equipe/v1/sessao/area/resgate"]  # PLAN-014 C8


def test_comparacao_de_contrato_acusa_mudanca_verificacao_negativa(app_equipe):
    """Controle: uma rota nova e um campo do corpo tem que quebrar a comparacao, senao o snapshot nao protege nada."""
    esperado = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    @app_equipe.get("/equipe/v1/nova")
    def nova():
        return {}

    assert snapshot(app_equipe) != esperado
    outro = json.loads(json.dumps(esperado))
    outro["paths"][SESSAO]["POST"]["corpo"]["properties"]["email"]["maxLength"] = 255
    assert outro != esperado  # comparado campo a campo, ate um limite de tamanho muda o resultado


@pytest.mark.parametrize("caminho", ["/docs", "/redoc", "/openapi.json", "/equipe/v1/openapi.json", "/equipe/openapi.json"])
@pytest.mark.parametrize("area", ["suporte", "admin"])
def test_docs_e_openapi_nao_existem_na_api_da_equipe(app_equipe, caminho, area):
    r = visto(TestClient(app_equipe).get(caminho, headers={"Origin": ORIGEM[area]}))
    assert r.status_code == 404
    r2 = visto(TestClient(app_equipe).get(caminho))  # sem Origin (GET e leitura): tambem 404, nunca o mapa das rotas
    assert r2.status_code == 404


def test_app_da_equipe_nao_publica_o_openapi(app_equipe):
    assert app_equipe.openapi_url is None and app_equipe.docs_url is None and app_equipe.redoc_url is None


@pytest.mark.xfail(strict=True, reason="O OpenAPI da equipe declara so 200/204/422: 401/403/413/429 do contrato (secao 6) nao aparecem "
                                       "(`responses=` ausente nas rotas); gap de documentacao, nao de comportamento")
def test_openapi_documenta_os_erros_do_contrato(app_equipe):
    atual = snapshot(app_equipe)
    assert {"401", "403"} <= set(atual["paths"][EU]["GET"]["respostas"])
    assert {"401", "403", "413", "429"} <= set(atual["paths"][SESSAO]["POST"]["respostas"])


# ----------------------------------------------------------------------------------------------------------------------
# A varredura de `test_equipe_rotas` enxerga rotas de `include_router`?
# ----------------------------------------------------------------------------------------------------------------------

def test_varredura_por_app_routes_nao_ve_rota_de_include_router_mas_a_por_openapi_ve(app_equipe):
    """Experimento em memoria (sem editar `test_equipe_rotas.py`): no FastAPI atual `include_router` aninha as rotas, e a
    varredura `isinstance(rota, APIRoute)` de `test_equipe_rotas` nao as acha; `app.openapi()` (usada aqui) acha."""
    from fastapi import APIRouter

    roteador = APIRouter(prefix="/equipe/v1")

    @roteador.get("/escondida/{x}")
    def escondida(x: str):
        return {"ok": True}

    app_equipe.include_router(roteador)
    por_app_routes = {f"{m} {r.path}" for r in app_equipe.routes if isinstance(r, APIRoute) for m in r.methods}
    por_openapi = {f"{m} {c}" for m, c in rotas_do_app(app_equipe)}
    assert "GET /equipe/v1/escondida/{x}" not in por_app_routes  # a lacuna da varredura antiga
    assert "GET /equipe/v1/escondida/{x}" in por_openapi
    r = visto(TestClient(app_equipe).get("/equipe/v1/escondida/1", headers={"Origin": ORIGEM["suporte"]}))
    assert r.status_code == 200  # e a rota esta ABERTA (sem sessao): a varredura antiga a deixaria passar
