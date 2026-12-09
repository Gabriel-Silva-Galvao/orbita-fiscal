"""PLAN-014 C4 (D-16): API de Auditoria da equipe: `GET /equipe/v1/auditoria`, `GET /equipe/v1/auditoria/opcoes` e
`POST /equipe/v1/auditoria/cadeia` (secoes 5, 6, 8 e 9.4 do plano). So Admin no `admin.`; leituras auditadas (`ver_auditoria`,
`conferiu_cadeia`); lista fechada de parametros e de acoes; keyset por `id`; sem IP, aparelho nem hash (Q-07); carimbo da cadeia (Q-08).
Dados ficticios, banco temporario. O modulo novo e importado so dentro dos testes (a coleta funciona antes de ele existir).
"""
from __future__ import annotations

import importlib
import importlib.util
import re
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import Banco, transacao
from app.equipe import limites
from app.equipe import sessao as sessao_mod
from app.servicos import registro
from app.servicos.base import Ator

from .helpers_plan012 import CELULAS, ORIGEM, chaves_do_json, novo_mundo, semear_cliente, semear_pedido

P = "/equipe/v1"
AUD, OPC, CAD = P + "/auditoria", P + "/auditoria/opcoes", P + "/auditoria/cadeia"
ROTAS = [("GET", AUD, "ver_auditoria"), ("GET", OPC, "ver_auditoria"), ("POST", CAD, "conferir_cadeia_auditoria")]
ITEM = {"id", "quando", "pessoa", "acao", "acaoRotulo", "alvo", "motivo"}
PROIBIDAS = {"ip", "aparelho", "hash", "hash_anterior", "hashAnterior", "senha", "senha_hash", "email", "equipe_id"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


@pytest.fixture
def aud():
    assert importlib.util.find_spec("app.servicos.auditoria_equipe") is not None, "app/servicos/auditoria_equipe.py ainda nao existe"
    return importlib.import_module("app.servicos.auditoria_equipe")


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def adm(m):
    return m.http("admin", "admin")


def ator_de(http) -> Ator:
    return Ator("equipe", http.membro_id, papel="admin", area="admin")


def chamar(http, metodo, caminho, **k):
    return http.get(caminho, **k) if metodo == "GET" else http.post(caminho, json={}, **k)


def inserir(m, acao, *, quando="2026-12-08 12:00:00", equipe_id=None, papel=None, alvo_tipo=None, alvo_id=None, motivo=None, ip=None,
            aparelho=None) -> int:
    """Uma linha da auditoria com `quando` escolhido, mantendo a cadeia de hashes certa (o mesmo calculo de `registro`)."""
    with transacao(m.banco) as con:
        ultima = con.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
        anterior = ultima[0] if ultima else ""
        linha = {"quando": quando, "equipe_id": equipe_id, "papel": papel, "acao": acao, "alvo_tipo": alvo_tipo, "alvo_id": alvo_id,
                 "motivo": motivo, "ip": ip, "aparelho": aparelho}
        return con.execute(
            "INSERT INTO auditoria (quando, equipe_id, papel, acao, alvo_tipo, alvo_id, motivo, ip, aparelho, hash_anterior, hash)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (quando, equipe_id, papel, acao, alvo_tipo, alvo_id, motivo, ip, aparelho, anterior, registro._hash(anterior, linha)),
        ).lastrowid


def inserir_muitas(m, n: int) -> None:
    with transacao(m.banco) as con:
        ultima = con.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
        anterior = ultima[0] if ultima else ""
        linhas = []
        for i in range(n):
            linha = {"quando": "2026-12-01 10:00:00", "equipe_id": None, "papel": "sistema", "acao": "buscar_cliente", "alvo_tipo": None,
                     "alvo_id": None, "motivo": f"m{i}", "ip": None, "aparelho": None}
            h = registro._hash(anterior, linha)
            linhas.append((linha["quando"], "sistema", "buscar_cliente", f"m{i}", anterior, h))
            anterior = h
        con.executemany("INSERT INTO auditoria (quando, papel, acao, motivo, hash_anterior, hash) VALUES (?,?,?,?,?,?)", linhas)


def ids_sem_leituras(r) -> set[int]:
    """Ids da pagina sem as linhas `ver_auditoria` (cada listagem grava uma, e elas entram nas listagens seguintes)."""
    return {i["id"] for i in r.json()["itens"] if i["acao"] != "ver_auditoria"}


def tirar_gatilho(m, nome: str) -> None:
    m.banco.executar(f"DROP TRIGGER {nome}")  # so neste banco temporario: a auditoria de verdade nunca perde o gatilho


# ------------------------------------------------------------------------------------------------ D16-1: matriz

@pytest.mark.parametrize("papel,area", CELULAS)
@pytest.mark.parametrize("metodo,caminho,acao", ROTAS, ids=["lista", "opcoes", "cadeia"])
def test_d16_1_matriz_celula_a_celula_so_admin_no_admin_passa(m, papel, area, metodo, caminho, acao):
    http = m.http(papel, area, novo=True)
    r = chamar(http, metodo, caminho)
    if (papel, area) == ("admin", "admin"):
        assert r.status_code == 200, r.text
        return
    assert r.status_code == 403, (papel, area, r.status_code, r.text)
    assert r.json()["detail"]["codigo"] in ("area_recusada", "papel")
    linhas = m.auditoria("acesso_negado", equipe_id=http.membro_id)  # 403 auditado (Q-14)
    assert len(linhas) == 1 and linhas[0]["motivo"] == f"{acao}:{r.json()['detail']['codigo']}"
    assert m.auditoria("ver_auditoria") == [] and m.auditoria("conferiu_cadeia") == []  # nada lido, nada conferido


@pytest.mark.parametrize("metodo,caminho,acao", ROTAS, ids=["lista", "opcoes", "cadeia"])
def test_d16_1_sem_sessao_401(m, metodo, caminho, acao):
    r = chamar(TestClient(m.app, headers={"Origin": ORIGEM["admin"]}), metodo, caminho)
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "sem_sessao_equipe"


@pytest.mark.parametrize("metodo,caminho,acao", ROTAS, ids=["lista", "opcoes", "cadeia"])
def test_d16_1_ip_fora_de_admin_ips_403_ip_recusado_e_dentro_passa(m, adm, monkeypatch, metodo, caminho, acao):
    s = get_settings().model_copy(update={"admin_ips": "203.0.113.0/24"})
    monkeypatch.setattr(sessao_mod, "get_settings", lambda: s)
    r = chamar(adm, metodo, caminho)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "ip_recusado"
    dentro = TestClient(m.app, client=("203.0.113.9", 5000), headers=dict(adm.headers))
    assert chamar(dentro, metodo, caminho).status_code == 200


def test_d16_1_as_duas_acoes_novas_estao_na_matriz_sem_reauth_nem_motivo():
    from app.servicos import permissoes

    for acao in ("ver_auditoria", "conferir_cadeia_auditoria"):
        assert acao in permissoes.ACOES, acao
        regra = permissoes.ACOES[acao]
        assert (regra.reauth, regra.motivo) == (False, "nao")
        assert [(p, a) for p in ("suporte", "financeiro", "admin") for a in ("suporte", "admin") if permissoes.pode(p, a, acao)] == [("admin", "admin")]


def test_d16_1_servico_recusa_quem_a_matriz_nao_libera_mesmo_sem_a_rota(m, aud):
    for ator in (Ator("equipe", "x", papel="admin", area="suporte"), Ator("equipe", "x", papel="suporte", area="admin"),
                 Ator.cliente("u"), Ator.sistema("rotina"), Ator("equipe", None, papel="admin", area="admin")):
        for chamada in (lambda a: aud.listar(m.banco, a, {}, 50, None, ip=None), lambda a: aud.opcoes(m.banco, a),
                        lambda a: aud.conferir_cadeia(m.banco, a, ip=None)):
            with pytest.raises(Exception) as e:
                chamada(ator)
            assert getattr(e.value, "status", None) == 403, (ator, e.value)


# ------------------------------------------------------------------------------------------------ D16-2: formato e LGPD

def test_d16_2_itens_com_exatamente_as_chaves_do_contrato_e_sem_ip_aparelho_nem_hash(m, adm):
    c = semear_cliente(m, "ana")
    inserir(m, "ver_documento_inteiro", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c["id"], motivo="Conferir o cadastro",
            ip="198.51.100.77", aparelho="Navegador-Secreto-X")
    inserir(m, "reembolso_aprovado", papel="sistema", alvo_tipo="conta", alvo_id=c["id"], motivo="Conferência do estorno no Asaas")
    inserir(m, "criou_primeiro_admin", papel="servidor", alvo_tipo="equipe", alvo_id=adm.membro_id)
    r = adm.get(AUD)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert set(corpo) == {"itens", "proximo"} and corpo["proximo"] is None and len(corpo["itens"]) == 3
    for item in corpo["itens"]:
        assert set(item) == ITEM, item
        assert ISO.fullmatch(item["quando"]) and isinstance(item["acaoRotulo"], str) and item["acaoRotulo"] != item["acao"]
    assert not PROIBIDAS & set(chaves_do_json(corpo))
    for segredo in ("198.51.100.77", "Navegador-Secreto-X", *[l["hash"] for l in m.auditoria()], *[l["hash_anterior"] for l in m.auditoria() if l["hash_anterior"]]):
        assert segredo not in r.text
    por_acao = {i["acao"]: i for i in corpo["itens"]}
    pessoa = por_acao["ver_documento_inteiro"]["pessoa"]
    assert pessoa == {"id": adm.membro_id, "nome": "Membro admin", "papel": "admin"}
    assert por_acao["ver_documento_inteiro"]["alvo"] == {"tipo": "conta", "id": c["id"]}
    assert por_acao["ver_documento_inteiro"]["motivo"] == "Conferir o cadastro"
    assert por_acao["reembolso_aprovado"]["pessoa"] is None and por_acao["criou_primeiro_admin"]["pessoa"] is None  # sistema e servidor


def test_d16_2_linha_sem_alvo_e_sem_motivo_vem_com_alvo_e_motivo_nulos(m, adm):
    inserir(m, "reautenticou", equipe_id=adm.membro_id, papel="admin")
    item = adm.get(AUD).json()["itens"][0]
    assert item["alvo"] is None and item["motivo"] is None and item["pessoa"]["id"] == adm.membro_id


def test_d16_2_acao_fora_do_dicionario_nunca_mostra_o_codigo_cru_como_rotulo(m, adm):
    inserir(m, "acao_que_nao_existe_x", papel="sistema")
    item = adm.get(AUD).json()["itens"][0]
    assert item["acao"] == "acao_que_nao_existe_x" and item["acaoRotulo"] != "acao_que_nao_existe_x" and item["acaoRotulo"]


def test_d16_2_opcoes_pessoas_e_lista_fechada_de_acoes(m, adm, aud):
    m.banco.executar("INSERT INTO equipe (id, nome, email, papel, removido_em) VALUES ('rm1', 'Rita Removida', 'rm1@orbita.test', 'suporte', datetime('now'))")
    r = adm.get(OPC)
    assert r.status_code == 200 and set(r.json()) == {"pessoas", "acoes"}
    pessoas = {p["id"]: p for p in r.json()["pessoas"]}
    assert set(pessoas["rm1"]) == {"id", "nome", "papel", "removida"} and pessoas["rm1"]["removida"] is True
    assert pessoas[adm.membro_id]["removida"] is False and pessoas[adm.membro_id]["papel"] == "admin"
    acoes = {a["id"]: a["rotulo"] for a in r.json()["acoes"]}
    assert {"ver_auditoria", "conferiu_cadeia", "buscar_cliente", "ver_ficha", "reembolso_aprovado", "acesso_negado", "entrou"} <= set(acoes)
    assert set(acoes) == set(aud.ROTULOS_AUDITORIA) and all(v and v != k for k, v in acoes.items())
    assert not PROIBIDAS & set(chaves_do_json(r.json())) and "orbita.test" not in r.text  # e-mail da equipe nao sai


# ------------------------------------------------------------------------------------------------ D16-3: filtros e injecao

RUINS = [
    {"foo": "1"}, {"limite": "x"}, {"limite": "0"}, {"antes": "abc"}, {"antes": "0"}, {"antes": "-5"},
    {"pessoa": ""}, {"pessoa": "' OR 1=1"}, {"pessoa": "%"}, {"pessoa": "a b"}, {"pessoa": "x" * 80},
    {"cliente": "nao-e-uuid"}, {"cliente": "%"}, {"cliente": "' OR 1=1"}, {"cliente": str(uuid.uuid1())}, {"cliente": ""},
    {"pedido": "abc"}, {"pedido": "1' OR '1'='1"}, {"pedido": "%"}, {"pedido": "-1"}, {"pedido": "1234567890123"}, {"pedido": ""},
    {"acao": "nao_existe"}, {"acao": "%"}, {"acao": "_"}, {"acao": "' OR 1=1"}, {"acao": "buscar_%"}, {"acao": ""}, {"acao": "BUSCAR_CLIENTE"},
    {"de": "2026-13-01"}, {"de": "ontem"}, {"de": "2026-12-1"}, {"ate": "2026-02-30"}, {"ate": "2026-12-01T00:00:00"}, {"de": ""},
    {"de": "2026-12-10", "ate": "2026-12-01"}, {"de": "2025-01-01", "ate": "2026-12-01"},
]


@pytest.mark.parametrize("params", RUINS, ids=[str(sorted(p.items())) for p in RUINS])
def test_d16_3_parametro_desconhecido_ou_fora_do_formato_leva_422_e_nao_audita(m, adm, params):
    r = adm.get(AUD, params=params)
    assert r.status_code == 422, (params, r.status_code, r.text)
    assert "itens" not in r.text and m.auditoria("ver_auditoria") == []


def test_d16_3_parametro_repetido_leva_422(m, adm):
    assert adm.get(AUD + "?acao=buscar_cliente&acao=ver_ficha").status_code == 422
    assert adm.get(AUD + "?limite=5&limite=6").status_code == 422
    assert adm.get(AUD + "?pessoa=a1&pessoa=a2").status_code == 422


def test_d16_3_periodo_de_400_dias_passa_e_401_nao(m, adm):
    assert adm.get(AUD, params={"de": "2025-11-01", "ate": "2026-12-05"}).status_code == 200  # 400 dias contando os dois extremos
    assert adm.get(AUD, params={"de": "2025-11-01", "ate": "2026-12-06"}).status_code == 422
    assert adm.get(AUD, params={"de": "2026-12-01", "ate": "2026-12-01"}).status_code == 200


HOSTIS = ["' OR 1=1", "%", "_", "a%", "1 OR 1=1", "x' UNION SELECT 1--", "%' OR '%'='", "\\"]


@pytest.mark.parametrize("parametro", ["pessoa", "cliente", "pedido", "acao"])
def test_d16_3_textos_hostis_nunca_casam(m, adm, parametro):
    c = semear_cliente(m, "ana")
    inserir(m, "ver_ficha", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c["id"])
    inserir(m, "buscar_cliente", papel="sistema")
    for texto in HOSTIS:
        r = adm.get(AUD, params={parametro: texto})
        assert r.status_code == 422 or r.json()["itens"] == [], (parametro, texto, r.text)
    # o `_` e o `%` nao sao curinga: so o valor exato casa
    r = adm.get(AUD, params={"pessoa": "_"})
    assert r.status_code == 200 and r.json()["itens"] == []


def _semear_filtros(m, adm):
    c1, c2 = semear_cliente(m, "ana"), semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    outro = "m-outra-pessoa"
    m.banco.executar("INSERT INTO equipe (id, nome, email, papel) VALUES (?, 'Olga Outra', 'olga@orbita.test', 'financeiro')", outro)
    r1 = inserir(m, "ver_ficha", quando="2026-12-01 15:00:00", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c1["id"])
    r2 = inserir(m, "ver_documento_inteiro", quando="2026-12-02 10:00:00", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta",
                 alvo_id=c1["id"], motivo="Conferir o cadastro")
    r3 = inserir(m, "ver_ficha", quando="2026-12-03 12:00:00", equipe_id=outro, papel="financeiro", alvo_tipo="conta", alvo_id=c2["id"])
    r4 = inserir(m, "reembolso_aprovado", quando="2026-12-05 09:00:00", papel="sistema", alvo_tipo="conta", alvo_id=c1["id"])
    r5 = inserir(m, "ver_ficha", quando="2026-12-03 02:30:00", equipe_id=outro, papel="financeiro", alvo_tipo="conta", alvo_id=c2["id"])  # 23:30 de 02/12 em SP
    r6 = inserir(m, "ver_ficha", quando="2026-12-02 02:59:59", equipe_id=outro, papel="financeiro", alvo_tipo="conta", alvo_id=c2["id"])  # 23:59 de 01/12 em SP
    return {"c1": c1, "c2": c2, "outro": outro, "r": (r1, r2, r3, r4, r5, r6)}


def test_d16_3_filtros_isolados_e_combinados_dao_o_resultado_certo(m, adm):
    s = _semear_filtros(m, adm)
    r1, r2, r3, r4, r5, r6 = s["r"]
    c1, c2, outro = s["c1"]["id"], s["c2"]["id"], s["outro"]

    def ids(**p):
        r = adm.get(AUD, params=p)
        assert r.status_code == 200, (p, r.text)
        return ids_sem_leituras(r)

    assert ids() == {r1, r2, r3, r4, r5, r6}
    assert ids(cliente=c1) == {r1, r2, r4} and ids(cliente=c1.upper()) == {r1, r2, r4} and ids(cliente=c2) == {r3, r5, r6}
    assert ids(cliente=c1, acao="ver_ficha") == {r1} and ids(acao="ver_ficha") == {r1, r3, r5, r6}
    assert ids(pessoa=outro) == {r3, r5, r6} and ids(pessoa=outro, cliente=c1) == set()
    assert ids(acao="reembolso_aprovado") == {r4} and ids(acao="entrou") == set()
    # datas em America/Sao_Paulo (UTC-3): o dia 02/12 vai de 02/12 03:00 UTC a 03/12 03:00 UTC (fim exclusivo)
    assert ids(de="2026-12-02", ate="2026-12-02") == {r2, r5}
    assert ids(de="2026-12-01", ate="2026-12-01") == {r1, r6}
    assert ids(de="2026-12-03") == {r3, r4} and ids(ate="2026-12-01") == {r1, r6}
    assert ids(de="2026-12-02", ate="2026-12-03", pessoa=outro) == {r3, r5}


def test_d16_3_filtro_de_pedido_olha_as_linhas_de_reembolso_da_conta_dona_do_pedido(m, adm):
    """`decisao_reembolso._auditar` grava `alvo_tipo='conta'` e `alvo_id=usuario_id` (nunca o id do pedido): o filtro `pedido` resolve a
    conta do pedido e mostra so as linhas de reembolso dessa conta."""
    c1, c2 = semear_cliente(m, "ana"), semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    pedido = semear_pedido(m, c1)
    a = inserir(m, "reembolso_decisao_iniciada", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c1["id"], motivo="Pedido conferido")
    b = inserir(m, "reembolso_aprovado", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c1["id"], motivo="Pedido conferido")
    inserir(m, "ver_ficha", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c1["id"])  # mesma conta, nao e de reembolso
    inserir(m, "reembolso_aprovado", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c2["id"])  # outra conta
    d = inserir(m, "ver_reembolso", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=c1["id"])
    assert ids_sem_leituras(adm.get(AUD, params={"pedido": str(pedido)})) == {a, b, d}
    assert adm.get(AUD, params={"pedido": "999999"}).json()["itens"] == []  # pedido que nao existe: lista vazia, nao erro
    assert adm.get(AUD, params={"pedido": str(pedido), "cliente": c2["id"]}).json()["itens"] == []  # filtros se somam (E)


# ------------------------------------------------------------------------------------------------ D16-4: paginacao

def test_d16_4_limite_101_e_0_levam_422_e_100_passa(m, adm):
    assert adm.get(AUD, params={"limite": 101}).status_code == 422
    assert adm.get(AUD, params={"limite": 0}).status_code == 422
    assert adm.get(AUD, params={"limite": 100}).status_code == 200


def test_d16_4_padrao_de_50_e_ordem_do_mais_novo_para_o_mais_antigo(m, adm):
    inserir_muitas(m, 60)
    r = adm.get(AUD).json()
    assert len(r["itens"]) == 50 and r["proximo"] == r["itens"][-1]["id"]
    ids = [i["id"] for i in r["itens"]]
    assert ids == sorted(ids, reverse=True)


def test_d16_4_paginacao_keyset_estavel_com_insercoes_no_meio_e_proximo_nulo_no_fim(m, adm):
    seeds = [inserir(m, "buscar_cliente", papel="sistema", motivo=f"linha {i}") for i in range(7)]
    p1 = adm.get(AUD, params={"limite": 3, "acao": "buscar_cliente"}).json()
    assert [i["id"] for i in p1["itens"]] == seeds[::-1][:3] and p1["proximo"] == seeds[::-1][2]
    for i in range(3):  # entram linhas novas no meio da leitura: nao desloca a pagina seguinte
        inserir(m, "buscar_cliente", papel="sistema", motivo=f"nova {i}")
    p2 = adm.get(AUD, params={"limite": 3, "acao": "buscar_cliente", "antes": p1["proximo"]}).json()
    assert [i["id"] for i in p2["itens"]] == seeds[::-1][3:6] and p2["proximo"] == seeds[::-1][5]
    p3 = adm.get(AUD, params={"limite": 3, "acao": "buscar_cliente", "antes": p2["proximo"]}).json()
    assert [i["id"] for i in p3["itens"]] == [seeds[0]] and p3["proximo"] is None


def test_d16_4_pagina_exata_nao_inventa_proxima(m, adm):
    seeds = [inserir(m, "buscar_cliente", papel="sistema") for _ in range(3)]
    r = adm.get(AUD, params={"limite": 3, "acao": "buscar_cliente"}).json()
    assert [i["id"] for i in r["itens"]] == seeds[::-1] and r["proximo"] is None


# ------------------------------------------------------------------------------------------------ D16-5: texto vem como texto

def test_d16_5_motivo_com_script_volta_como_texto_json(m, adm):
    perigoso = "<script>alert('x')</script> & \"aspas\""
    inserir(m, "ver_documento_inteiro", equipe_id=adm.membro_id, papel="admin", alvo_tipo="conta", alvo_id=str(uuid.uuid4()), motivo=perigoso)
    r = adm.get(AUD, params={"acao": "ver_documento_inteiro"})
    assert r.headers["content-type"].startswith("application/json") and r.json()["itens"][0]["motivo"] == perigoso


# ------------------------------------------------------------------------------------------------ D16-7: leitura deixa rastro

def test_d16_7_cada_lista_grava_ver_auditoria_antes_de_devolver(m, adm):
    assert adm.get(AUD, params={"acao": "entrou"}).status_code == 200
    linhas = m.auditoria("ver_auditoria")
    assert len(linhas) == 1
    assert (linhas[0]["equipe_id"], linhas[0]["papel"], linhas[0]["alvo_tipo"], linhas[0]["alvo_id"], linhas[0]["motivo"]) == (adm.membro_id, "admin", None, None, None)
    adm.get(AUD)
    assert len(m.auditoria("ver_auditoria")) == 2
    assert registro.conferir_auditoria(m.banco) is None  # a linha nova entrou na cadeia certa


def test_d16_7_falha_da_gravacao_da_lista_vira_500_sem_dado_e_sem_linha(m, aud, monkeypatch):
    inserir(m, "buscar_cliente", papel="sistema", motivo="MOTIVO-QUE-NAO-PODE-SAIR")

    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")

    monkeypatch.setattr(aud, "auditar_em", quebra)
    r = m.http("admin", "admin", quieto=True).get(AUD)
    assert r.status_code == 500 and "itens" not in r.text and "MOTIVO-QUE-NAO-PODE-SAIR" not in r.text
    assert m.auditoria("ver_auditoria") == []


def test_d16_7_falha_da_gravacao_da_conferencia_vira_500_sem_resultado(m, aud, monkeypatch):
    inserir(m, "buscar_cliente", papel="sistema")

    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")

    monkeypatch.setattr(aud, "auditar_em", quebra)
    r = m.http("admin", "admin", quieto=True).post(CAD, json={})
    assert r.status_code == 500 and "situacao" not in r.text and "carimbo" not in r.text
    assert m.auditoria("conferiu_cadeia") == []
    monkeypatch.undo()
    assert m.http("admin", "admin").post(CAD, json={}).status_code == 200  # a trava da conferencia foi solta no erro


def test_d16_7_pagina_de_erro_nao_audita(m, adm):
    assert adm.get(AUD, params={"acao": "nao_existe"}).status_code == 422
    assert m.auditoria("ver_auditoria") == []


# ------------------------------------------------------------------------------------------------ limites por pessoa

def test_limites_declarados_conforme_o_plano():
    assert limites.LIMITES_AUDITORIA == {"ver_auditoria": (120, 10 * 60), "conferir_cadeia_auditoria": (6, 60 * 60)}
    assert max(j for _, j in limites.LIMITES_AUDITORIA.values()) < limites.RETENCAO_SEGUNDOS  # a limpeza não apaga uso ainda dentro da janela


def test_lista_acima_do_limite_leva_429_auditado(m, adm, monkeypatch):
    monkeypatch.setitem(limites.LIMITES_AUDITORIA, "ver_auditoria", (2, 600))
    assert [adm.get(AUD).status_code for _ in range(2)] == [200, 200]
    r = adm.get(AUD)
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "limite_excedido" and "itens" not in r.text
    assert [l["motivo"] for l in m.auditoria("limite_excedido")] == ["ver_auditoria"]
    assert len(m.auditoria("ver_auditoria")) == 2  # a recusada nao le nada nem audita leitura


# ------------------------------------------------------------------------------------------------ D16-6: cadeia

def test_d16_6_cadeia_integra_com_carimbo_e_grava_conferiu_cadeia(m, adm):
    ids = [inserir(m, "buscar_cliente", quando=f"2026-12-0{i + 1} 10:00:00", papel="sistema") for i in range(5)]
    r = adm.post(CAD, json={})
    assert r.status_code == 200, r.text
    corpo = r.json()
    ultimo_hash = m.banco.um("SELECT hash FROM auditoria WHERE id = ?", ids[-1])["hash"]
    assert corpo == {"situacao": "integra", "linhasConferidas": 5, "primeiraLinha": ids[0],
                     "ultimaLinha": {"id": ids[-1], "quando": "2026-12-05T10:00:00Z"}, "carimbo": f"{ids[-1]}-{ultimo_hash[:16]}"}
    assert ultimo_hash not in r.text and not PROIBIDAS & set(chaves_do_json(corpo))
    linha = m.auditoria("conferiu_cadeia")
    assert len(linha) == 1 and (linha[0]["equipe_id"], linha[0]["papel"], linha[0]["alvo_id"], linha[0]["motivo"]) == (adm.membro_id, "admin", None, None)
    assert linha[0]["id"] > ids[-1]  # gravada DEPOIS da conferencia: o carimbo e da ultima linha de antes dela
    assert registro.conferir_auditoria(m.banco) is None


def test_d16_6_cadeia_vazia_e_integra_sem_carimbo(m, adm):
    assert adm.post(CAD, json={}).json() == {"situacao": "integra", "linhasConferidas": 0, "primeiraLinha": None, "ultimaLinha": None}


def test_d16_6_corpo_com_campo_extra_leva_422(m, adm):
    assert adm.post(CAD, json={"x": 1}).status_code == 422 and m.auditoria("conferiu_cadeia") == []


def test_d16_6_linha_alterada_quebra_na_linha_certa(m, adm):
    ids = [inserir(m, "buscar_cliente", papel="sistema", motivo=f"m{i}") for i in range(6)]
    tirar_gatilho(m, "auditoria_sem_edicao")
    m.banco.executar("UPDATE auditoria SET motivo = 'adulterado' WHERE id = ?", ids[2])
    corpo = adm.post(CAD, json={}).json()
    assert corpo["situacao"] == "quebrada" and corpo["quebradaNaLinha"] == ids[2] and "carimbo" not in corpo
    assert corpo["linhasConferidas"] == 2 and corpo["primeiraLinha"] == ids[0] and corpo["ultimaLinha"]["id"] == ids[1]
    assert registro.conferir_auditoria(m.banco) == ids[2]  # o mesmo resultado de antes para quem ja usava a funcao
    assert len(m.auditoria("conferiu_cadeia")) == 1  # conferir tambem deixa rastro quando acha problema


def test_d16_6_linha_do_meio_apagada_quebra_na_seguinte(m, adm):
    ids = [inserir(m, "buscar_cliente", papel="sistema", motivo=f"m{i}") for i in range(6)]
    tirar_gatilho(m, "auditoria_sem_exclusao")
    m.banco.executar("DELETE FROM auditoria WHERE id = ?", ids[2])
    corpo = adm.post(CAD, json={}).json()
    assert corpo["situacao"] == "quebrada" and corpo["quebradaNaLinha"] == ids[3]
    assert registro.conferir_auditoria(m.banco) == ids[3]


def test_d16_6_orcamento_de_tempo_esgotado_devolve_incompleta_com_a_ultima_linha(m, adm, aud, monkeypatch):
    ids = [inserir(m, "buscar_cliente", papel="sistema") for _ in range(7)]
    monkeypatch.setattr(aud, "LOTE", 2)
    monkeypatch.setattr(aud, "ORCAMENTO_SEGUNDOS", 0.0)
    corpo = adm.post(CAD, json={}).json()
    assert corpo == {"situacao": "incompleta", "linhasConferidas": 2, "primeiraLinha": ids[0],
                     "ultimaLinha": {"id": ids[1], "quando": "2026-12-08T12:00:00Z"}}
    assert len(m.auditoria("conferiu_cadeia")) == 1


def test_d16_6_orcamento_esgotado_exatamente_no_fim_nao_vira_incompleta(m, adm, aud, monkeypatch):
    for _ in range(2):
        inserir(m, "buscar_cliente", papel="sistema")
    monkeypatch.setattr(aud, "LOTE", 2)
    monkeypatch.setattr(aud, "ORCAMENTO_SEGUNDOS", 0.0)
    corpo = adm.post(CAD, json={}).json()
    assert corpo["situacao"] == "integra" and corpo["linhasConferidas"] == 2 and "carimbo" in corpo  # o primeiro lote ja foi o ultimo


def test_d16_6_cinquenta_mil_linhas_em_lotes_sem_fetchall(m, aud, adm, monkeypatch):
    inserir_muitas(m, 50_000)
    tamanhos: list[int] = []
    original = registro._ler_lote

    def espia(*a, **k):
        r = original(*a, **k)
        tamanhos.append(len(r))
        return r

    def proibido(*a, **k):
        raise AssertionError("fetchall inteiro da auditoria")

    monkeypatch.setattr(registro, "_ler_lote", espia)
    monkeypatch.setattr(Banco, "todos", proibido)
    corpo = aud.conferir_cadeia(m.banco, ator_de(adm), ip=None)
    assert corpo["situacao"] == "integra" and corpo["linhasConferidas"] == 50_000
    assert max(tamanhos) <= 5000 and sum(tamanhos) == 50_000 and len(tamanhos) >= 10, tamanhos
    tamanhos.clear()
    assert registro.conferir_auditoria(m.banco) is None  # a funcao antiga usa o mesmo gerador em lotes
    assert max(tamanhos) <= 5000 and len(tamanhos) >= 10


def test_d16_6_constantes_do_plano(aud):
    assert aud.LOTE == 5000 and aud.ORCAMENTO_SEGUNDOS == 20.0
    assert registro.LOTE_DA_CADEIA == 5000


def test_d16_6_segunda_conferencia_ao_mesmo_tempo_leva_409_e_nao_gasta_limite(m, adm, aud):
    assert aud._trava_da_conferencia.acquire(blocking=False)
    try:
        r = adm.post(CAD, json={})
    finally:
        aud._trava_da_conferencia.release()
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "conferencia_em_andamento"
    assert m.auditoria("conferiu_cadeia") == [] and m.banco.um("SELECT COUNT(*) AS n FROM equipe_uso")["n"] == 0
    assert adm.post(CAD, json={}).status_code == 200  # solta depois


def test_d16_6_seis_por_hora_e_a_setima_leva_429(m, adm):
    assert [adm.post(CAD, json={}).status_code for _ in range(6)] == [200] * 6
    r = adm.post(CAD, json={})
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "limite_excedido" and "situacao" not in r.text
    assert len(m.auditoria("conferiu_cadeia")) == 6 and [l["motivo"] for l in m.auditoria("limite_excedido")] == ["conferir_cadeia_auditoria"]


def test_d16_6_conferir_auditoria_antiga_mantem_assinatura_e_retorno(m):
    import inspect

    assert list(inspect.signature(registro.conferir_auditoria).parameters) == ["banco"]
    assert registro.conferir_auditoria(m.banco) is None  # vazia
    i = inserir(m, "buscar_cliente", papel="sistema")
    j = inserir(m, "buscar_cliente", papel="sistema")
    assert registro.conferir_auditoria(m.banco) is None
    tirar_gatilho(m, "auditoria_sem_edicao")
    m.banco.executar("UPDATE auditoria SET hash_anterior = 'x' WHERE id = ?", j)
    assert registro.conferir_auditoria(m.banco) == j and i < j
