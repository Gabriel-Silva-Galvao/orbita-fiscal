"""PLAN-010 F1-T6 (RF-12 a RF-19, RNF-02): camada HTTP do login da equipe, `/equipe/v1`.

Contrato em PLAN-010 seção 6. Aqui ficam: login (cookie, erros, limites, área admin), logout, reautenticação (C08), `/eu`,
`exige`/`exige_area` (nega por padrão, ordem sessão → área → papel → reauth), `ultimo_uso` a no máximo 1×/min, `Cache-Control`,
`ConfereOrigem` estrito na equipe e o CORS sem `X-Motivo`. Pessoas e e-mails fictícios (`@orbita.test`).
"""
from __future__ import annotations

import json
import os
import time

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.equipe import sessao as sessao_mod
from app.equipe.main import ROTAS_PUBLICAS, create_equipe_app
from app.equipe.sessao import COOKIE, exige, exige_area
from app.servicos import identidade_equipe as ide
from app.servicos import permissoes
from app.servicos.base import Ator

S = get_settings()
ORIGEM = {"suporte": S.suporte_url, "admin": S.admin_url}
SESSAO = "/equipe/v1/sessao"
REAUTH = "/equipe/v1/sessao/reautenticar"
EU = "/equipe/v1/eu"


@pytest.fixture
def v1(equipe_semeada):
    """(cliente HTTP sem cookies, equipe semeada). Os cookies `Secure` não voltam sozinhos por http: cada teste os manda."""
    return TestClient(create_equipe_app(equipe_semeada.banco)), equipe_semeada


def corpo(eq, id_="s1", **over) -> dict:
    c = {"email": eq.email(id_), "senha": eq.senha, "codigo": eq.codigo(id_, time.time())}
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def liberar_passo(eq) -> None:
    """O TOTP não se reaproveita no mesmo passo de 30 s: os testes que entram duas vezes voltam o contador."""
    eq.banco.executar("UPDATE equipe_fator SET ultimo_passo = 0")


def login(http, eq, id_="s1", area="suporte", *, headers=None, **over):
    liberar_passo(eq)
    return http.post(SESSAO, json=corpo(eq, id_, **over), headers={"Origin": ORIGEM[area], **(headers or {})})


def cookie_de(r) -> tuple[str, str]:
    nome, _, resto = r.headers["set-cookie"].partition("=")
    return nome, resto.split(";", 1)[0]


def com_cookie(area: str, token: str) -> dict:
    return {"Origin": ORIGEM[area], "Cookie": f"{COOKIE[area]}={token}"}


def configurar(monkeypatch, **k) -> Settings:
    s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp=os.environ["EQUIPE_CHAVE_TOTP"], **k)
    monkeypatch.setattr(ide, "get_settings", lambda: s)
    return s


def n_tentativas(eq) -> int:
    return eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas")["n"]


def n_sessoes(eq) -> int:
    return eq.banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes")["n"]


# ----------------------------------------------------------------------------------------------------------------------
# Login
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("id_,area", [("s1", "suporte"), ("f1", "suporte"), ("a1", "suporte"), ("a1", "admin")])
def test_login_feliz_define_o_cookie_da_area_com_as_flags_exatas(v1, id_, area):
    http, eq = v1
    r = login(http, eq, id_, area, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Gecko/20100101 Firefox/130.0"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"id", "nome", "papel", "area", "expira_em", "ociosa_ate"}  # sem `codigos_restantes` com o código do app
    assert d["id"] == id_ and d["area"] == area and d["papel"] == {"s1": "suporte", "f1": "financeiro", "a1": "admin"}[id_]
    assert d["expira_em"] > d["ociosa_ate"] > time.time()
    nome, token = cookie_de(r)
    assert nome == COOKIE[area] and nome.startswith("__Host-orbita_") and len(token) >= 32
    bruto = r.headers["set-cookie"].lower()
    attrs = [a.strip() for a in bruto.split(";")[1:]]
    assert sorted(attrs) == ["httponly", "path=/", "samesite=strict", "secure"], attrs  # sem Domain, sem Max-Age, sem Expires
    assert token not in r.text  # o token só vai no cookie
    linha = eq.banco.um("SELECT ip, aparelho FROM equipe_sessoes")
    assert linha["ip"] == "testclient" and linha["aparelho"] == "Firefox no Windows"


def test_login_ignora_x_forwarded_for(v1):
    http, eq = v1
    r = login(http, eq, headers={"X-Forwarded-For": "203.0.113.50"})
    assert r.status_code == 200
    assert eq.banco.um("SELECT ip FROM equipe_sessoes")["ip"] == "testclient"  # SEC-030


def test_login_com_codigo_de_recuperacao_devolve_codigos_restantes(v1):
    http, eq = v1
    r = http.post(SESSAO, json={"email": eq.email("s1"), "senha": eq.senha, "recuperacao": eq.recuperacao["s1"][0]},
                  headers={"Origin": ORIGEM["suporte"]})
    assert r.status_code == 200 and r.json()["codigos_restantes"] == 9


def test_401_identico_para_email_inexistente_senha_errada_e_codigo_errado(v1):
    http, eq = v1
    casos = [
        login(http, eq, email="ninguem@orbita.test"),
        login(http, eq, senha="Senha-Errada-12345"),
        login(http, eq, codigo="000000"),
    ]
    assert [r.status_code for r in casos] == [401, 401, 401]
    assert casos[0].json() == casos[1].json() == casos[2].json()
    assert casos[0].json()["detail"]["codigo"] == "credenciais_invalidas"
    assert not any("set-cookie" in r.headers for r in casos)


def test_429_por_ip_sem_dizer_o_tempo(v1, monkeypatch):
    http, eq = v1
    configurar(monkeypatch, equipe_limite_ip=2)
    assert [login(http, eq, senha="Senha-Errada-12345").status_code for _ in range(2)] == [401, 401]
    r = login(http, eq, senha="Senha-Errada-12345")
    assert r.status_code == 429
    d = r.json()["detail"]
    assert d["codigo"] == "muitas_tentativas" and set(d) == {"codigo", "mensagem"}
    assert "retry-after" not in r.headers and not any(ch.isdigit() for ch in d["mensagem"])  # DN-09


def test_admin_com_ip_fora_de_admin_ips_leva_403_antes_da_senha(v1, monkeypatch):
    http, eq = v1
    configurar(monkeypatch, admin_ips="203.0.113.0/24")
    r = login(http, eq, "a1", "admin", senha="Senha-Errada-12345")  # IP do TestClient = "testclient": fora da lista
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "ip_recusado"
    assert n_tentativas(eq) == 0 and n_sessoes(eq) == 0
    dentro = TestClient(http.app, client=("203.0.113.9", 5000))
    assert login(dentro, eq, "a1", "admin").status_code == 200


# --- ARES-SEC-047: o contador do segundo fator pelo HTTP (a rede vem do IP do pedido, o 401 não muda) -----------------------

def _sha(texto: str) -> str:
    import hashlib

    return hashlib.sha256(texto.encode()).hexdigest()


def de_ip(http, ip: str) -> TestClient:
    return TestClient(http.app, client=(ip, 50000))


def codigo_que_nao_vale(eq, id_: str = "s1") -> str:
    agora = time.time()
    validos = {eq.codigo(id_, agora + d) for d in (-60, -30, 0, 30, 60)}
    return next(c for c in (f"{n:06d}" for n in range(111111, 999999, 111111)) if c not in validos)


def test_ares_sec_047_http_401_igual_e_rede_pelo_ip_do_pedido(v1):
    http, eq = v1
    errados = [login(de_ip(http, f"203.0.{k}.9"), eq, "s1", codigo=codigo_que_nao_vale(eq)) for k in range(1, 11)]  # 10 redes
    assert [r.status_code for r in errados] == [401] * 10
    certo = login(de_ip(http, "203.0.11.9"), eq, "s1")  # a 11ª rede, com senha e código certos
    assert certo.status_code == 401, certo.text  # antes da correção: 200 (cada rede nova valia 5 chutes)
    assert certo.json() == errados[0].json() and all(r.json() == errados[0].json() for r in errados)
    assert errados[0].json()["detail"]["codigo"] == "credenciais_invalidas"
    for r in (*errados, certo):
        assert "retry-after" not in r.headers and "set-cookie" not in r.headers
        assert not any(ch.isdigit() for ch in r.json()["detail"]["mensagem"])  # sem tempo
    assert n_sessoes(eq) == 0


def test_ares_sec_047_http_a_rede_e_a_do_ip_do_pedido_e_o_contador_soma_as_redes(v1):
    http, eq = v1
    ips = ("203.0.1.9", "203.0.1.200", "198.51.100.4")  # duas da mesma /24 e uma de outra
    for ip in ips:
        assert login(de_ip(http, ip), eq, "s1", codigo=codigo_que_nao_vale(eq)).status_code == 401
    prefixo = _sha("conta:s1:suporte")
    fator = prefixo + "/" + _sha("fator")
    chaves = {l["chave_hash"] for l in eq.banco.todos(
        "SELECT chave_hash FROM equipe_tentativas WHERE tipo = 'conta' AND substr(chave_hash, 1, 65) = ?", prefixo + "/")}
    por_rede = {prefixo + "/" + _sha("rede:v4:203.0.1.0/24"), prefixo + "/" + _sha("rede:v4:198.51.100.0/24")}
    assert chaves - {fator} == por_rede  # por rede: duas chaves (a /24 do IP do pedido, nunca o cabeçalho)
    n = eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'", fator)["n"]
    assert n == 3  # e o contador do fator soma as três, de qualquer rede


def test_admin_com_papel_que_nao_e_admin_leva_403_papel(v1):
    http, eq = v1
    r = login(http, eq, "s1", "admin", senha="Senha-Errada-12345")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "papel"
    assert n_tentativas(eq) == 0


def test_campo_a_mais_leva_422_sem_ecoar_a_senha(v1):
    http, eq = v1
    segredo = "Segredo-Que-Nao-Pode-Voltar-77"
    r = http.post(SESSAO, json={**corpo(eq), "senha": segredo, "admin": True}, headers={"Origin": ORIGEM["suporte"]})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "entrada_invalida"
    assert segredo not in r.text and "input" not in r.text
    assert n_tentativas(eq) == 0


@pytest.mark.parametrize("extra", [
    {"codigo": "123456", "recuperacao": "ABCDEFGHIJKLMNOP"},  # os dois
    {"codigo": None, "recuperacao": None},  # nenhum
])
def test_exatamente_um_entre_codigo_e_recuperacao(v1, extra):
    http, eq = v1
    c = {"email": eq.email("s1"), "senha": eq.senha, **{k: v for k, v in extra.items() if v is not None}}
    r = http.post(SESSAO, json=c, headers={"Origin": ORIGEM["suporte"]})
    assert r.status_code == 422
    assert n_tentativas(eq) == 0


@pytest.mark.parametrize("campo,valor", [
    ("email", "a" * 255), ("senha", "x" * 129), ("codigo", "12345"), ("codigo", "1234567"), ("codigo", "12345a"),
    ("codigo", "123456\n"), ("codigo", "١٢٣٤٥٦"), ("recuperacao", "A" * 25), ("senha", 123456), ("email", None),
])
def test_limites_e_formatos_do_corpo_do_login(v1, campo, valor):
    http, eq = v1
    c = {"email": eq.email("s1"), "senha": eq.senha, "codigo": "123456"}
    if campo == "recuperacao":
        c.pop("codigo")
    c[campo] = valor
    r = http.post(SESSAO, json=c, headers={"Origin": ORIGEM["suporte"]})
    assert r.status_code == 422, (campo, r.status_code)
    assert n_tentativas(eq) == 0


@pytest.mark.parametrize("campo", ["senha", "email", "recuperacao"])
def test_texto_com_surrogate_solto_leva_422_sem_contar_tentativa_C16(v1, campo):
    """C16 (F1T4): um surrogate solto não pode virar UTF-8 e quebraria o scrypt/hash DEPOIS da reserva (500)."""
    http, eq = v1
    base = {"email": eq.email("s1"), "senha": eq.senha}
    if campo == "recuperacao":
        base["recuperacao"] = "ABCDEFGHIJKLMNOP"
    else:
        base["codigo"] = "123456"
    base[campo] = "xxxxxxxxxxxxxxxxxxxxxxxxx"
    bruto = json.dumps(base).replace('"xxxxxxxxxxxxxxxxxxxxxxxxx"', '"\\ud800abcdefghijklmnop"')
    r = http.post(SESSAO, content=bruto.encode(), headers={"Origin": ORIGEM["suporte"], "Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["codigo"] == "entrada_invalida"
    assert n_tentativas(eq) == 0 and n_sessoes(eq) == 0


def test_escrita_sem_origin_leva_403_na_equipe(v1):
    http, eq = v1
    for metodo, rota in (("POST", SESSAO), ("DELETE", SESSAO), ("POST", REAUTH)):
        r = http.request(metodo, rota, json=corpo(eq) if metodo == "POST" else None)
        assert r.status_code == 403 and r.json()["detail"]["codigo"] == "origem_recusada", (metodo, rota)
    assert n_tentativas(eq) == 0


def test_api_do_cliente_continua_aceitando_escrita_sem_origin(api):
    http, *_ = api
    r = http.post("/auth/login", json={})
    assert r.status_code != 403 or r.json().get("codigo") != "origem_recusada"


def test_confere_origem_so_e_estrito_quando_pedido():
    import asyncio

    from app.http_seguranca import ConfereOrigem

    async def roda(estrito: bool) -> list[dict]:
        enviados: list[dict] = []

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 204, "headers": []})

        async def envia(m):
            enviados.append(m)

        mw = ConfereOrigem(app, {"https://a.test"}, exigir_origem=estrito) if estrito else ConfereOrigem(app, {"https://a.test"})
        await mw({"type": "http", "method": "POST", "headers": [], "path": "/x"}, None, envia)
        return enviados

    assert asyncio.run(roda(False))[0]["status"] == 204
    assert asyncio.run(roda(True))[0]["status"] == 403


def test_corpo_acima_de_64kb_leva_413(v1):
    http, eq = v1
    r = http.post(SESSAO, content=b'{"email":"' + b"a" * (65 * 1024) + b'"}', headers={"Origin": ORIGEM["suporte"], "Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"]["codigo"] == "pedido_grande"


def test_toda_resposta_da_equipe_tem_cache_control_no_store(v1):
    http, eq = v1
    ok = login(http, eq)
    _, token = cookie_de(ok)
    respostas = [
        ok,  # 200
        http.get(EU, headers=com_cookie("suporte", token)),  # 200
        http.get(EU, headers={"Origin": ORIGEM["suporte"]}),  # 401
        http.get(EU, headers={"Origin": S.site_url}),  # 403
        http.post(SESSAO, json={}, headers={"Origin": ORIGEM["suporte"]}),  # 422
        http.post(SESSAO, json={}),  # 403 sem Origin (middleware)
        http.get("/nao-existe", headers={"Origin": ORIGEM["suporte"]}),  # 404
        http.post("/saude", headers={"Origin": ORIGEM["suporte"]}),  # 405
        http.post(SESSAO, content=b"x" * (70 * 1024), headers={"Origin": ORIGEM["suporte"], "Content-Type": "application/json"}),  # 413
        http.delete(SESSAO, headers=com_cookie("suporte", token)),  # 204
        http.get("/saude"),
    ]
    assert [r.status_code for r in respostas] == [200, 200, 401, 403, 422, 403, 404, 405, 413, 204, 200]
    for r in respostas:
        assert r.headers.get("cache-control") == "no-store", (r.status_code, r.request.url)


# ----------------------------------------------------------------------------------------------------------------------
# Logout
# ----------------------------------------------------------------------------------------------------------------------

def test_logout_apaga_a_sessao_expira_o_cookie_e_e_idempotente(v1):
    http, eq = v1
    nome, token = cookie_de(login(http, eq))
    assert n_sessoes(eq) == 1
    r = http.delete(SESSAO, headers=com_cookie("suporte", token))
    assert r.status_code == 204 and r.content == b""
    assert n_sessoes(eq) == 0
    sc = r.headers["set-cookie"].lower()
    assert sc.startswith(nome.lower() + "=") and "max-age=0" in sc and "path=/" in sc and "secure" in sc and "httponly" in sc and "domain" not in sc
    assert http.get(EU, headers=com_cookie("suporte", token)).status_code == 401
    assert http.delete(SESSAO, headers=com_cookie("suporte", token)).status_code == 204  # de novo: idempotente
    assert http.delete(SESSAO, headers={"Origin": ORIGEM["suporte"]}).status_code == 204  # sem cookie


def test_logout_com_token_de_outra_area_nao_derruba_a_sessao(v1):
    http, eq = v1
    _, token = cookie_de(login(http, eq, "a1", "suporte"))
    r = http.delete(SESSAO, headers=com_cookie("admin", token))
    assert r.status_code == 204 and n_sessoes(eq) == 1
    assert http.get(EU, headers=com_cookie("suporte", token)).status_code == 200


# ----------------------------------------------------------------------------------------------------------------------
# Reautenticação
# ----------------------------------------------------------------------------------------------------------------------

def reauth(http, eq, area, token, id_="s1", **over):
    liberar_passo(eq)
    c = {"senha": eq.senha, "codigo": eq.codigo(id_, time.time())}
    c.update(over)
    return http.post(REAUTH, json=c, headers=com_cookie(area, token))


def test_reautenticar_troca_o_token_grava_reauth_ate_e_invalida_o_antigo(v1):
    http, eq = v1
    ini = login(http, eq)
    nome, velho = cookie_de(ini)
    criada = eq.banco.um("SELECT criada_em FROM equipe_sessoes")["criada_em"]
    r = reauth(http, eq, "suporte", velho)
    assert r.status_code == 200 and set(r.json()) == {"reauth_ate"}
    assert time.time() + 200 < r.json()["reauth_ate"] <= time.time() + 301
    nome2, novo = cookie_de(r)
    assert nome2 == nome and novo != velho
    attrs = sorted(a.strip() for a in r.headers["set-cookie"].lower().split(";")[1:])
    assert attrs == ["httponly", "path=/", "samesite=strict", "secure"]
    assert novo not in r.text
    assert http.get(EU, headers=com_cookie("suporte", velho)).status_code == 401  # o antigo morreu
    eu = http.get(EU, headers=com_cookie("suporte", novo))
    assert eu.status_code == 200 and eu.json()["reauth_ate"] == r.json()["reauth_ate"]
    assert n_sessoes(eq) == 1
    assert eq.banco.um("SELECT criada_em FROM equipe_sessoes")["criada_em"] == criada  # as 8 h não se estendem
    assert ini.json()["expira_em"] == eu.json()["expira_em"]


def test_reautenticar_com_codigo_errado_leva_401_e_mantem_a_sessao(v1):
    http, eq = v1
    _, token = cookie_de(login(http, eq))
    r = reauth(http, eq, "suporte", token, codigo="000000")
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "credenciais_invalidas"
    assert "set-cookie" not in r.headers
    assert http.get(EU, headers=com_cookie("suporte", token)).status_code == 200


def test_reautenticar_valida_o_corpo(v1):
    http, eq = v1
    _, token = cookie_de(login(http, eq))
    h = com_cookie("suporte", token)
    for ruim in ({"senha": "x", "codigo": "12345"}, {"senha": "x"}, {"senha": "x", "codigo": "123456", "recuperacao": "A" * 16},
                 {"senha": "x" * 129, "codigo": "123456"}, {"codigo": "123456"}):
        assert http.post(REAUTH, json=ruim, headers=h).status_code == 422, ruim
    bruto = b'{"senha":"\\ud800abcdefghijklm","codigo":"123456"}'
    assert http.post(REAUTH, content=bruto, headers={**h, "Content-Type": "application/json"}).status_code == 422
    assert n_tentativas(eq) == 1  # só a do login


def test_reautenticar_sem_sessao_leva_401(v1):
    http, eq = v1
    r = http.post(REAUTH, json={"senha": "x", "codigo": "123456"}, headers={"Origin": ORIGEM["suporte"]})
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "sem_sessao_equipe"


def test_C08_sessao_de_uma_area_usada_na_outra_leva_401_e_nao_e_tocada(v1):
    """C08 (F1T4): a área vem da sessão no servidor; token da área A em cookie/Origin da área B nunca reautentica."""
    http, eq = v1
    _, token = cookie_de(login(http, eq, "a1", "suporte"))
    antes = eq.banco.um("SELECT token_hash, criada_em, reauth_ate FROM equipe_sessoes")
    liberar_passo(eq)
    c = {"senha": eq.senha, "codigo": eq.codigo("a1", time.time())}
    # 1) cookie da área admin com o token da área suporte, Origin do admin
    assert http.post(REAUTH, json=c, headers=com_cookie("admin", token)).status_code == 401
    # 2) cookie do suporte, mas Origin do admin
    h = {"Origin": ORIGEM["admin"], "Cookie": f"{COOKIE['suporte']}={token}"}
    assert http.post(REAUTH, json=c, headers=h).status_code == 401
    assert eq.banco.um("SELECT token_hash, criada_em, reauth_ate FROM equipe_sessoes") == antes
    assert n_tentativas(eq) == 1  # só a do login: as recusas nem chegaram ao serviço
    assert http.get(EU, headers=com_cookie("suporte", token)).status_code == 200


# ----------------------------------------------------------------------------------------------------------------------
# GET /equipe/v1/eu
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("papel,area", [("suporte", "suporte"), ("financeiro", "suporte"), ("admin", "suporte"), ("admin", "admin")])
def test_eu_devolve_as_acoes_do_papel_na_area(equipe_como, papel, area):
    http = equipe_como(papel, area)
    r = http.get(EU)
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"id", "nome", "papel", "area", "expira_em", "ociosa_ate", "reauth_ate", "acoes"}
    assert d["id"] == http.membro_id and d["papel"] == papel and d["area"] == area and d["reauth_ate"] is None
    esperadas = [a for a in permissoes.ACOES if permissoes.pode(papel, area, a)]
    assert d["acoes"] == esperadas and esperadas  # exatamente a matriz, na ordem dela
    a = set(d["acoes"])
    assert {"ver_propria_sessao", "sair", "reautenticar", "buscar_cliente"} <= a
    assert ("decidir_reembolso" in a) == (papel in ("financeiro", "admin") and area == "suporte")
    assert ("suspender_reativar_apagar" in a) == (papel == "admin" and area == "admin")
    assert ("ver_assinatura_faturas" in a) == (papel != "suporte")
    assert ("ver_reembolsos" in a) == (papel in ("financeiro", "admin") and area == "suporte")  # PLAN-012 Q-01
    assert "ver_plugin_uso" not in a or (papel == "admin" and area == "admin")


def test_a_rota_antiga_equipe_eu_saiu(equipe_como):
    http = equipe_como("admin", "suporte")
    assert http.get("/equipe/eu").status_code == 404
    assert http.get(EU).status_code == 200


def test_eu_exige_sessao_e_a_da_propria_area(equipe_como):
    http = equipe_como("admin", "suporte")
    assert http.get(EU, headers={"Origin": ORIGEM["admin"]}).status_code == 401  # cookie do suporte, Origin do admin
    assert http.get(EU, headers={"Origin": ORIGEM["admin"], "Cookie": http.headers["Cookie"].replace(COOKIE["suporte"], COOKIE["admin"])}).status_code == 401


# ----------------------------------------------------------------------------------------------------------------------
# exige / exige_area
# ----------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def rotas_de_teste(equipe_como):
    """Rotas só dos testes, penduradas no app da equipe, para exercitar `exige` com cada ação da matriz."""
    http = equipe_como("suporte", "suporte")
    app = http.app

    def rota(acao):
        @app.get(f"/equipe/v1/_t/{acao}")
        def _r(ator: Ator = Depends(exige(acao))):
            return {"area": ator.area, "papel": ator.papel, "id": ator.id, "tipo": ator.tipo, "motivo": ator.motivo}

    for a in ("inexistente", "decidir_reembolso", "ver_documento_inteiro", "buscar_cliente", "suspender_reativar_apagar"):
        rota(a)
    # PLAN-014 C6 (D-15): também as demais ações com `reauth=True`, para o teste de falha fechada.
    from app.servicos import permissoes
    for a in sorted(a for a, r in permissoes.ACOES.items() if r.reauth):
        if a not in ("decidir_reembolso", "ver_documento_inteiro", "suspender_reativar_apagar"):
            rota(a)

    @app.get("/equipe/v1/_t/so_admin_area")
    def _a(ator: Ator = Depends(exige_area("admin"))):
        return {"area": ator.area}

    return equipe_como


def test_exige_devolve_ator_com_area(rotas_de_teste):
    http = rotas_de_teste("suporte", "suporte")
    d = http.get("/equipe/v1/_t/buscar_cliente").json()
    assert d["area"] == "suporte" and d["papel"] == "suporte" and d["tipo"] == "equipe" and d["id"] == http.membro_id


def test_exige_nega_acao_desconhecida_depois_da_sessao(rotas_de_teste):
    http = rotas_de_teste("admin", "admin")
    r = http.get("/equipe/v1/_t/inexistente")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "sem_permissao"
    sem = http.get("/equipe/v1/_t/inexistente", headers={"Cookie": ""})
    assert sem.status_code == 401  # sem sessão, 401 antes de qualquer outra coisa


def test_exige_ordem_sessao_area_papel(rotas_de_teste):
    f_sup = rotas_de_teste("financeiro", "suporte")
    r = f_sup.get("/equipe/v1/_t/decidir_reembolso")  # papel e área certos, mas a regra pede reauth
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar"
    f_sup.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ? WHERE equipe_id = ?", time.time() + 120, f_sup.membro_id)
    # PLAN-014 C6 (D-15): a janela não libera mais; só a rota que confere a confirmação no corpo (`confirmacao_na_rota=True`) passa.
    r = f_sup.get("/equipe/v1/_t/decidir_reembolso")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar"
    s_sup = rotas_de_teste("suporte", "suporte")
    r = s_sup.get("/equipe/v1/_t/decidir_reembolso")  # papel errado
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "papel"
    a_adm = rotas_de_teste("admin", "admin")
    r = a_adm.get("/equipe/v1/_t/decidir_reembolso")  # área errada: no admin. nem o Admin decide reembolso (D-01)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "area_recusada"
    s_adm = rotas_de_teste("suporte", "admin")  # papel que nem entra no admin.
    r = s_adm.get("/equipe/v1/_t/buscar_cliente")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "papel"


def test_exige_reauth_faltando_vencida_e_valida(rotas_de_teste):
    http = rotas_de_teste("admin", "admin")
    rota = "/equipe/v1/_t/ver_documento_inteiro"
    r = http.get(rota)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar"
    http.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ?", time.time() - 1)
    assert http.get(rota).status_code == 403
    # PLAN-014 C6 (D-15): nem a janela válida libera (falha fechada); a confirmação é da rota, no corpo da ação.
    http.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ?", time.time() + 120)
    r = http.get(rota)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar"
    # a janela não libera quem não tem a área: a ordem é área → papel → reauth
    sup = rotas_de_teste("suporte", "suporte")
    sup.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ?", time.time() + 120)
    r = sup.get(rota)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "area_recusada"


def test_exige_falha_fechada_em_toda_acao_com_reauth_sem_a_rota_declarar_a_confirmacao(rotas_de_teste):
    """PLAN-014 C6 (D-15): rota que usa `exige(acao)` de uma ação `reauth=True` sem declarar `confirmacao_na_rota=True` nunca libera, nem
    com a janela `reauth_ate` válida. Protege as ações que ainda não têm rota (PLAN-015 em diante) contra uma rota nova sem confirmação."""
    from app.servicos import permissoes
    com_reauth = [a for a, r in permissoes.ACOES.items() if r.reauth]
    assert com_reauth
    for acao in com_reauth:
        regra = permissoes.ACOES[acao]
        area, papeis = next((ar, p) for ar, p in regra.papeis_por_area.items() if p)
        http = rotas_de_teste(sorted(papeis)[0], area)
        http.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ? WHERE equipe_id = ?", time.time() + 120, http.membro_id)
        r = http.get(f"/equipe/v1/_t/{acao}")
        assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar", acao


def test_exige_area_recusa_a_outra_area(rotas_de_teste):
    assert rotas_de_teste("admin", "admin").get("/equipe/v1/_t/so_admin_area").json() == {"area": "admin"}
    r = rotas_de_teste("admin", "suporte").get("/equipe/v1/_t/so_admin_area")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "area_recusada"


def test_x_motivo_nao_vira_motivo_do_ator(rotas_de_teste):
    http = rotas_de_teste("suporte", "suporte")
    d = http.get("/equipe/v1/_t/buscar_cliente", headers={"X-Motivo": "porque sim, vou olhar"}).json()
    assert d["motivo"] is None


def test_equipe_logada_sem_papeis_nao_existe_mais():
    assert not hasattr(sessao_mod, "equipe_logada")


def test_x_motivo_saiu_do_cors(equipe_como):
    http = equipe_como("suporte", "suporte")
    pre = http.options(EU, headers={"Origin": ORIGEM["suporte"], "Access-Control-Request-Method": "GET",
                                    "Access-Control-Request-Headers": "content-type"})
    assert pre.status_code == 200
    assert "x-motivo" not in pre.headers["access-control-allow-headers"].lower()
    ruim = http.options(EU, headers={"Origin": ORIGEM["suporte"], "Access-Control-Request-Method": "GET",
                                     "Access-Control-Request-Headers": "x-motivo"})
    assert ruim.status_code == 400  # cabeçalho não permitido


# ----------------------------------------------------------------------------------------------------------------------
# ultimo_uso no máximo 1x/min (RNF-02)
# ----------------------------------------------------------------------------------------------------------------------

def test_ultimo_uso_so_e_regravado_depois_de_60_segundos(equipe_como, monkeypatch):
    http = equipe_como("suporte", "suporte")
    t0 = time.time()
    http.banco.executar("UPDATE equipe_sessoes SET criada_em = ?, ultimo_uso = ?", t0, t0)

    def uso() -> float:
        return http.banco.um("SELECT ultimo_uso FROM equipe_sessoes")["ultimo_uso"]

    monkeypatch.setattr(sessao_mod, "_relogio", lambda: t0 + 10)
    assert http.get(EU).status_code == 200 and uso() == t0
    monkeypatch.setattr(sessao_mod, "_relogio", lambda: t0 + 59)
    assert http.get(EU).status_code == 200 and uso() == t0
    monkeypatch.setattr(sessao_mod, "_relogio", lambda: t0 + 61)
    r = http.get(EU)
    assert r.status_code == 200 and uso() == t0 + 61
    assert r.json()["ociosa_ate"] == t0 + 61 + sessao_mod.OCIOSA_SEGUNDOS
    monkeypatch.setattr(sessao_mod, "_relogio", lambda: t0 + 100)
    http.get(EU)
    assert uso() == t0 + 61


def test_ociosidade_continua_valendo_com_a_gravacao_espacada(equipe_como, monkeypatch):
    http = equipe_como("suporte", "suporte")
    t0 = time.time()
    http.banco.executar("UPDATE equipe_sessoes SET criada_em = ?, ultimo_uso = ?", t0, t0)
    monkeypatch.setattr(sessao_mod, "_relogio", lambda: t0 + sessao_mod.OCIOSA_SEGUNDOS + 1)
    assert http.get(EU).status_code == 401


# ----------------------------------------------------------------------------------------------------------------------
# Contrato das rotas
# ----------------------------------------------------------------------------------------------------------------------

def test_rotas_v1_existem_e_as_publicas_nao_mudam(equipe_como):
    http = equipe_como("suporte", "suporte")
    nomes = {f"{m} {r.path}" for r in http.app.routes for m in getattr(r, "methods", ()) if r.path.startswith(("/equipe", "/saude"))}
    assert {"POST /equipe/v1/sessao", "DELETE /equipe/v1/sessao", "POST /equipe/v1/sessao/reautenticar", "GET /equipe/v1/eu"} <= nomes
    assert "GET /equipe/eu" not in nomes
    # PLAN-014 C8 (D-12): + o resgate do bilhete de troca de área (público por desenho: quem autentica é o bilhete no corpo).
    assert ROTAS_PUBLICAS == frozenset({"GET /saude", "POST /equipe/v1/sessao", "DELETE /equipe/v1/sessao", "POST /equipe/v1/sessao/area/resgate"})
