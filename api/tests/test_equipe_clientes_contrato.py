"""PLAN-012 C3, contrato HTTP das 4 rotas de Clientes da equipe (`/equipe/v1/clientes/...`): o que `test_equipe_clientes.py` ainda não prende.

Cobre o envelope de erro (401/403/404/405/413/422/429), Content-Type, cabeçalhos de segurança, validação do corpo e do id (sem eco do que foi
enviado), campos extras (mass assignment), 401 por sessão revogada ou de outra área, origem e CORS (preflight e resposta real), forma e formato
das chaves (camelCase, ISO 8601 UTC, centavos inteiros), limites de motivo e termo, ausência de `/openapi.json` e um teto de latência de fumaça.
Tudo em processo (TestClient), banco temporário, Asaas falso, dados fictícios, nenhuma rede. Não repete o que o outro arquivo já prova.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from .helpers_plan012 import CELULAS, ORIGEM, P, novo_mundo, semear_cliente

ENVELOPE = {"codigo", "mensagem"}
ZERO = "00000000-0000-4000-8000-000000000000"
ROTAS = [  # (nome, método, caminho, corpo)
    ("busca", "POST", "/clientes/busca", {"termo": "ana@exemplo.com.br"}),
    ("ficha", "GET", "/clientes/{id}", None),
    ("documento", "POST", "/clientes/{id}/documento", {"motivo": "Pedido do titular por telefone"}),
    ("encerrar", "POST", "/clientes/{id}/sessoes/encerrar", {"motivo": "Cliente perdeu o celular"}),
]
IDS_ROTAS = [r[0] for r in ROTAS]


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def ana(m):
    return semear_cliente(m, "ana", email="ana@exemplo.com.br")


def chama(http, rota, cid, corpo=None, **kw):
    _, metodo, caminho, corpo_padrao = next(r for r in ROTAS if r[0] == rota)
    return http.request(metodo, P + caminho.replace("{id}", cid), json=corpo_padrao if corpo is None else corpo, **kw) if metodo == "POST" \
        else http.request(metodo, P + caminho.replace("{id}", cid), **kw)


def anonimo(m, origem: str | None = "suporte", **headers) -> TestClient:
    h = {"Origin": ORIGEM[origem]} if origem else {}
    return TestClient(m.app, headers={**h, **headers})


def envelope_ok(r, status: int, codigo: str | None = None):
    assert r.status_code == status, r.text
    assert r.headers["content-type"].split(";")[0] == "application/json"
    d = r.json()
    assert set(d) == {"detail"} and ENVELOPE <= set(d["detail"]) and isinstance(d["detail"]["codigo"], str) and isinstance(d["detail"]["mensagem"], str)
    if codigo:
        assert d["detail"]["codigo"] == codigo
    return d["detail"]


# ------------------------------------------------------------------------------------------------ 401

@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_401_sem_cookie_tem_envelope_json_e_nao_diz_se_o_cliente_existe(m, ana, rota):
    a, b = (envelope_ok(chama(anonimo(m), rota, cid), 401, "sem_sessao_equipe") for cid in (ana["id"], ZERO))
    assert a == b


@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_401_com_cookie_lixo_ou_vazio(m, ana, rota):
    from app.equipe.sessao import COOKIE
    for valor in ("lixo", "", "A" * 5000):
        c = anonimo(m, Cookie=f"{COOKIE['suporte']}={valor}")
        envelope_ok(chama(c, rota, ana["id"]), 401, "sem_sessao_equipe")
    assert m.auditoria() == []


@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_401_vem_antes_da_validacao_do_corpo_e_do_id(m, rota):
    # sem sessão, nem o formato do id nem o do corpo é comentado: 401 igual
    c = anonimo(m)
    r = c.request(ROTAS[IDS_ROTAS.index(rota)][1], P + ROTAS[IDS_ROTAS.index(rota)][2].replace("{id}", "nao-e-uuid"), json={"lixo": 1})
    envelope_ok(r, 401, "sem_sessao_equipe")


@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_401_depois_do_logout_o_mesmo_cookie_nao_vale_mais(m, ana, rota):
    h = m.http("suporte", "suporte", novo=True)
    assert chama(h, "ficha", ana["id"]).status_code == 200
    antigo = dict(h.cookies)
    assert h.delete(f"{P}/sessao").status_code in (200, 204)
    h.cookies.clear()
    replay = anonimo(m, Cookie="; ".join(f"{k}={v}" for k, v in antigo.items()) or f"__Host-orbita_suporte={h.token}")
    envelope_ok(chama(replay, rota, ana["id"]), 401, "sem_sessao_equipe")


@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_401_sessao_ociosa_ou_de_pessoa_removida(m, ana, rota):
    h = m.http("suporte", "suporte", novo=True)
    m.banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ? WHERE equipe_id = ?", time.time() - 31 * 60, h.membro_id)
    envelope_ok(chama(h, rota, ana["id"]), 401)
    h2 = m.http("suporte", "suporte", novo=True)
    m.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = ?", h2.membro_id)
    envelope_ok(chama(h2, rota, ana["id"]), 401)


@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_401_token_de_uma_area_nao_vale_na_outra(m, ana, rota):
    from app.equipe.sessao import COOKIE
    h = m.http("admin", "suporte", novo=True)
    if rota == "documento":
        m.reautenticar(h)
    # mesmo token, cookie e origem da outra área
    c = anonimo(m, "admin", Cookie=f"{COOKIE['admin']}={h.token}")
    envelope_ok(chama(c, rota, ana["id"]), 401, "sem_sessao_equipe")
    # origem de uma área com o cookie da outra
    c2 = anonimo(m, "admin", Cookie=f"{COOKIE['suporte']}={h.token}")
    envelope_ok(chama(c2, rota, ana["id"]), 401, "sem_sessao_equipe")


# ------------------------------------------------------------------------------------------------ origem

@pytest.mark.parametrize("rota", ["busca", "documento", "encerrar"])
def test_post_sem_origin_ou_de_outro_site_e_403_origem_recusada_antes_de_tudo(m, ana, rota):
    h = m.http("suporte", "suporte")
    for origem in (None, "https://evil.example", "null", ORIGEM["suporte"] + ".evil.example"):
        hdr = {"Origin": origem} if origem else {}
        c = TestClient(m.app, headers={"Cookie": f"__Host-orbita_suporte={h.token}", **hdr})
        r = chama(c, rota, ana["id"])
        assert r.status_code == 403 and r.headers["content-type"].split(";")[0] == "application/json"
        assert r.json()["detail"]["codigo"] == "origem_recusada" and r.json()["codigo"] == "origem_recusada"  # corpo plano + `detail` (DN-01)
        assert "access-control-allow-origin" not in r.headers
    assert m.auditoria() == []


def test_get_da_ficha_com_origin_estranho_nao_recebe_cors_e_sem_origin_e_recusada(m, ana):
    h = m.http("suporte", "suporte")
    r = TestClient(m.app, headers={"Origin": "https://evil.example", "Cookie": f"__Host-orbita_suporte={h.token}"}).get(f"{P}/clientes/{ana['id']}")
    assert "access-control-allow-origin" not in r.headers and r.status_code in (401, 403)
    assert "ana@" not in r.text
    r = TestClient(m.app, headers={"Cookie": f"__Host-orbita_suporte={h.token}"}).get(f"{P}/clientes/{ana['id']}")
    assert r.status_code in (401, 403) and "ana@" not in r.text  # só navegador de uma área fala com a equipe


# ------------------------------------------------------------------------------------------------ 403

@pytest.mark.parametrize("rota", IDS_ROTAS)
@pytest.mark.parametrize("papel,area", [("suporte", "admin"), ("financeiro", "admin")])
def test_403_papel_errado_na_area_admin_tem_envelope_sem_dado_do_cliente(m, ana, rota, papel, area):
    h = m.http(papel, area)
    r = chama(h, rota, ana["id"])
    d = envelope_ok(r, 403, "papel")
    assert set(d) == ENVELOPE and "ana" not in r.text.lower() and "123.456" not in r.text
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("papel,area", [("suporte", "suporte"), ("financeiro", "suporte"), ("admin", "suporte")])
def test_403_documento_na_area_suporte_e_area_recusada_mesmo_para_admin_com_reauth(m, ana, papel, area):
    h = m.http(papel, area)
    m.reautenticar(h)
    d = envelope_ok(chama(h, "documento", ana["id"]), 403, "area_recusada")
    assert set(d) == ENVELOPE


@pytest.mark.parametrize("rota", ["documento", "encerrar", "ficha"])
def test_403_nao_e_trocado_por_422_quando_o_corpo_e_invalido(m, rota):
    # papel sem direito + id e corpo inválidos: continua 403 (autorização antes da validação)
    h = m.http("suporte", "admin")
    r = h.request(ROTAS[IDS_ROTAS.index(rota)][1], f"{P}/clientes/nao-e-uuid" + ("/documento" if rota == "documento" else "/sessoes/encerrar" if rota == "encerrar" else ""),
                  json=None if rota == "ficha" else {"lixo": 1})
    envelope_ok(r, 403, "papel")


# ------------------------------------------------------------------------------------------------ 404

def test_404_cliente_inexistente_e_rotas_desconhecidas_tem_envelope(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    for rota in ("ficha", "documento", "encerrar"):
        envelope_ok(chama(h, rota, ZERO), 404, "cliente_inexistente")
    for cam in ("/clientes", "/clientes/" + ana["id"] + "/outra", "/clientes/" + ana["id"] + "/sessoes", "/clientes/busca/x"):
        r = h.get(P + cam)
        d = envelope_ok(r, r.status_code)
        assert r.status_code in (404, 405) and "ana@" not in r.text and d["codigo"] in ("nao_encontrado", "metodo_nao_permitido")


def test_404_nao_confirma_existencia_do_cliente_para_quem_nao_pode_ver(m, ana):
    # papel sem direito: 403 igual para existente e inexistente
    h = m.http("suporte", "admin")
    a, b = (chama(h, "ficha", cid) for cid in (ana["id"], ZERO))
    assert a.status_code == b.status_code == 403 and a.json() == b.json()


# ------------------------------------------------------------------------------------------------ 405

@pytest.mark.parametrize("metodo", ["PUT", "PATCH", "DELETE", "POST"])
def test_405_metodo_errado_na_ficha(m, ana, metodo):
    h = m.http("admin", "admin")
    r = h.request(metodo, f"{P}/clientes/{ana['id']}", json={})
    envelope_ok(r, 405, "metodo_nao_permitido")
    assert r.headers["allow"] == "GET"


@pytest.mark.parametrize("caminho,permitido", [("/documento", "POST"), ("/sessoes/encerrar", "POST")])
@pytest.mark.parametrize("metodo", ["GET", "PUT", "DELETE", "PATCH"])
def test_405_metodo_errado_nas_acoes(m, ana, caminho, permitido, metodo):
    h = m.http("admin", "admin")
    r = h.request(metodo, f"{P}/clientes/{ana['id']}{caminho}", json={"motivo": "motivo valido"} if metodo != "GET" else None)
    envelope_ok(r, 405, "metodo_nao_permitido")
    assert permitido in r.headers["allow"]
    assert m.auditoria() == []


def test_get_em_busca_nunca_devolve_cliente_nem_audita_busca(m, ana):
    # `/clientes/busca` casa com `/clientes/{cliente_id}` para GET: o id "busca" não é uuid4, então 422 (autenticado) e nada é lido
    h = m.http("suporte", "suporte")
    r = h.get(f"{P}/clientes/busca", params={"termo": ana["email"]})
    assert r.status_code in (405, 422) and ana["email"] not in r.text and ana["id"] not in r.text
    envelope_ok(r, r.status_code)
    assert m.auditoria("buscar_cliente") == [] and m.auditoria("ver_ficha") == []
    envelope_ok(anonimo(m).get(f"{P}/clientes/busca"), 401)


# ------------------------------------------------------------------------------------------------ 422: corpo

CORPOS_RUINS_BUSCA = [{}, {"termo": None}, {"termo": 123}, {"termo": True}, {"termo": ["a"]}, {"termo": {"a": 1}}, {"Termo": "x"}, [], "texto", 5, None]


@pytest.mark.parametrize("corpo", CORPOS_RUINS_BUSCA)
def test_422_busca_corpo_de_tipo_errado_ou_sem_termo(m, ana, corpo):
    r = m.http("suporte", "suporte").post(f"{P}/clientes/busca", json=corpo)
    d = envelope_ok(r, 422, "entrada_invalida")
    assert isinstance(d["campos"], list) and d["campos"]
    assert "input" not in r.text and "ctx" not in r.text
    assert m.auditoria("buscar_cliente") == []


@pytest.mark.parametrize("corpo", [{}, {"motivo": None}, {"motivo": 123}, {"motivo": ["motivo valido"]}, {"Motivo": "motivo valido"}, [], "motivo valido", None])
@pytest.mark.parametrize("rota", ["documento", "encerrar"])
def test_422_motivo_ausente_ou_de_tipo_errado(m, ana, rota, corpo):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    r = h.post(f"{P}/clientes/{ana['id']}/" + ("documento" if rota == "documento" else "sessoes/encerrar"), json=corpo)
    envelope_ok(r, 422, "entrada_invalida")
    assert "123.456" not in r.text and m.auditoria("ver_documento_inteiro") == [] and m.auditoria("equipe_encerrou_sessoes") == []
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 3


@pytest.mark.parametrize("rota", ["busca", "documento", "encerrar"])
def test_422_json_malformado_e_content_type_errado_nao_passam(m, ana, rota):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    _, _, cam, _ = next(r for r in ROTAS if r[0] == rota)
    url = P + cam.replace("{id}", ana["id"])
    for conteudo, tipo in ((b"{nao e json", "application/json"), (b"", "application/json"), (b'{"termo":"x","motivo":"motivo valido"}', "text/plain"),
                           (b"termo=x&motivo=motivo+valido", "application/x-www-form-urlencoded")):
        r = h.post(url, content=conteudo, headers={"Content-Type": tipo})
        assert r.status_code in (400, 415, 422), (tipo, r.status_code, r.text)
        assert r.headers["content-type"].split(";")[0] == "application/json" and "detail" in r.json()
    assert m.auditoria("buscar_cliente") == [] and m.auditoria("equipe_encerrou_sessoes") == [] and m.auditoria("ver_documento_inteiro") == []


@pytest.mark.parametrize("rota,extra", [
    ("busca", {"papel": "admin"}), ("busca", {"area": "admin"}), ("busca", {"equipe_id": "x"}), ("busca", {"ator": {"papel": "admin"}}),
    ("documento", {"papel": "admin"}), ("documento", {"cliente_id": "x"}), ("documento", {"reauth": True}),
    ("encerrar", {"papel": "admin"}), ("encerrar", {"cliente_id": "x"}), ("encerrar", {"encerradas": 99}), ("encerrar", {"usuario_id": "x"}),
])
def test_422_campo_extra_e_mass_assignment_sem_efeito_e_sem_eco(m, ana, rota, extra):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    base = {"busca": {"termo": ana["email"]}, "documento": {"motivo": "motivo valido"}, "encerrar": {"motivo": "motivo valido"}}[rota]
    url = {"busca": "/clientes/busca", "documento": f"/clientes/{ana['id']}/documento", "encerrar": f"/clientes/{ana['id']}/sessoes/encerrar"}[rota]
    marcador = "ECO-DO-VALOR-ENVIADO"
    corpo = {**base, **{k: (marcador if isinstance(v, (str, bool)) else v) for k, v in extra.items()}}
    r = h.post(P + url, json=corpo)
    d = envelope_ok(r, 422, "entrada_invalida")
    assert any(k in c for c in d["campos"] for k in extra) and marcador not in r.text and "123.456" not in r.text
    assert m.auditoria("buscar_cliente") == [] and m.auditoria("ver_documento_inteiro") == [] and m.auditoria("equipe_encerrou_sessoes") == []
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 3


def test_422_nao_devolve_o_valor_enviado(m, ana):
    h = m.http("suporte", "suporte")
    r = h.post(f"{P}/clientes/busca", json={"termo": ["SEGREDO-EM-LISTA"], "senha": "SEGREDO-EXTRA"})
    assert r.status_code == 422 and "SEGREDO" not in r.text


def test_422_query_string_desconhecida_e_ignorada_e_nao_muda_o_papel(m, ana):
    h = m.http("suporte", "suporte")
    r = h.get(f"{P}/clientes/{ana['id']}", params={"papel": "admin", "area": "admin", "incluirDocumento": "1", "campos": "assinatura"})
    # MD-2 (PLAN-014, §9.7 "contrato, papel a verificar na execução"): a ficha do Suporte ganha `quitacao`; o conjunto continua exato.
    assert r.status_code == 200 and set(r.json()) == {"conta", "plano", "plugin", "aparelhos", "historico", "acoes", "quitacao"} and "123.456.789-00" not in r.text


# ------------------------------------------------------------------------------------------------ 422: limites do termo e do motivo

@pytest.mark.parametrize("tam,esperado", [(254, 200), (255, 422)])
def test_termo_no_limite_de_254_aceita_e_255_recusa(m, tam, esperado):
    termo = "a" * (tam - len("@exemplo.com.br")) + "@exemplo.com.br"
    assert len(termo) == tam
    r = m.http("suporte", "suporte").post(f"{P}/clientes/busca", json={"termo": termo})
    assert r.status_code == esperado
    if esperado == 200:
        assert r.json() == {"cliente": None}
    else:
        envelope_ok(r, 422, "termo_invalido")


@pytest.mark.parametrize("termo", ["   ", "\n", "\x00", "ana\x00@exemplo.com.br", "ana@exemplo.com.br\n", "ａｎａ@exemplo.com.br", "ÁNA@exemplo.com.br", "🙂"])
def test_termo_estranho_vira_nada_encontrado_igual_a_inexistente(m, ana, termo):
    h = m.http("suporte", "suporte")
    r, ref = h.post(f"{P}/clientes/busca", json={"termo": termo}), h.post(f"{P}/clientes/busca", json={"termo": "ninguem@exemplo.com.br"})
    if termo == "ana@exemplo.com.br\n":
        assert r.status_code == 200  # `strip` normaliza: o espaço final não impede de achar
        return
    assert (r.status_code, r.text) == (ref.status_code, ref.text) == (200, '{"cliente":null}')


def test_busca_nao_encontrado_igual_em_corpo_e_cabecalhos_para_tres_entradas(m, ana):
    h = m.http("suporte", "suporte")
    rs = [h.post(f"{P}/clientes/busca", json={"termo": t}) for t in ("ninguem@exemplo.com.br", "xx", ZERO, "ANA", "ana@exemplo.com.br ' --")]
    assert {r.status_code for r in rs} == {200} and len({r.content for r in rs}) == 1 and len({r.headers["content-length"] for r in rs}) == 1
    assert len({r.headers["content-type"] for r in rs}) == 1


@pytest.mark.parametrize("rota", ["documento", "encerrar"])
@pytest.mark.parametrize("motivo,esperado", [("abc", 200), ("x" * 300, 200), ("  " + "x" * 300 + "  ", 200), ("a\tb\n c", 200), ("ab", 422), ("x" * 301, 422),
                                             ("\n\n\n", 422), ("\t   ", 422), ("   ab   ", 422)])
def test_motivo_fronteiras_3_e_300_depois_de_normalizar(m, ana, rota, motivo, esperado):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    r = h.post(f"{P}/clientes/{ana['id']}/" + ("documento" if rota == "documento" else "sessoes/encerrar"), json={"motivo": motivo})
    assert r.status_code == esperado, r.text
    if esperado == 422:
        envelope_ok(r, 422)
        assert "123.456" not in r.text


@pytest.mark.parametrize("rota", ["documento", "encerrar"])
def test_motivo_enorme_e_recusado_sem_eco(m, ana, rota):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    r = h.post(f"{P}/clientes/{ana['id']}/" + ("documento" if rota == "documento" else "sessoes/encerrar"), json={"motivo": "ENORME" * 5000})
    assert r.status_code == 422 and "ENORME" not in r.text and "123.456" not in r.text


@pytest.mark.parametrize("rota", ["busca", "documento", "encerrar"])
def test_413_corpo_acima_de_64_kib_tem_envelope_pelo_content_length_e_em_pedacos(m, ana, rota):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    _, _, cam, _ = next(r for r in ROTAS if r[0] == rota)
    url = P + cam.replace("{id}", ana["id"])
    grande = json.dumps({"termo": "x" * 70_000, "motivo": "x" * 70_000}).encode()
    r = h.post(url, content=grande, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"]["codigo"] == "pedido_grande"
    r = h.post(url, content=(grande[i:i + 8192] for i in range(0, len(grande), 8192)), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"]["codigo"] == "pedido_grande"
    assert m.auditoria("buscar_cliente") == [] and m.auditoria("ver_documento_inteiro") == []


# ------------------------------------------------------------------------------------------------ 422: id no caminho

IDS_RUINS = ["nao-e-uuid", "cli_abc123", "123", "x" * 36, "00000000-0000-1000-8000-000000000000", "00000000-0000-4000-c000-000000000000",
             "00000000000040008000000000000000", "00000000-0000-4000-8000-00000000000g", "%20" + ZERO, ZERO + "%0A", ZERO + "%20",
             "0000000-0000-4000-8000-000000000000", ZERO + "0", "%27%20OR%20%271%27%3D%271"]


@pytest.mark.parametrize("cid", IDS_RUINS)
def test_422_id_fora_do_formato_uuid4_nas_tres_rotas_com_id(m, ana, cid):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    for rota in ("ficha", "documento", "encerrar"):
        _, metodo, cam, _ = next(r for r in ROTAS if r[0] == rota)
        url = P + cam.replace("{id}", cid)
        r = h.request(metodo, url, json={"motivo": "motivo valido"} if metodo == "POST" else None)
        d = envelope_ok(r, 422, "entrada_invalida")
        assert any("cliente_id" in c for c in d["campos"]) and "ana@" not in r.text and "123.456" not in r.text
    assert m.auditoria("ver_ficha") == [] and m.auditoria("ver_documento_inteiro") == [] and m.auditoria("equipe_encerrou_sessoes") == []
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 3


def test_id_com_barra_codificada_nao_casa_com_rota_e_da_404_com_envelope(m, ana):
    h = m.http("admin", "admin")
    envelope_ok(h.get(f"{P}/clientes/..%2Fx"), 404, "nao_encontrado")
    assert m.auditoria("ver_ficha") == []


def test_id_uuid4_valido_aceita_maiusculas_e_devolve_o_id_canonico(m, ana):
    h = m.http("suporte", "suporte")
    r = h.get(f"{P}/clientes/{ana['id'].upper()}")
    assert r.status_code == 200 and r.json()["conta"]["id"] == ana["id"]


# ------------------------------------------------------------------------------------------------ Content-Type e cabeçalhos

@pytest.mark.parametrize("papel,area", [("suporte", "suporte"), ("admin", "admin")])
@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_resposta_e_json_utf8_com_cabecalhos_de_seguranca_em_sucesso_e_em_erro(m, ana, rota, papel, area):
    h = m.http(papel, area)
    m.reautenticar(h)
    respostas = [chama(h, rota, ana["id"]), chama(h, rota, "invalido"), chama(anonimo(m, area), rota, ana["id"])]
    if rota != "busca":
        respostas.append(chama(h, rota, ZERO))
    for r in respostas:
        assert r.headers["content-type"].split(";")[0] == "application/json"
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "default-src 'none'" in r.headers["content-security-policy"]
        assert r.headers["cache-control"] == "no-store" and "noindex" in r.headers["x-robots-tag"]
        assert "set-cookie" not in r.headers
        r.json()


@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_resposta_em_429_tem_envelope_json_e_no_store(m, ana, rota):
    from app.equipe import limites
    acao = {"busca": "buscar_cliente", "ficha": "ver_ficha", "documento": "ver_documento_inteiro"}.get(rota)
    if not acao:
        pytest.skip("encerrar sessões não tem limite próprio no contrato (Q-05 lista busca, ficha e documento)")
    h = m.http("admin", "admin")
    m.reautenticar(h)
    from app.servicos.base import ErroDeNegocio
    for _ in range(200):
        try:
            limites.consumir(m.banco, h.membro_id, acao)
        except ErroDeNegocio:
            break
    r = chama(h, rota, ana["id"])
    d = envelope_ok(r, 429, "limite_excedido")
    assert set(d) == ENVELOPE and r.headers["cache-control"] == "no-store" and "ana@" not in r.text and "123.456" not in r.text


def test_nada_de_openapi_nem_docs_pelo_http(m, ana):
    h = m.http("admin", "admin")
    for cam in ("/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect", "/equipe/v1/openapi.json"):
        assert h.get(cam).status_code in (404, 405) and "clientes" not in h.get(cam).text


def test_nao_existe_rota_de_listagem_nem_exportacao_de_clientes(m, ana):
    h = m.http("admin", "admin")
    for metodo in ("GET", "POST"):
        for cam in ("/clientes", "/clientes/", "/clientes/lista", "/clientes/exportar", "/clientes?pagina=1", "/clientes/*", "/clientes/%25"):
            r = h.request(metodo, P + cam, json={} if metodo == "POST" else None)
            assert r.status_code in (404, 405, 422, 307, 308) and "ana@" not in r.text and ana["id"] not in r.text, (metodo, cam, r.status_code)


# ------------------------------------------------------------------------------------------------ CORS

@pytest.mark.parametrize("area", ["suporte", "admin"])
@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_preflight_das_quatro_rotas_a_partir_das_origens_permitidas(m, ana, rota, area):
    _, metodo, cam, _ = next(r for r in ROTAS if r[0] == rota)
    r = TestClient(m.app).options(P + cam.replace("{id}", ana["id"]), headers={
        "Origin": ORIGEM[area], "Access-Control-Request-Method": metodo, "Access-Control-Request-Headers": "content-type"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == ORIGEM[area]
    assert r.headers["access-control-allow-credentials"] == "true" and metodo in r.headers["access-control-allow-methods"]
    assert "*" not in r.headers["access-control-allow-origin"] and "*" not in r.headers.get("access-control-allow-headers", "")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert "ana@" not in r.text and m.auditoria() == []


@pytest.mark.parametrize("origem", ["https://evil.example", "null", "http://localhost:4321", "http://localhost:4322.evil.example", "http://localhost:9999"])
@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_preflight_de_origem_nao_permitida_e_recusado_sem_allow_origin(m, ana, rota, origem):
    _, metodo, cam, _ = next(r for r in ROTAS if r[0] == rota)
    assert origem not in ORIGEM.values()
    r = TestClient(m.app).options(P + cam.replace("{id}", ana["id"]), headers={
        "Origin": origem, "Access-Control-Request-Method": metodo, "Access-Control-Request-Headers": "content-type"})
    assert r.status_code == 400 and r.headers.get("access-control-allow-origin") not in (origem, "*")  # o Starlette pode ecoar `allow-credentials`, sem efeito sem allow-origin


@pytest.mark.parametrize("cabecalho", ["authorization", "x-motivo", "x-papel", "x-forwarded-for", "content-type, x-admin"])
def test_preflight_com_cabecalho_nao_permitido_e_recusado(m, ana, cabecalho):
    r = TestClient(m.app).options(f"{P}/clientes/busca", headers={
        "Origin": ORIGEM["suporte"], "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": cabecalho})
    assert r.status_code == 400


@pytest.mark.parametrize("metodo", ["TRACE", "CONNECT", "FOO"])
def test_preflight_com_metodo_fora_da_lista_e_recusado(m, metodo):
    r = TestClient(m.app).options(f"{P}/clientes/busca", headers={"Origin": ORIGEM["suporte"], "Access-Control-Request-Method": metodo})
    assert r.status_code == 400


def test_resposta_real_so_ecoa_a_origem_da_propria_area_com_credenciais(m, ana):
    for area in ("suporte", "admin"):
        h = m.http("admin", area)
        r = h.post(f"{P}/clientes/busca", json={"termo": ana["email"]})
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == ORIGEM[area] and r.headers["access-control-allow-credentials"] == "true"
        assert "origin" in r.headers.get("vary", "").lower()
        # também no erro
        r = h.get(f"{P}/clientes/nao-e-uuid")
        assert r.status_code == 422 and r.headers["access-control-allow-origin"] == ORIGEM[area]


def test_preflight_nao_depende_de_sessao_e_nao_gera_auditoria(m, ana):
    c = TestClient(m.app)
    for i in range(3):
        assert c.options(f"{P}/clientes/{ana['id']}", headers={"Origin": ORIGEM["suporte"], "Access-Control-Request-Method": "GET"}).status_code == 200
    assert m.auditoria() == []


# ------------------------------------------------------------------------------------------------ forma: camelCase, ISO 8601 UTC, centavos

CAMEL = re.compile(r"^[a-z][a-zA-Z0-9]*$")
INSTANTE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def percorrer(o, caminho=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from percorrer(v, f"{caminho}.{k}")
            yield ("chave", f"{caminho}.{k}", k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from percorrer(v, f"{caminho}[{i}]")
    else:
        yield ("valor", caminho, o)


@pytest.mark.parametrize("papel,area", [("suporte", "suporte"), ("financeiro", "suporte"), ("admin", "suporte"), ("admin", "admin")])
def test_ficha_so_chaves_camelcase_sem_texto_de_data_ou_dinheiro_e_centavos_inteiros(m, ana, papel, area):
    d = m.http(papel, area).get(f"{P}/clientes/{ana['id']}").json()
    achados = list(percorrer(d))
    assert all(CAMEL.match(k) for t, _, k in achados if t == "chave"), [k for t, _, k in achados if t == "chave" and not CAMEL.match(k)]
    for t, c, v in achados:
        if t != "valor" or not isinstance(v, str):
            continue
        assert "R$" not in v and not re.search(r"\d{2}/\d{2}/\d{4}", v), (c, v)
        if re.match(r"^\d{4}-\d{2}-\d{2}", v):
            assert INSTANTE.match(v) or DATA.match(v), (c, v)
            datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ" if INSTANTE.match(v) else "%Y-%m-%d")
    for t, c, v in achados:
        if t == "valor" and c.endswith("Centavos"):
            assert type(v) is int and v >= 0, (c, v)
    flutuantes = [c for t, c, v in achados if t == "valor" and isinstance(v, float)]
    assert flutuantes in ([], [".pluginUso.diasEntrePrimeiraEUltima"])


def test_busca_resposta_so_tem_id_e_nome_do_cliente(m, ana):
    r = m.http("suporte", "suporte").post(f"{P}/clientes/busca", json={"termo": ana["email"]})
    assert set(r.json()) == {"cliente"} and set(r.json()["cliente"]) == {"id", "nome"} and re.match(r"^[0-9a-f-]{36}$", r.json()["cliente"]["id"])


def test_encerrar_devolve_so_um_inteiro_nao_negativo(m, ana):
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15): encerrar sessões passou a pedir confirmação (o helper a manda no corpo)
    r = h.post(f"{P}/clientes/{ana['id']}/sessoes/encerrar", json={"motivo": "motivo valido"})
    assert r.json() == {"encerradas": 2} and type(r.json()["encerradas"]) is int


def test_documento_resposta_so_com_tipo_documento_e_validoate_instante_utc(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    d = h.post(f"{P}/clientes/{ana['id']}/documento", json={"motivo": "motivo valido"}).json()
    assert set(d) == {"tipo", "documento", "validoAte"} and INSTANTE.match(d["validoAte"]) and d["tipo"] in ("CPF", "CNPJ")
    assert re.match(r"^\d{3}\.\d{3}\.\d{3}-\d{2}$", d["documento"])


def test_ficha_instante_com_zona_e_sempre_utc_z_mesmo_sem_ultimo_acesso(m):
    c = semear_cliente(m, "sem", ultima_atividade=None, nome="Sem")
    d = m.http("suporte", "suporte").get(f"{P}/clientes/{c['id']}").json()
    assert d["conta"]["ultimoAcesso"] is None and INSTANTE.match(d["conta"]["criadoEm"])


def test_ficha_sessao_e_dados_de_cada_cliente_nao_se_misturam(m, ana):
    bia = semear_cliente(m, "bia", nome="Bia Exemplo", email="bia@exemplo.com.br", doc="98765432100")
    h = m.http("financeiro", "suporte")
    a, b = (h.get(f"{P}/clientes/{c['id']}").json() for c in (ana, bia))
    assert a["conta"]["email"] == ana["email"] and b["conta"]["email"] == bia["email"]
    assert b["conta"]["documento"]["mascarado"] == "***.654.***-**" and b["notaFiscal"]["nome"] == "Bia Exemplo" and "Ana" not in json.dumps(b)


# ------------------------------------------------------------------------------------------------ Idempotency-Key e replay

@pytest.mark.parametrize("chave", ["", "nao-e-uuid", "00000000-0000-4000-8000-000000000000"])
def test_encerrar_e_busca_ignoram_idempotency_key_sem_422(m, ana, chave):
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15)
    assert h.post(f"{P}/clientes/busca", json={"termo": ana["email"]}, headers={"Idempotency-Key": chave}).status_code == 200
    r = h.post(f"{P}/clientes/{ana['id']}/sessoes/encerrar", json={"motivo": "motivo valido"}, headers={"Idempotency-Key": chave})
    assert r.status_code == 200


def test_replay_da_mesma_requisicao_e_idempotente_no_efeito_e_audita_cada_execucao(m, ana):
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15): cada repetição manda a sua confirmação (código novo)
    rs = [h.post(f"{P}/clientes/{ana['id']}/sessoes/encerrar", json={"motivo": "motivo valido"}) for _ in range(3)]
    assert [r.json()["encerradas"] for r in rs] == [2, 0, 0]
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 0
    assert len(m.auditoria("equipe_encerrou_sessoes", h.membro_id)) == 3
    assert len(m.banco.todos("SELECT 1 FROM emails_saida")) == 1  # o aviso por e-mail não se repete


def test_encerrar_so_derruba_sessoes_do_cliente_e_nunca_a_da_propria_equipe(m, ana):
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15)
    h.post(f"{P}/clientes/{ana['id']}/sessoes/encerrar", json={"motivo": "motivo valido"})
    assert m.banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes WHERE equipe_id = ?", h.membro_id)["n"] == 1
    assert h.get(f"{P}/clientes/{ana['id']}").status_code == 200


# ------------------------------------------------------------------------------------------------ matriz de métodos x papéis (fumaça)

@pytest.mark.parametrize("papel,area", CELULAS)
def test_toda_negativa_e_toda_aceitacao_trazem_content_type_json(m, ana, papel, area):
    h = m.http(papel, area)
    for rota in IDS_ROTAS:
        r = chama(h, rota, ana["id"])
        assert r.headers["content-type"].split(";")[0] == "application/json" and r.status_code in (200, 403)


# ------------------------------------------------------------------------------------------------ latência (fumaça)

@pytest.mark.parametrize("rota", IDS_ROTAS)
def test_fumaca_de_latencia_em_processo_abaixo_de_2_s(m, ana, rota):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    chama(h, rota, ana["id"])  # aquece
    tempos = []
    for _ in range(5):
        t = time.perf_counter()
        r = chama(h, rota, ana["id"])
        tempos.append(time.perf_counter() - t)
        assert r.status_code == 200
    assert max(tempos) < 2.0, tempos
