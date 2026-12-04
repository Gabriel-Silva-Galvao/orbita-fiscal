"""PLAN-010-REMEDIATION, ciclo 1, R5 e R6.

- R5 / ARES-QA-077: corpo acima de 64 KB SEM `Content-Length` (Transfer-Encoding: chunked) deve dar 413 `pedido_grande`,
  nas duas APIs (o `LimiteDeCorpo` é compartilhado). Antes dava 400 `requisicao_invalida`, porque o FastAPI transformava a
  exceção levantada dentro do `receive` em 400. O caminho COM `Content-Length` não muda (guarda).
- R6 / ARES-QA-076: respostas de preflight CORS da API da equipe (200 e 400 "Disallowed CORS origin") levam os cabeçalhos de
  segurança; as decisões de CORS ficam como estavam (guardas).
Pessoas e e-mails fictícios (`@orbita.test`)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import Banco
from app.equipe.main import create_equipe_app

S = get_settings()
SESSAO = "/equipe/v1/sessao"
CODIGO = "/auth/codigo"
JSON_CT = "application/json"
MENSAGEM_413 = "O pedido passou do tamanho permitido."


@pytest.fixture
def equipe(tmp_path):
    return TestClient(create_equipe_app(Banco(str(tmp_path / "equipe.db"))))


def pedacos(total: int, tamanho: int = 8 * 1024):
    """Corpo enviado aos pedaços: o cliente HTTP usa Transfer-Encoding: chunked e NÃO manda Content-Length."""
    inicio = b'{"email":"'
    yield inicio
    falta = total - len(inicio)
    while falta > 0:
        n = min(tamanho, falta)
        yield b"a" * n
        falta -= n


def sem_content_length(r) -> bool:
    return "content-length" not in {k.lower() for k in r.request.headers}


# --------------------------------------------------------------------------- R5 / ARES-QA-077

def test_ares_qa_077_equipe_corpo_grande_sem_content_length_da_413(equipe):
    r = equipe.post(SESSAO, content=pedacos(70 * 1024), headers={"Origin": S.suporte_url, "Content-Type": JSON_CT})
    assert sem_content_length(r), "o teste precisa mandar o corpo aos pedaços"
    assert r.status_code == 413, (r.status_code, r.text)
    assert r.json()["detail"]["codigo"] == "pedido_grande"
    assert r.json()["detail"]["mensagem"] == MENSAGEM_413


def test_ares_qa_077_cliente_corpo_grande_sem_content_length_da_413(api):
    http, _, _ = api
    r = http.post(CODIGO, content=pedacos(70 * 1024), headers={"Origin": S.site_url, "Content-Type": JSON_CT})
    assert sem_content_length(r), "o teste precisa mandar o corpo aos pedaços"
    assert r.status_code == 413, (r.status_code, r.text)
    assert r.json()["detail"]["codigo"] == "pedido_grande"
    assert r.json()["detail"]["mensagem"] == MENSAGEM_413


def test_ares_qa_077_413_sem_content_length_tem_cabecalhos_de_seguranca(equipe):
    r = equipe.post(SESSAO, content=pedacos(70 * 1024), headers={"Origin": S.suporte_url, "Content-Type": JSON_CT})
    assert r.status_code == 413, (r.status_code, r.text)
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-type"].startswith(JSON_CT)


def test_corpo_pequeno_aos_pedacos_segue_para_a_rota_nas_duas_apis(equipe, api):
    r = equipe.post(SESSAO, content=pedacos(200), headers={"Origin": S.suporte_url, "Content-Type": JSON_CT})
    assert sem_content_length(r)
    assert r.status_code == 422, (r.status_code, r.text)  # corpo é JSON inválido: a rota (e não o limite) responde
    http, _, _ = api
    r = http.post(CODIGO, content=pedacos(200), headers={"Origin": S.site_url, "Content-Type": JSON_CT})
    assert sem_content_length(r)
    assert r.status_code != 413, (r.status_code, r.text)


def test_corpo_no_limite_exato_aos_pedacos_nao_da_413(equipe):
    r = equipe.post(SESSAO, content=pedacos(64 * 1024), headers={"Origin": S.suporte_url, "Content-Type": JSON_CT})
    assert r.status_code != 413, (r.status_code, r.text)


def test_com_content_length_o_413_continua_igual_nas_duas_apis(equipe, api):
    grande = b"x" * (70 * 1024)
    r = equipe.post(SESSAO, content=grande, headers={"Origin": S.suporte_url, "Content-Type": JSON_CT})
    assert r.status_code == 413
    assert r.json() == {
        "codigo": "pedido_grande", "descricao": MENSAGEM_413,
        "detail": {"codigo": "pedido_grande", "mensagem": MENSAGEM_413},
    }
    http, _, _ = api
    r = http.post(CODIGO, content=grande, headers={"Origin": S.site_url, "Content-Type": JSON_CT})
    assert r.status_code == 413
    assert r.json() == {
        "codigo": "pedido_grande", "descricao": MENSAGEM_413,
        "detail": {"codigo": "pedido_grande", "mensagem": MENSAGEM_413},
    }
    assert r.headers["content-type"] == JSON_CT


# --------------------------------------------------------------------------- R6 / ARES-QA-076

def preflight(http, origem: str, caminho: str = SESSAO, metodo: str = "POST"):
    return http.options(caminho, headers={
        "Origin": origem, "Access-Control-Request-Method": metodo, "Access-Control-Request-Headers": "content-type",
    })


def confere_seguranca(r) -> None:
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert r.headers.get("content-security-policy", "").startswith("default-src 'none'")


@pytest.mark.parametrize("origem", [S.suporte_url, S.admin_url])
def test_ares_qa_076_preflight_permitido_tem_cabecalhos_de_seguranca(equipe, origem):
    r = preflight(equipe, origem)
    assert r.status_code == 200, (r.status_code, r.text)
    confere_seguranca(r)


@pytest.mark.parametrize("origem", [S.site_url, "https://atacante.example"])
def test_ares_qa_076_preflight_recusado_tem_cabecalhos_de_seguranca(equipe, origem):
    r = preflight(equipe, origem)
    assert r.status_code == 400, (r.status_code, r.text)
    confere_seguranca(r)


@pytest.mark.parametrize("origem", [S.suporte_url, S.admin_url])
def test_cors_origem_permitida_segue_igual(equipe, origem):
    r = preflight(equipe, origem)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == origem
    assert r.headers["access-control-allow-credentials"] == "true"
    metodos = {m.strip() for m in r.headers["access-control-allow-methods"].split(",")}
    assert metodos == {"GET", "POST", "PUT", "DELETE"}
    assert "x-motivo" not in r.headers["access-control-allow-headers"].lower()
    assert r.text == "OK"


@pytest.mark.parametrize("origem", [S.site_url, "https://atacante.example"])
def test_cors_origem_recusada_segue_igual(equipe, origem):
    r = preflight(equipe, origem)
    assert r.status_code == 400
    assert r.text == "Disallowed CORS origin"
    assert "access-control-allow-origin" not in r.headers  # sem isso o navegador não libera a leitura da resposta


def test_cors_metodo_e_cabecalho_fora_da_lista_seguem_recusados(equipe):
    r = preflight(equipe, S.suporte_url, metodo="PATCH")
    assert r.status_code == 400 and "access-control-allow-origin" in r.headers  # origem vale, método não (como antes)
    r = equipe.options(SESSAO, headers={
        "Origin": S.suporte_url, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-motivo",
    })
    assert r.status_code == 400


def test_cors_pedido_comum_continua_com_cabecalhos_de_cors_e_de_seguranca(equipe):
    r = equipe.get("/saude", headers={"Origin": S.suporte_url})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == S.suporte_url
    assert r.headers["access-control-allow-credentials"] == "true"
    assert r.headers["x-robots-tag"] == "noindex, nofollow"
    confere_seguranca(r)


# --------------------------------------------------------------------------- R3 (ciclo 2) / ARES-QA-082
# Mesma falha da QA-076, agora na API do CLIENTE (`app/main.py`): o `CORSMiddleware` ficava por fora do
# `CabecalhosDeSeguranca` e respondia o preflight (200 e 400) sozinho, sem nosniff, CSP, Referrer-Policy e X-Frame-Options.

CABECALHOS_DE_SEGURANCA = ("x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy")


def confere_seguranca_uma_vez(r) -> None:
    confere_seguranca(r)
    for nome in CABECALHOS_DE_SEGURANCA:
        assert len(r.headers.get_list(nome)) == 1, (nome, r.headers.get_list(nome))


def test_ares_qa_082_preflight_permitido_do_cliente_tem_cabecalhos_de_seguranca(api):
    http, _, _ = api
    r = preflight(http, S.site_url, CODIGO)
    assert r.status_code == 200, (r.status_code, r.text)
    confere_seguranca(r)


@pytest.mark.parametrize("origem", [S.suporte_url, "https://atacante.example"])
def test_ares_qa_082_preflight_recusado_do_cliente_tem_cabecalhos_de_seguranca(api, origem):
    http, _, _ = api
    r = preflight(http, origem, CODIGO)
    assert r.status_code == 400, (r.status_code, r.text)
    confere_seguranca(r)


def test_cors_do_cliente_origem_permitida_segue_igual(api):
    http, _, _ = api
    r = preflight(http, S.site_url, CODIGO)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == S.site_url
    assert r.headers["access-control-allow-credentials"] == "true"
    metodos = {m.strip() for m in r.headers["access-control-allow-methods"].split(",")}
    assert metodos == {"GET", "POST", "PUT", "DELETE"}
    assert r.text == "OK"


@pytest.mark.parametrize("origem", [S.suporte_url, "https://atacante.example"])
def test_cors_do_cliente_origem_recusada_segue_igual(api, origem):
    http, _, _ = api
    r = preflight(http, origem, CODIGO)
    assert r.status_code == 400
    assert r.text == "Disallowed CORS origin"
    assert "access-control-allow-origin" not in r.headers


def test_cors_do_cliente_metodo_e_cabecalho_fora_da_lista_seguem_recusados(api):
    http, _, _ = api
    r = preflight(http, S.site_url, CODIGO, metodo="PATCH")
    assert r.status_code == 400 and "access-control-allow-origin" in r.headers  # origem vale, método não
    r = http.options(CODIGO, headers={
        "Origin": S.site_url, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-motivo",
    })
    assert r.status_code == 400


def test_cors_do_cliente_pedido_comum_tem_cors_e_seguranca_uma_vez_cada(api):
    http, _, _ = api
    r = http.get("/saude", headers={"Origin": S.site_url})
    assert r.status_code == 200
    assert r.headers.get_list("access-control-allow-origin") == [S.site_url]
    assert r.headers.get_list("access-control-allow-credentials") == ["true"]
    confere_seguranca_uma_vez(r)


def test_cliente_403_da_origem_e_413_do_corpo_seguem_iguais_com_seguranca_uma_vez(api):
    http, _, _ = api
    r = http.post(CODIGO, json={"email": "a@orbita.test"}, headers={"Origin": "https://atacante.example"})
    assert r.status_code == 403
    assert r.json()["detail"]["codigo"] == "origem_recusada"
    assert "access-control-allow-origin" not in r.headers
    confere_seguranca_uma_vez(r)
    r = http.post(CODIGO, content=b"x" * (70 * 1024), headers={"Origin": S.site_url, "Content-Type": JSON_CT})
    assert r.status_code == 413
    assert r.json()["detail"]["codigo"] == "pedido_grande"
    assert r.json()["detail"]["mensagem"] == MENSAGEM_413
    confere_seguranca_uma_vez(r)
