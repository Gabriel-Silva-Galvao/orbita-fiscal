"""PLAN-010 / F0-T3 (RF-03, DN-01 aditivo): todo erro das duas APIs traz `detail: {codigo, mensagem}`.

- 422 sem ecoar o valor (nem `input`, nem `ctx`); 500 genérico (sem texto da exceção); status atuais intactos.
- API do cliente: `auth._erro` e os corpos de `http_seguranca.py` ganham `detail` e mantêm as chaves planas.
- O `asaas_sim` mantém o formato do Asaas (fora do escopo)."""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app import auth
from app.config import get_settings
from app.db import Banco
from app.equipe.main import create_equipe_app
from app.equipe.sessao import COOKIE, criar_sessao

S = get_settings()
SENHA_LONGA = "Zq9" * 66 + "ab"  # 200 caracteres, reconhecível
assert len(SENHA_LONGA) == 200
SEGREDO_NO_ERRO = "segredo-do-banco-abc123"


@pytest.fixture
def caixa(monkeypatch):
    recebidos: dict[str, str] = {}
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: recebidos.__setitem__(email, codigo))
    return recebidos


@pytest.fixture
def equipe(tmp_path):
    banco = Banco(str(tmp_path / "equipe.db"))
    app = create_equipe_app(banco)
    banco.executar("INSERT INTO equipe (id, nome, email, papel) VALUES ('a1', 'Ana Admin', 'ana@orbita.test', 'admin')")
    return app, banco


def _formato(r, status: int, codigo: str | None = None) -> dict:
    assert r.status_code == status, (r.status_code, r.text)
    d = r.json()["detail"]
    assert isinstance(d["codigo"], str) and d["codigo"]
    assert isinstance(d["mensagem"], str) and d["mensagem"]
    if codigo:
        assert d["codigo"] == codigo
    return d


class Corpo(BaseModel):
    senha: str = Field(max_length=128)
    n: int = 0


def _rotas_de_teste(app):
    @app.post("/_teste/validar")
    def validar(c: Corpo):
        return {"ok": True}

    @app.get("/_teste/explode/{x}")
    def explode(x: str):
        raise RuntimeError(f"falha interna {SEGREDO_NO_ERRO} postgres://u:p@h/db")


# ---------------------------------------------------------------- API do cliente

def test_422_do_cliente_nao_ecoa_o_valor(api):
    http, _, _ = api
    r = http.post("/auth/cadastro", json={"nome": "Ana", "email": "ana@exemplo.test", "senha": SENHA_LONGA})
    d = _formato(r, 422, "entrada_invalida")
    assert d["campos"] == ["body.senha"]
    assert SENHA_LONGA not in r.text and "Zq9Zq9" not in r.text
    assert '"input"' not in r.text and '"ctx"' not in r.text


def test_422_lista_so_os_caminhos_dos_campos(api):
    http, _, _ = api
    r = http.post("/auth/cadastro", json={"nome": "Ana", "email": "ana@exemplo.test"})
    d = _formato(r, 422, "entrada_invalida")
    assert set(d) == {"codigo", "mensagem", "campos"}
    assert any("senha" in c for c in d["campos"])


def test_500_do_cliente_e_generico(api, caplog):
    http, _, _ = api
    _rotas_de_teste(http.app)
    seguro = TestClient(http.app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR):
        r = seguro.get("/_teste/explode/token-na-url?chave=" + SEGREDO_NO_ERRO)
    d = _formato(r, 500, "erro_interno")
    assert set(d) == {"codigo", "mensagem"}
    assert SEGREDO_NO_ERRO not in r.text and "RuntimeError" not in r.text and "Traceback" not in r.text
    log = caplog.text
    assert "RuntimeError" in log and "GET" in log and "/_teste/explode/{x}" in log
    assert SEGREDO_NO_ERRO not in log and "token-na-url" not in log and "postgres://" not in log


def test_401_404_405_do_cliente(api):
    http, _, _ = api
    _formato(http.get("/auth/sessao"), 401)
    _formato(http.get("/nao-existe"), 404, "nao_encontrado")
    r = http.get("/auth/cadastro")
    _formato(r, 405, "metodo_nao_permitido")
    assert "POST" in r.headers.get("allow", "")  # cabeçalhos da HTTPException preservados


def test_409_do_cliente(api, caixa):
    http, _, _ = api
    corpo = {"nome": "Ana", "email": "ana@exemplo.test", "senha": "senha-forte-1"}
    assert http.post("/auth/cadastro", json=corpo).status_code == 202
    http.post("/auth/codigo", json={"codigo": caixa["ana@exemplo.test"]})
    r = http.post("/auth/cadastro", json=corpo)
    _formato(r, 409)
    assert r.json()["codigo"]  # chave plana mantida


def test_413_e_403_do_cliente_mantem_chaves_planas_e_ganham_detail(api):
    http, _, _ = api
    r = http.post("/auth/login", content=b"x" * (70 * 1024), headers={"Content-Type": "application/json"})
    corpo = r.json()
    assert r.status_code == 413
    assert corpo["codigo"] == "pedido_grande" and corpo["descricao"] == "O pedido passou do tamanho permitido."
    assert corpo["detail"] == {"codigo": "pedido_grande", "mensagem": "O pedido passou do tamanho permitido."}
    r = http.post("/auth/login", json={"email": "a@b.co", "senha": "x"}, headers={"Origin": "https://outro-site.example"})
    corpo = r.json()
    assert r.status_code == 403
    assert corpo["codigo"] == "origem_recusada" and corpo["descricao"] == "Pedido de outro site recusado."
    assert corpo["detail"] == {"codigo": "origem_recusada", "mensagem": "Pedido de outro site recusado."}


def test_dn01_auth_erro_codigo_errado_mantem_chaves_e_ganha_detail(api, caixa):
    http, _, _ = api
    r = http.post("/auth/cadastro", json={"nome": "Ana", "email": "ana@exemplo.test", "senha": "senha-forte-1"})
    assert r.status_code == 202
    errado = "000000" if caixa["ana@exemplo.test"] != "000000" else "111111"
    r = http.post("/auth/codigo", json={"codigo": errado})
    assert r.status_code == 400
    corpo = r.json()
    assert corpo["codigo"] == "codigo_errado" and corpo["descricao"] == "Código incorreto."
    assert corpo["tentativas_restantes"] == 4
    assert corpo["detail"] == {"codigo": "codigo_errado", "mensagem": "Código incorreto."}
    assert set(corpo) == {"codigo", "descricao", "tentativas_restantes", "detail"}


def test_dn01_erro_auth_sem_extra(api):
    http, _, _ = api
    r = http.post("/auth/login", json={"email": "ninguem@exemplo.test", "senha": "x"})
    corpo = r.json()
    assert r.status_code == 401
    assert set(corpo) == {"codigo", "descricao", "detail"}
    assert corpo["detail"] == {"codigo": corpo["codigo"], "mensagem": corpo["descricao"]}


def test_dn01_plugin_mantem_chaves_planas_e_ganha_detail(api, monkeypatch):
    http, _, _ = api
    # servidor MCP desligado (sem segredo): 503 {codigo, descricao}
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", "", raising=False)
    r = http.post("/plugin/acesso", json={"token": "x", "ia": "claude"})
    corpo = r.json()
    assert r.status_code == 503
    assert corpo["codigo"] == "desligada" and corpo["descricao"] == "Rota do servidor MCP desligada."
    assert corpo["detail"] == {"codigo": "desligada", "mensagem": "Rota do servidor MCP desligada."}
    r = http.get("/plugin/baixar/token-que-nao-existe")
    corpo = r.json()
    assert r.status_code == 404 and corpo["codigo"] == "link_invalido"
    assert corpo["detail"] == {"codigo": "link_invalido", "mensagem": corpo["descricao"]}


def test_asaas_sim_mantem_o_formato_do_asaas(api):
    http, _, _ = api
    r = http.get("/asaas-sim/_eventos")  # sem access_token
    assert r.status_code == 401
    assert "errors" in r.json() and "detail" not in r.json()


# ---------------------------------------------------------------- API da equipe

def test_422_da_equipe_nao_ecoa_o_valor(equipe):
    app, _ = equipe
    _rotas_de_teste(app)
    http = TestClient(app)
    r = http.post("/_teste/validar", json={"senha": SENHA_LONGA}, headers={"Origin": S.suporte_url})
    d = _formato(r, 422, "entrada_invalida")
    assert d["campos"]
    assert SENHA_LONGA not in r.text and '"input"' not in r.text and '"ctx"' not in r.text


def test_500_da_equipe_e_generico(equipe, caplog):
    app, _ = equipe
    _rotas_de_teste(app)
    seguro = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR):
        r = seguro.get("/_teste/explode/abc?s=" + SEGREDO_NO_ERRO)
    d = _formato(r, 500, "erro_interno")
    assert set(d) == {"codigo", "mensagem"}
    assert SEGREDO_NO_ERRO not in r.text and "RuntimeError" not in r.text
    assert "RuntimeError" in caplog.text and "/_teste/explode/{x}" in caplog.text
    assert SEGREDO_NO_ERRO not in caplog.text and "abc" not in caplog.text.replace("abcdef", "")


def test_401_403_404_405_413_da_equipe(equipe):
    app, banco = equipe
    http = TestClient(app)
    sup = {"Origin": S.suporte_url}
    _formato(http.get("/equipe/v1/eu", headers=sup), 401, "sem_sessao_equipe")
    _formato(http.get("/equipe/v1/eu", headers={"Origin": S.site_url}), 403)
    criar_sessao(banco, "a1", "suporte", "tok")
    _formato(http.get("/nao-existe", headers=sup), 404, "nao_encontrado")
    r = http.post("/saude", headers=sup)
    _formato(r, 405, "metodo_nao_permitido")
    assert "GET" in r.headers.get("allow", "")
    r = http.post("/saude", content=b"x" * (70 * 1024), headers={**sup, "Content-Type": "application/json"})
    assert r.status_code == 413
    corpo = r.json()
    assert corpo["codigo"] == "pedido_grande"
    assert corpo["detail"]["codigo"] == "pedido_grande" and corpo["detail"]["mensagem"]
    assert COOKIE  # fixture de cookies existe


def test_erro_de_negocio_continua_com_detail(api):
    from app.servicos.base import ErroDeNegocio

    http, _, _ = api

    @http.app.get("/_teste/negocio")
    def negocio():
        raise ErroDeNegocio(409, "conflito_teste", "Mensagem de teste.")

    r = http.get("/_teste/negocio")
    assert r.status_code == 409 and r.json() == {"detail": {"codigo": "conflito_teste", "mensagem": "Mensagem de teste."}}
