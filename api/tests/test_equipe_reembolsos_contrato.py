"""PLAN-012 C5, contrato HTTP das 2 rotas de leitura de Reembolsos da equipe (`GET /equipe/v1/reembolsos` e `/reembolsos/{id}`): o que
`test_equipe_reembolsos.py` não prende. Matriz rota × papel × área com status exato, 401 antes de qualquer validação, envelope de erro,
`Cache-Control: no-store` e `X-Robots-Tag`, métodos, origem e CORS, formatos das chaves (camelCase, ISO 8601 UTC, centavos inteiros).
Tudo em processo (TestClient), banco temporário, Asaas falso, dados fictícios, nenhuma rede."""
from __future__ import annotations

import re
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.equipe.sessao import COOKIE
from app.servicos import reembolsos_equipe

from .helpers_plan012 import CELULAS, ORIGEM, P, chaves_do_json, novo_mundo, semear_cliente, semear_pedido, semear_varios

ENVELOPE = {"codigo", "mensagem"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CAMEL = re.compile(r"^[a-z][a-zA-Z0-9]*$")
ROTAS = ["fila", "detalhe"]
ESPERADO = {("suporte", "suporte"): (403, "papel"), ("financeiro", "suporte"): (200, None), ("admin", "suporte"): (200, None),
            ("admin", "admin"): (403, "area_recusada"), ("suporte", "admin"): (403, "area_recusada"), ("financeiro", "admin"): (403, "area_recusada")}


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: date(2026, 12, 7))


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def pedido(m):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    return {"cliente": c, "id": semear_pedido(m, c)}


def chama(http, rota, pid, **kw):
    return http.get(f"{P}/reembolsos" if rota == "fila" else f"{P}/reembolsos/{pid}", **kw)


def anonimo(m, origem: str | None = "suporte", **headers) -> TestClient:
    h = {"Origin": ORIGEM[origem]} if origem else {}
    return TestClient(m.app, headers={**h, **headers})


def envelope_ok(r, status: int, codigo: str | None = None):
    assert r.status_code == status, r.text
    assert r.headers["content-type"].split(";")[0] == "application/json"
    d = r.json()
    assert set(d) == {"detail"} and ENVELOPE <= set(d["detail"]) <= ENVELOPE | {"campos"}
    assert isinstance(d["detail"]["codigo"], str) and isinstance(d["detail"]["mensagem"], str)
    if codigo:
        assert d["detail"]["codigo"] == codigo
    return d["detail"]


# ------------------------------------------------------------------------------------------------ matriz rota x papel x área

@pytest.mark.parametrize("rota", ROTAS)
@pytest.mark.parametrize("celula", CELULAS, ids=lambda c: f"{c[0]}-em-{c[1]}")
def test_matriz_status_exato_por_rota_papel_e_area(m, pedido, rota, celula):
    papel, area = celula
    r = chama(m.http(papel, area), rota, pedido["id"])
    status, codigo = ESPERADO[celula]
    assert r.status_code == status, (celula, r.text)
    assert r.headers["cache-control"] == "no-store" and r.headers["x-robots-tag"] == "noindex, nofollow"
    if status == 403:
        envelope_ok(r, 403, codigo)
        assert "Ana" not in r.text and "itens" not in r.text and "questionario" not in r.text
    else:
        assert set(r.json()) == ({"itens", "contagens", "proximoCursor"} if rota == "fila" else set(r.json()))


@pytest.mark.parametrize("rota", ROTAS)
def test_403_nao_le_nem_audita_leitura_e_grava_so_acesso_negado(m, pedido, rota):
    for celula in ("suporte", "suporte"), ("financeiro", "admin"):
        chama(m.http(*celula), rota, pedido["id"])
    assert m.auditoria("ver_fila_reembolsos") == [] and m.auditoria("ver_reembolso") == []
    assert {l["motivo"] for l in m.auditoria("acesso_negado")} <= {"ver_reembolsos:papel", "ver_reembolsos:area_recusada"}
    assert all(l["alvo_id"] is None for l in m.auditoria("acesso_negado"))
    assert m.asaas.chamadas == 0


@pytest.mark.parametrize("rota", ROTAS)
def test_403_vem_antes_da_validacao_e_do_404(m, rota):
    h = m.http("suporte", "suporte")
    if rota == "fila":
        envelope_ok(h.get(f"{P}/reembolsos", params={"limite": 0, "cursor": "lixo", "aba": "x"}), 403, "papel")
    else:
        envelope_ok(h.get(f"{P}/reembolsos/nao-e-numero"), 403, "papel")
        a, b = h.get(f"{P}/reembolsos/999999"), h.get(f"{P}/reembolsos/1")
        assert a.status_code == b.status_code == 403 and a.json() == b.json()  # não confirma se o pedido existe


# ------------------------------------------------------------------------------------------------ 401

@pytest.mark.parametrize("rota", ROTAS)
def test_401_sem_cookie_tem_envelope_e_nao_diz_se_o_pedido_existe(m, pedido, rota):
    a = envelope_ok(chama(anonimo(m), rota, pedido["id"]), 401, "sem_sessao_equipe")
    b = envelope_ok(chama(anonimo(m), rota, 999999), 401, "sem_sessao_equipe")
    assert a == b and m.auditoria() == []


def test_401_vem_antes_da_validacao_dos_parametros_e_do_id(m):
    envelope_ok(anonimo(m).get(f"{P}/reembolsos", params={"limite": 0, "aba": "x", "cursor": "lixo", "extra": 1}), 401, "sem_sessao_equipe")
    envelope_ok(anonimo(m).get(f"{P}/reembolsos/nao-e-numero"), 401, "sem_sessao_equipe")


@pytest.mark.parametrize("rota", ROTAS)
def test_401_cookie_lixo_sessao_ociosa_removida_e_de_outra_area(m, pedido, rota):
    for valor in ("lixo", "", "A" * 5000):
        envelope_ok(chama(anonimo(m, Cookie=f"{COOKIE['suporte']}={valor}"), rota, pedido["id"]), 401, "sem_sessao_equipe")
    h = m.http("financeiro", "suporte", novo=True)
    assert chama(h, rota, pedido["id"]).status_code == 200
    # mesmo token com origem e cookie de outra área
    envelope_ok(chama(anonimo(m, "admin", Cookie=f"{COOKIE['admin']}={h.token}"), rota, pedido["id"]), 401, "sem_sessao_equipe")
    envelope_ok(chama(anonimo(m, "admin", Cookie=f"{COOKIE['suporte']}={h.token}"), rota, pedido["id"]), 401, "sem_sessao_equipe")
    m.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = ?", h.membro_id)
    envelope_ok(chama(h, rota, pedido["id"]), 401, "sem_sessao_equipe")


@pytest.mark.parametrize("rota", ROTAS)
def test_401_depois_do_logout_o_mesmo_cookie_nao_vale(m, pedido, rota):
    h = m.http("financeiro", "suporte", novo=True)
    assert chama(h, rota, pedido["id"]).status_code == 200
    token = h.token
    assert h.delete(f"{P}/sessao").status_code in (200, 204)
    h.cookies.clear()
    envelope_ok(chama(anonimo(m, Cookie=f"{COOKIE['suporte']}={token}"), rota, pedido["id"]), 401, "sem_sessao_equipe")


# ------------------------------------------------------------------------------------------------ cabeçalhos, métodos, origem

@pytest.mark.parametrize("rota", ROTAS)
def test_no_store_e_x_robots_tag_em_todas_as_respostas_das_rotas(m, pedido, rota):
    fin = m.http("financeiro", "suporte")
    respostas = [chama(fin, rota, pedido["id"]), chama(m.http("suporte", "suporte"), rota, pedido["id"]), chama(anonimo(m), rota, pedido["id"]),
                 chama(fin, rota, 999999), fin.get(f"{P}/reembolsos", params={"limite": 0}), fin.get(f"{P}/reembolsos/abc")]
    for r in respostas:
        assert r.headers["cache-control"] == "no-store", (r.request.url, r.status_code)
        assert r.headers["x-robots-tag"] == "noindex, nofollow"
        assert r.headers["content-type"].split(";")[0] == "application/json"
        assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
def test_405_nas_duas_rotas_e_nada_e_lido_nem_alterado(m, pedido, metodo):
    h = m.http("financeiro", "suporte")
    antes = m.banco.todos("SELECT * FROM pedidos_reembolso")
    for caminho in (f"{P}/reembolsos", f"{P}/reembolsos/{pedido['id']}"):
        r = h.request(metodo, caminho, json={"acao": "aprovar", "motivo": "x"})
        envelope_ok(r, 405, "metodo_nao_permitido")
        assert r.headers["allow"] == "GET"
    assert m.banco.todos("SELECT * FROM pedidos_reembolso") == antes and m.asaas.chamadas == 0
    assert m.auditoria("ver_fila_reembolsos") == [] and m.auditoria("ver_reembolso") == []


def test_a_decisao_existe_so_em_decisao_e_as_rotas_de_leitura_seguem_sem_chave_de_idempotencia(m, pedido):
    """C6 acrescentou `POST /reembolsos/{id}/decisao` (PLAN-012): a rota passou a existir de propósito (antes deste slice o teste exigia
    404/405). O que continua valendo: sem a chave de idempotência a decisão não acontece e nada é estornado."""
    h = m.http("financeiro", "suporte")
    m.reautenticar(h)
    r = h.post(f"{P}/reembolsos/{pedido['id']}/decisao", json={"acao": "aprovar", "motivo": "teste"})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "chave_idempotencia" and m.asaas.chamadas == 0
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", pedido["id"])["situacao"] == "em_analise"


@pytest.mark.parametrize("rota", ROTAS)
def test_origem_estranha_ou_ausente_e_recusada_e_nao_recebe_cors(m, pedido, rota):
    h = m.http("financeiro", "suporte")
    for origem in (None, "https://evil.example", "null"):
        hdr = {"Origin": origem} if origem else {}
        r = chama(TestClient(m.app, headers={"Cookie": f"{COOKIE['suporte']}={h.token}", **hdr}), rota, pedido["id"])
        assert r.status_code in (401, 403) and "access-control-allow-origin" not in r.headers
        assert "Ana" not in r.text and "itens" not in r.text


@pytest.mark.parametrize("rota", ROTAS)
def test_origem_da_area_recebe_cors_com_credenciais(m, pedido, rota):
    r = chama(m.http("financeiro", "suporte"), rota, pedido["id"])
    assert r.headers["access-control-allow-origin"] == ORIGEM["suporte"] and r.headers["access-control-allow-credentials"] == "true"


# ------------------------------------------------------------------------------------------------ erros

def test_404_do_detalhe_e_422_dos_parametros_tem_envelope_sem_eco(m, pedido):
    h = m.http("financeiro", "suporte")
    d = envelope_ok(h.get(f"{P}/reembolsos/999999"), 404, "pedido_inexistente")
    assert d["mensagem"] == "Não encontramos este pedido."
    r = h.get(f"{P}/reembolsos", params={"limite": "SEGREDO-ECO", "aba": "ECO-ABA"})
    envelope_ok(r, 422, "entrada_invalida")
    assert "SEGREDO-ECO" not in r.text and "ECO-ABA" not in r.text and "input" not in r.text and "ctx" not in r.text
    d = envelope_ok(h.get(f"{P}/reembolsos", params={"cursor": "ECO-CURSOR"}), 422, "cursor_invalido")
    assert "ECO-CURSOR" not in str(d)
    envelope_ok(h.get(f"{P}/reembolsos/abc"), 422, "entrada_invalida")


def test_parametro_extra_e_422_com_envelope_e_nao_audita(m, pedido):
    h = m.http("financeiro", "suporte")
    r = h.get(f"{P}/reembolsos", params={"aba": "para_decidir", "usuario": "x"})
    assert r.status_code == 422 and ENVELOPE <= set(r.json()["detail"]) and "usuario" not in r.text
    assert m.auditoria("ver_fila_reembolsos") == []
    r = h.get(f"{P}/reembolsos/{pedido['id']}", params={"x": 1})  # o detalhe também não aceita parâmetros soltos? (ignorados, só a fila é fechada)
    assert r.status_code == 200


def test_corpo_no_get_e_ignorado_e_nao_vira_filtro(m, pedido):
    h = m.http("financeiro", "suporte")
    r = h.request("GET", f"{P}/reembolsos", json={"aba": "decididos", "limite": 1})
    assert r.status_code == 200 and [i["aba"] for i in r.json()["itens"]] == ["para_decidir"]


# ------------------------------------------------------------------------------------------------ formatos

def folhas(no, caminho=""):
    if isinstance(no, dict):
        for k, v in no.items():
            yield from folhas(v, f"{caminho}.{k}")
    elif isinstance(no, list):
        for v in no:
            yield from folhas(v, caminho)
    else:
        yield caminho, no


def test_formatos_das_duas_rotas_camel_case_iso_utc_datas_e_centavos_inteiros(m):
    cs = semear_varios(m, 3)
    semear_pedido(m, cs[0], prazo="2026-12-08", revisao_manual=1)
    semear_pedido(m, cs[1], situacao="aprovado", decidido_em="2026-12-05 10:00:00", decidido_por_tipo="sistema", decidido_por_id="aprovado por prazo")
    h = m.http("financeiro", "suporte")
    corpos = [h.get(f"{P}/reembolsos", params={"aba": a}).json() for a in ("para_decidir", "decididos")]
    corpos += [h.get(f"{P}/reembolsos/{i['id']}").json() for c in corpos for i in c["itens"]]
    assert len(corpos) == 4
    for corpo in corpos:
        assert all(CAMEL.match(k) for k in chaves_do_json(corpo)), [k for k in chaves_do_json(corpo) if not CAMEL.match(k)]
        for caminho, v in folhas(corpo):
            nome = caminho.rsplit(".", 1)[-1]
            if nome in ("pedidoEm", "decididoEm", "primeiraConexao", "ultimaConexao") and v is not None:
                assert ISO.match(v), (caminho, v)
            if nome in ("prazo", "pagoEm", "data") and v is not None:
                assert DATA.match(v), (caminho, v)
            if nome.endswith("Centavos") and v is not None:
                assert type(v) is int, (caminho, v)
            if caminho in (".id", ".itens.id") or (caminho in (".diaN", ".itens.diaN") and v is not None):
                assert type(v) is int, (caminho, v)
    assert corpos[0]["itens"][0]["revisaoManual"] is True


def test_pedido_de_conta_que_ja_nao_existe_sai_sem_nome_e_sem_email(m):
    fantasma = {"id": str(uuid.uuid4()), "chave": "fantasma"}
    pid = semear_pedido(m, fantasma, feedback=None, subscription_id=None)
    h = m.http("financeiro", "suporte")
    item = h.get(f"{P}/reembolsos").json()["itens"][0]
    assert item["cliente"] == {"id": fantasma["id"], "nome": None, "emailMascarado": "***"} and item["plano"] is None
    d = h.get(f"{P}/reembolsos/{pid}")
    assert d.status_code == 200 and d.json()["revisao"] is None


def test_varias_pessoas_na_mesma_fila_cada_pagina_gera_a_sua_linha_de_auditoria(m, pedido):
    a, b = m.http("financeiro", "suporte"), m.http("admin", "suporte")
    a.get(f"{P}/reembolsos"), b.get(f"{P}/reembolsos"), b.get(f"{P}/reembolsos")
    por_pessoa = {}
    for l in m.auditoria("ver_fila_reembolsos"):
        por_pessoa[(l["equipe_id"], l["papel"])] = por_pessoa.get((l["equipe_id"], l["papel"]), 0) + 1
    assert por_pessoa == {(a.membro_id, "financeiro"): 1, (b.membro_id, "admin"): 2}
    from app.servicos.registro import conferir_auditoria
    assert conferir_auditoria(m.banco) is None  # a cadeia de hashes segue íntegra
