"""PLAN-012 C3: API Clientes da equipe (`/equipe/v1/clientes/...`): busca exata, ficha por papel e área (DTO por lista permitida),
documento inteiro, encerrar sessões, auditoria de leitura (Q-04), de 403 e de 429 (Q-14) e limites (Q-05). Dados fictícios."""
from __future__ import annotations

import json
import logging
import re

import pytest

from app.asaas.client import AsaasError
from app.equipe import limites
from app.servicos import clientes_equipe

from .helpers_plan012 import CELULAS, P, novo_mundo, semear_cliente

BASE = {"conta", "plano", "plugin", "aparelhos", "historico", "acoes"}
FINANCEIRO = BASE | {"assinatura", "notaFiscal", "faturas", "faturasErro"}
ADMIN_ADMIN = FINANCEIRO | {"pluginUso"}
# PLAN-014 C3 (MD-2): o Suporte recebe `quitacao` (e `conta` sem `documento`, conferido nos testes de `conta` abaixo).
SUPORTE = BASE | {"quitacao"}
CHAVES = {("suporte", "suporte"): SUPORTE, ("financeiro", "suporte"): FINANCEIRO, ("admin", "suporte"): FINANCEIRO,
          ("admin", "admin"): ADMIN_ADMIN}
NEGADAS = [("suporte", "admin"), ("financeiro", "admin")]


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def ana(m):
    return semear_cliente(m, "ana", email="ana@exemplo.com.br")


# ------------------------------------------------------------------------------------------------ busca

def busca(http, termo):
    return http.post(f"{P}/clientes/busca", json={"termo": termo})


@pytest.mark.parametrize("termo", ["ana@exemplo.com.br", "  ANA@Exemplo.COM.br  "])
def test_busca_por_email_completo_normalizado(m, ana, termo):
    r = busca(m.http("suporte", "suporte"), termo)
    assert r.status_code == 200 and r.json() == {"cliente": {"id": ana["id"], "nome": "Ana Exemplo"}}


def test_busca_por_id_uuid4_exato_com_maiusculas(m, ana):
    r = busca(m.http("suporte", "suporte"), ana["id"].upper())
    assert r.json() == {"cliente": {"id": ana["id"], "nome": "Ana Exemplo"}}


@pytest.mark.parametrize("termo", ["ana", "ana@exemplo", "ana@exemplo.com", "@exemplo.com.br", "%", "%@exemplo.com.br", "a_a@exemplo.com.br",
                                   "ana@exemplo.com.br' OR '1'='1", "Ana Exemplo", "cli_abc123", "", "ana@@exemplo.com.br", "a b@exemplo.com.br"])
def test_busca_nunca_acha_por_parte_curinga_ou_nome(m, ana, termo):
    r = busca(m.http("suporte", "suporte"), termo)
    assert r.status_code == 200 and r.json() == {"cliente": None}


def test_busca_prefixo_do_id_nao_acha(m, ana):
    assert busca(m.http("suporte", "suporte"), ana["id"][:20]).json() == {"cliente": None}
    assert busca(m.http("suporte", "suporte"), ana["id"].replace("-", "")).json() == {"cliente": None}


def test_busca_resposta_igual_para_inexistente_e_formato_invalido(m, ana):
    h = m.http("suporte", "suporte")
    rs = [busca(h, t) for t in ("ninguem@exemplo.com.br", "xx", "00000000-0000-4000-8000-000000000000")]
    assert {r.status_code for r in rs} == {200} and len({r.text for r in rs}) == 1


def test_busca_termo_acima_de_254_e_422(m):
    r = busca(m.http("suporte", "suporte"), "a" * 250 + "@x.br")
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "termo_invalido"
    assert busca(m.http("suporte", "suporte"), "a" * 5000).status_code == 422


def test_busca_corpo_com_campo_extra_e_422(m):
    assert m.http("suporte", "suporte").post(f"{P}/clientes/busca", json={"termo": "x", "admin": True}).status_code == 422


def test_busca_get_com_termo_na_url_nao_existe(m, ana):
    assert m.http("suporte", "suporte").get(f"{P}/clientes/busca", params={"termo": ana["email"]}).status_code in (404, 405, 422)


def test_busca_audita_com_alvo_e_sem_o_texto_digitado(m, ana, caplog):
    caplog.set_level(logging.DEBUG)
    h = m.http("suporte", "suporte")
    busca(h, "  ANA@exemplo.com.br "), busca(h, "ninguem@exemplo.com.br")
    achou, nao = m.auditoria("buscar_cliente", h.membro_id)
    assert (achou["alvo_tipo"], achou["alvo_id"], achou["motivo"], achou["papel"]) == ("conta", ana["id"], None, "suporte")
    assert nao["alvo_id"] is None
    tudo = json.dumps(m.auditoria(), default=str).lower()
    assert "ninguem" not in tudo and "ana@" not in tudo
    assert "ninguem@exemplo" not in caplog.text and "ana@exemplo" not in caplog.text.lower()


def test_busca_falha_da_auditoria_vira_500_sem_dado(m, ana, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")
    monkeypatch.setattr(clientes_equipe, "auditar_em", quebra)
    h = m.http("suporte", "suporte", quieto=True)
    r = busca(h, ana["email"])
    assert r.status_code == 500 and ana["id"] not in r.text


# ------------------------------------------------------------------------------------------------ ficha

def ficha(http, cid):
    return http.get(f"{P}/clientes/{cid}")


@pytest.mark.parametrize("papel,area", sorted(CHAVES))
def test_ficha_tem_exatamente_as_chaves_do_papel_e_da_area(m, ana, papel, area):
    r = ficha(m.http(papel, area), ana["id"])
    assert r.status_code == 200, r.text
    assert set(r.json()) == CHAVES[(papel, area)]  # ausência de chave, não valor vazio


@pytest.mark.parametrize("papel,area", sorted(CHAVES))
def test_ficha_nunca_traz_dado_proibido(m, ana, papel, area):
    texto = ficha(m.http(papel, area), ana["id"]).text
    for proibido in ("SENHA-HASH", "senha_hash", "DETALHE-BRUTO", "TEXTO-CRU-DO-ASAAS", "asaas.example", "34191.79001", "PIXTX", "m-secreto",
                     "12345678900", "123.456.789-00", "token_hash", "th-ana", "sid-ana", "suspensa_motivo", "cus_ana", "sub_ana"):
        assert proibido not in texto, proibido


def test_ficha_conta_e_documento_mascarado(m, ana):
    # PLAN-014 C3 (MD-2): a máscara é conferida na visão do Financeiro (mesmos valores); o Suporte não recebe `documento`.
    d = ficha(m.http("financeiro", "suporte"), ana["id"]).json()
    assert d["conta"] == {"id": ana["id"], "nome": "Ana Exemplo", "email": "ana@exemplo.com.br", "criadoEm": "2026-03-12T10:05:00Z",
                          "ultimoAcesso": "2027-01-15T08:00:00Z", "situacao": "ativa", "suspensaEm": None,
                          "documento": {"tipo": "CPF", "mascarado": "***.456.***-**"}}
    assert d["plano"] == {"id": "prata", "nome": "Prata"}
    assert "documento" not in ficha(m.http("suporte", "suporte"), ana["id"]).json()["conta"]


def test_documento_cnpj_mascarado_e_ausente_e_tamanho_estranho(m):
    cnpj = semear_cliente(m, "emp", doc="12345678000100", nome="Emp")
    sem = semear_cliente(m, "sem", doc=None, nome="Sem")
    estranho = semear_cliente(m, "est", doc="123", nome="Est")
    h = m.http("financeiro", "suporte")  # PLAN-014 C3 (MD-2): era a visão do Suporte; os valores esperados não mudam
    assert ficha(h, cnpj["id"]).json()["conta"]["documento"] == {"tipo": "CNPJ", "mascarado": "**.345.***/0001-**"}
    d = ficha(h, sem["id"]).json()
    assert d["conta"]["documento"] is None and d["plano"] is None
    assert ficha(h, estranho["id"]).json()["conta"]["documento"]["mascarado"] == "***"
    assert all("documento" not in ficha(m.http("suporte", "suporte"), c["id"]).json()["conta"] for c in (cnpj, sem, estranho))


def test_ficha_instantes_iso_e_datas_puras(m, ana):
    d = ficha(m.http("financeiro", "suporte"), ana["id"]).json()
    iso = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
    assert iso.match(d["conta"]["criadoEm"]) and iso.match(d["plugin"]["ultimaConexao"])
    assert all(iso.match(a["ultimoUso"]) for a in d["aparelhos"]) and all(iso.match(h["quando"]) for h in d["historico"])
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", d["assinatura"]["proximaCobranca"])


def test_ficha_plugin_so_com_resumo_para_suporte_sem_contagem_por_ia(m, ana):
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert set(d["plugin"]) == {"ativo", "baixou", "conectou", "ultimaConexao", "ias"}
    assert d["plugin"]["baixou"] is True and sorted(d["plugin"]["ias"]) == ["chatgpt", "claude"] and d["plugin"]["ativo"] is True
    assert "perguntas" not in json.dumps(d) and "pluginUso" not in d


def test_ficha_plugin_uso_so_para_admin_na_area_admin(m, ana):
    d = ficha(m.http("admin", "admin"), ana["id"]).json()
    assert d["pluginUso"] == {"perguntas": 14, "diasEntrePrimeiraEUltima": 17.0}
    for papel, area in (("financeiro", "suporte"), ("admin", "suporte")):
        assert "pluginUso" not in ficha(m.http(papel, area), ana["id"]).json()


def test_ficha_assinatura_notafiscal_e_faturas_por_lista_permitida(m, ana):
    d = ficha(m.http("financeiro", "suporte"), ana["id"]).json()
    assert set(d["assinatura"]) == {"plano", "valorCentavos", "periodicidade", "forma", "finalCartao", "statusAcesso", "temAcesso",
                                    "criadaEm", "primeiraPagaEm", "proximaCobranca", "canceladaEm", "acessoAte", "reembolsoEm"}
    assert d["assinatura"]["valorCentavos"] == 5990 and d["assinatura"]["plano"] == {"id": "prata", "nome": "Prata"}
    assert d["notaFiscal"] == {"nome": "Ana Exemplo", "documento": {"tipo": "CPF", "mascarado": "***.456.***-**"}}
    assert d["faturasErro"] is None and len(d["faturas"]) == 4
    assert all(set(f) == {"vencimento", "pagoEm", "valorCentavos", "forma", "situacao"} for f in d["faturas"])
    assert [f["vencimento"] for f in d["faturas"]] == sorted((f["vencimento"] for f in d["faturas"]), reverse=True)
    por = {f["vencimento"]: f for f in d["faturas"]}
    assert por["2026-11-05"] == {"vencimento": "2026-11-05", "pagoEm": "2026-11-05", "valorCentavos": 5990, "forma": "pix", "situacao": "paga"}
    assert por["2026-12-05"]["situacao"] == "pendente" and por["2026-12-05"]["forma"] == "boleto"
    assert por["2026-10-05"]["situacao"] == "atrasada" and por["2026-10-05"]["forma"] == "cartao"
    assert por["2026-09-05"]["situacao"] == "estornada" and por["2026-09-05"]["valorCentavos"] == 1990


def test_ficha_suporte_nao_chama_o_asaas(m, ana):
    # PLAN-014 C3 (MD-2, Q-03 a): mudança de comportamento por decisão do dono: o Suporte passa a chamar o Asaas 1 vez (só a lista de
    # faturas sem valor nem forma, em `quitacao`); o Financeiro continua chamando 1 vez.
    ficha(m.http("suporte", "suporte"), ana["id"])
    assert m.asaas.chamadas == 1
    ficha(m.http("financeiro", "suporte"), ana["id"])
    assert m.asaas.chamadas == 2


def test_asaas_fora_so_derruba_o_bloco_de_faturas(m, ana):
    m.asaas.falha = AsaasError(503, [{"code": "asaas_indisponivel", "description": "SEGREDO-DO-ASAAS"}], ambiguo=False)
    r = ficha(m.http("financeiro", "suporte"), ana["id"])
    d = r.json()
    assert r.status_code == 200 and d["faturas"] is None and d["faturasErro"] == "asaas_indisponivel"
    assert set(d) == FINANCEIRO and d["assinatura"]["valorCentavos"] == 5990 and "SEGREDO" not in r.text


def test_asaas_com_lixo_nao_vaza_nem_quebra(m, ana):
    m.asaas.cobrancas = [{"id": "p", "status": "PENDING", "value": "abc", "dueDate": "ontem", "billingType": "PIX", "extra": "X"},
                         {"id": "q", "status": "ESTRANHO", "value": 1.0, "dueDate": "2026-01-01", "billingType": "PIX"},
                         {"id": "r", "status": "RECEIVED", "value": 10.1, "dueDate": "2026-02-02", "paymentDate": "2026-02-03", "billingType": "XYZ"},
                         "nao-e-dict", None]
    d = ficha(m.http("financeiro", "suporte"), ana["id"]).json()
    assert d["faturas"] == [{"vencimento": "2026-02-02", "pagoEm": "2026-02-03", "valorCentavos": 1010, "forma": "outra", "situacao": "paga"}]


def test_ficha_sem_assinatura(m):
    c = semear_cliente(m, "sem", doc="12345678900", plano=None, nome="Sem")
    d = ficha(m.http("financeiro", "suporte"), c["id"]).json()
    assert d["assinatura"] is None and d["faturas"] == [] and d["faturasErro"] is None and m.asaas.chamadas == 0
    assert d["notaFiscal"] == {"nome": "Sem", "documento": {"tipo": "CPF", "mascarado": "***.456.***-**"}}


def test_ficha_aparelhos_sem_ip_e_so_sessoes_vivas(m, ana):
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert [set(a) for a in d["aparelhos"]] == [{"nome", "ultimoUso"}] * 2
    assert [a["nome"] for a in d["aparelhos"]] == ["Chrome no Windows", "Chrome no Android"]


def test_ficha_historico_ultimos_20_com_rotulos_do_servidor(m, ana):
    for i in range(25):
        m.banco.executar("INSERT INTO historico_conta (usuario_id, quando, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?,?)",
                         ana["id"], f"2026-06-{i + 1:02d} 10:00:00", "cliente", ana["id"], "trocou_nome", '{"x": "DETALHE-BRUTO"}')
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert len(d["historico"]) == 20 and all(set(h) == {"quando", "texto", "categoria"} for h in d["historico"])
    assert d["historico"][0]["quando"] == "2026-06-25T10:00:00Z" and "nome" in d["historico"][0]["texto"].lower()
    assert {h["categoria"] for h in d["historico"]} <= {"normal", "atencao", "alerta", "mudanca"}


def test_historico_acao_desconhecida_vira_texto_generico(m, ana):
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    textos = [h["texto"] for h in d["historico"]]
    assert "Evento da conta" in textos and "acao_que_nao_existe" not in json.dumps(d)


@pytest.mark.parametrize("papel,area,esperado", [
    ("suporte", "suporte", [{"id": "encerrar_sessoes_cliente", "reauth": True, "motivo": True}]),
    ("financeiro", "suporte", [{"id": "encerrar_sessoes_cliente", "reauth": True, "motivo": True}]),
    ("admin", "suporte", [{"id": "encerrar_sessoes_cliente", "reauth": True, "motivo": True}]),
    ("admin", "admin", [{"id": "encerrar_sessoes_cliente", "reauth": True, "motivo": True},
                        {"id": "ver_documento_inteiro", "reauth": True, "motivo": True},
                        {"id": "suspender_reativar_apagar", "reauth": True, "motivo": True}]),
])
def test_acoes_sao_as_deste_papel_nesta_area(m, ana, papel, area, esperado):
    assert ficha(m.http(papel, area), ana["id"]).json()["acoes"] == esperado


def test_ficha_conta_suspensa(m):
    c = semear_cliente(m, "sus", situacao="suspensa", nome="Sus")
    m.banco.executar("UPDATE usuarios SET suspensa_em = '2026-05-01 12:00:00', suspensa_motivo = 'MOTIVO-INTERNO' WHERE id = ?", c["id"])
    r = ficha(m.http("suporte", "suporte"), c["id"])
    assert r.json()["conta"]["situacao"] == "suspensa" and r.json()["conta"]["suspensaEm"] == "2026-05-01T12:00:00Z"
    assert "MOTIVO-INTERNO" not in r.text and r.json()["plugin"]["ativo"] is False


def test_ficha_inexistente_404_e_formato_invalido_422(m):
    h = m.http("suporte", "suporte")
    r = ficha(h, "00000000-0000-4000-8000-000000000000")
    assert r.status_code == 404 and r.json()["detail"]["codigo"] == "cliente_inexistente"
    assert ficha(h, "cli_abc123").status_code == 422 and ficha(h, "x" * 40).status_code == 422
    assert m.auditoria("ver_ficha") == []  # nada foi lido, nada é auditado


def test_ficha_audita_ver_ficha_antes_de_devolver(m, ana):
    h = m.http("financeiro", "suporte")
    ficha(h, ana["id"])
    (linha,) = m.auditoria("ver_ficha", h.membro_id)
    assert (linha["alvo_tipo"], linha["alvo_id"], linha["motivo"], linha["papel"]) == ("conta", ana["id"], None, "financeiro")
    from app.servicos import registro
    assert registro.conferir_auditoria(m.banco) is None


def test_ficha_falha_da_auditoria_nao_devolve_dado(m, ana, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")
    monkeypatch.setattr(clientes_equipe, "auditar_em", quebra)
    h = m.http("financeiro", "suporte", quieto=True)
    r = ficha(h, ana["id"])
    assert r.status_code == 500 and "Ana" not in r.text and "ana@" not in r.text


def test_ficha_limite_120_em_10_min_com_429_auditado_e_deduplicado(m, ana):
    h = m.http("suporte", "suporte")
    for _ in range(120):
        limites.consumir(m.banco, h.membro_id, "ver_ficha")
    r1, r2 = ficha(h, ana["id"]), ficha(h, ana["id"])
    assert r1.status_code == r2.status_code == 429 and r1.json()["detail"]["codigo"] == "limite_excedido"
    linhas = m.auditoria("limite_excedido", h.membro_id)
    assert len(linhas) == 1 and linhas[0]["motivo"] == "ver_ficha" and "ana" not in json.dumps(linhas).lower()
    assert m.auditoria("ver_ficha") == []


def test_busca_limite_60_com_429_auditado(m, ana):
    h = m.http("suporte", "suporte")
    for _ in range(60):
        limites.consumir(m.banco, h.membro_id, "buscar_cliente")
    r = busca(h, ana["email"])
    assert r.status_code == 429 and len(m.auditoria("limite_excedido", h.membro_id)) == 1
    assert m.auditoria("buscar_cliente") == []


# ------------------------------------------------------------------------------------------------ documento

def documento(http, cid, motivo="Pedido do titular por telefone"):
    return http.post(f"{P}/clientes/{cid}/documento", json={"motivo": motivo})


def test_documento_inteiro_admin_na_area_admin_com_reauth(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    r = documento(h, ana["id"])
    assert r.status_code == 200 and set(r.json()) == {"tipo", "documento", "validoAte"}
    assert r.json()["tipo"] == "CPF" and r.json()["documento"] == "123.456.789-00"
    assert r.headers["cache-control"] == "no-store"
    (linha,) = m.auditoria("ver_documento_inteiro", h.membro_id)
    assert linha["motivo"] == "Pedido do titular por telefone" and linha["alvo_id"] == ana["id"]


def test_documento_cnpj_formatado(m):
    c = semear_cliente(m, "emp", doc="12345678000100", nome="Emp")
    h = m.http("admin", "admin")
    m.reautenticar(h)
    assert documento(h, c["id"]).json()["documento"] == "12.345.678/0001-00"


def test_documento_valido_ate_60_segundos(m, ana):
    import time
    from datetime import datetime, timezone
    h = m.http("admin", "admin")
    m.reautenticar(h)
    antes = time.time()
    v = documento(h, ana["id"]).json()["validoAte"]
    t = datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    assert antes + 58 <= t <= time.time() + 61


def test_documento_nunca_vai_na_ficha_nem_na_busca(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    assert "123.456.789-00" not in ficha(h, ana["id"]).text and "12345678900" not in ficha(h, ana["id"]).text
    assert "12345678900" not in busca(h, ana["email"]).text


def test_documento_sem_reautenticacao_403(m, ana):
    r = documento(m.http("admin", "admin"), ana["id"])
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar" and "123" not in r.text
    assert m.auditoria("ver_documento_inteiro") == []


@pytest.mark.parametrize("motivo", ["", "ab", "  a  ", "x" * 301, " ".join(["palavra"] * 60)])
def test_documento_motivo_fora_de_3_a_300_depois_de_normalizar(m, ana, motivo):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    r = documento(h, ana["id"], motivo)
    assert r.status_code == 422 and "123.456" not in r.text and m.auditoria("ver_documento_inteiro") == []


def test_documento_motivo_com_espacos_repetidos_conta_normalizado(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    assert documento(h, ana["id"], "ok" + " " * 50 + "ok").status_code == 200
    assert m.auditoria("ver_documento_inteiro")[0]["motivo"] == "ok ok"


def test_documento_falha_da_auditoria_e_500_sem_documento(m, ana, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")
    monkeypatch.setattr(clientes_equipe, "auditar_em", quebra)
    h = m.http("admin", "admin", quieto=True)
    m.reautenticar(h)
    r = documento(h, ana["id"])
    assert r.status_code == 500 and "123.456" not in r.text and "12345678900" not in r.text


def test_documento_auditado_antes_de_devolver_na_mesma_conferencia_de_cadeia(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    documento(h, ana["id"])
    from app.servicos import registro
    assert len(m.auditoria("ver_documento_inteiro")) == 1 and registro.conferir_auditoria(m.banco) is None


def test_documento_limite_10_por_hora_o_11o_leva_429_auditado(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    assert [documento(h, ana["id"]).status_code for _ in range(10)] == [200] * 10
    r = documento(h, ana["id"])
    assert r.status_code == 429 and "123.456" not in r.text
    assert len(m.auditoria("ver_documento_inteiro")) == 10 and len(m.auditoria("limite_excedido", h.membro_id)) == 1


def test_documento_cliente_sem_documento_404(m):
    c = semear_cliente(m, "sem", doc=None, nome="Sem")
    h = m.http("admin", "admin")
    m.reautenticar(h)
    r = documento(h, c["id"])
    assert r.status_code == 404 and r.json()["detail"]["codigo"] == "documento_inexistente" and m.auditoria("ver_documento_inteiro") == []
    assert documento(h, "00000000-0000-4000-8000-000000000000").json()["detail"]["codigo"] == "cliente_inexistente"


def test_documento_extra_no_corpo_422(m, ana):
    h = m.http("admin", "admin")
    m.reautenticar(h)
    assert h.post(f"{P}/clientes/{ana['id']}/documento", json={"motivo": "motivo valido", "id": "x"}).status_code == 422


# ------------------------------------------------------------------------------------------------ encerrar sessões

def encerrar(http, cid, motivo="Cliente perdeu o celular"):
    return http.post(f"{P}/clientes/{cid}/sessoes/encerrar", json={"motivo": motivo})


def test_encerrar_sessoes_conta_idempotencia_auditoria_historico_e_email(m, ana):
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15): encerrar sessões passou a pedir confirmação (o helper a manda no corpo)
    r = encerrar(h, ana["id"])
    assert r.status_code == 200 and r.json() == {"encerradas": 2}
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 0
    r2 = encerrar(h, ana["id"])
    assert r2.status_code == 200 and r2.json() == {"encerradas": 0}
    a = m.auditoria("equipe_encerrou_sessoes", h.membro_id)
    assert len(a) == 2 and a[0]["motivo"] == "Cliente perdeu o celular" and a[0]["alvo_id"] == ana["id"]
    hist = m.banco.todos("SELECT * FROM historico_conta WHERE acao = 'equipe_encerrou_sessoes'")
    assert len(hist) == 1 and hist[0]["ator_tipo"] == "equipe" and "perdeu" not in (hist[0]["detalhe"] or "")
    fila = m.banco.todos("SELECT destino, assunto, mensagem FROM emails_saida")
    assert len(fila) == 1 and fila[0]["destino"] == ana["email"] and b"perdeu o celular" not in fila[0]["mensagem"]


@pytest.mark.parametrize("motivo", ["", "ab", "x" * 301])
def test_encerrar_motivo_invalido_nao_mexe_em_nada(m, ana, motivo):
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15): com confirmação no corpo; o motivo inválido ainda leva 422 antes de gastar o código
    r = encerrar(h, ana["id"], motivo)
    assert r.status_code == 422
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 3 and m.auditoria() == []


def test_encerrar_inexistente_404_e_so_a_conta_alvo(m, ana):
    outra = semear_cliente(m, "bia", nome="Bia")
    h = m.http("suporte", "suporte")
    m.reautenticar(h)  # PLAN-014 C6 (D-15)
    assert encerrar(h, "00000000-0000-4000-8000-000000000000").status_code == 404
    encerrar(h, ana["id"])
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", outra["id"])["n"] == 3


def test_encerrar_falha_da_auditoria_desfaz_a_exclusao(m, ana, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")
    monkeypatch.setattr(clientes_equipe, "auditar_em", quebra)
    h = m.http("suporte", "suporte", quieto=True)
    m.reautenticar(h)  # PLAN-014 C6 (D-15)
    assert encerrar(h, ana["id"]).status_code == 500
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 3
    assert m.banco.todos("SELECT 1 FROM emails_saida") == []


# ------------------------------------------------------------------------------------------------ 403 auditado (Q-14)

def test_403_gera_acesso_negado_sem_dado_do_cliente_e_deduplica_por_minuto(m, ana):
    h = m.http("financeiro", "suporte")
    for _ in range(3):
        assert documento(h, ana["id"]).status_code == 403
    linhas = m.auditoria("acesso_negado", h.membro_id)
    assert len(linhas) == 1
    l = linhas[0]
    assert l["motivo"] == "ver_documento_inteiro:area_recusada" and l["alvo_id"] == ana["id"] and l["papel"] == "financeiro"
    assert "ana" not in json.dumps(l).lower().replace("ana_", "").replace(ana["id"], "")
    h2 = m.http("suporte", "admin", novo=True)
    assert busca(h2, "ninguem@exemplo.com.br").status_code == 403
    assert m.auditoria("acesso_negado", h2.membro_id)[0]["motivo"] == "buscar_cliente:papel"
    assert len(m.auditoria("acesso_negado")) == 2


def test_403_com_id_de_formato_invalido_nao_grava_o_id(m):
    h = m.http("suporte", "suporte")
    assert h.post(f"{P}/clientes/<script>/documento", json={"motivo": "motivo valido"}).status_code == 403
    (l,) = m.auditoria("acesso_negado")
    assert l["alvo_id"] is None and "script" not in json.dumps(l)


def test_403_dedupe_so_vale_dentro_do_minuto(m, ana):
    h = m.http("financeiro", "suporte")
    documento(h, ana["id"])
    m.banco.executar("DROP TRIGGER auditoria_sem_edicao")
    m.banco.executar("UPDATE auditoria SET quando = datetime('now', '-2 minutes') WHERE acao = 'acesso_negado'")
    documento(h, ana["id"])
    assert len(m.auditoria("acesso_negado")) == 2


def test_401_sem_sessao_nao_audita(m, ana):
    from fastapi.testclient import TestClient
    from .helpers_plan012 import ORIGEM
    c = TestClient(m.app, headers={"Origin": ORIGEM["suporte"]})
    assert c.get(f"{P}/clientes/{ana['id']}").status_code == 401 and m.auditoria() == []


# ------------------------------------------------------------------------------------------------ matriz rota x papel x área

def _chama(m, rota, http, ana):
    if rota == "busca":
        return busca(http, ana["email"])
    if rota == "ficha":
        return ficha(http, ana["id"])
    if rota == "documento":
        return documento(http, ana["id"])
    return encerrar(http, ana["id"])


ESPERADO = {
    "busca": {("suporte", "suporte"): 200, ("financeiro", "suporte"): 200, ("admin", "suporte"): 200, ("admin", "admin"): 200,
              ("suporte", "admin"): (403, "papel"), ("financeiro", "admin"): (403, "papel")},
    "documento": {("suporte", "suporte"): (403, "area_recusada"), ("financeiro", "suporte"): (403, "area_recusada"),
                  ("admin", "suporte"): (403, "area_recusada"), ("admin", "admin"): 200,
                  ("suporte", "admin"): (403, "papel"), ("financeiro", "admin"): (403, "papel")},
}
ESPERADO["ficha"] = ESPERADO["encerrar"] = ESPERADO["busca"]


@pytest.mark.parametrize("rota", ["busca", "ficha", "documento", "encerrar"])
@pytest.mark.parametrize("papel,area", CELULAS)
def test_matriz_status_exato_por_rota_papel_e_area(m, ana, rota, papel, area):
    h = m.http(papel, area)
    if rota in ("documento", "encerrar"):  # PLAN-014 C6 (D-15): encerrar sessões também pede confirmação
        m.reautenticar(h)
    r = _chama(m, rota, h, ana)
    esperado = ESPERADO[rota][(papel, area)]
    if esperado == 200:
        assert r.status_code == 200, r.text
    else:
        assert (r.status_code, r.json()["detail"]["codigo"]) == esperado
        if rota == "documento":
            assert "123.456" not in r.text
    if esperado != 200:
        assert len(m.auditoria("acesso_negado", h.membro_id)) == 1


@pytest.mark.parametrize("agente", ["Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Mobile", "Mozilla/5.0 (Windows NT 10.0)"])
def test_servidor_ignora_user_agent(m, ana, agente):
    h = m.http("suporte", "suporte")
    assert ficha(h, ana["id"]).status_code == 200 and h.post(f"{P}/clientes/busca", json={"termo": ana["email"]}, headers={"User-Agent": agente}).status_code == 200


# ------------------------------------------------------------------------------------------------ contrato HTTP

@pytest.mark.parametrize("metodo,caminho,corpo", [
    ("POST", "/clientes/busca", {"termo": "x"}), ("GET", "/clientes/{id}", None),
    ("POST", "/clientes/{id}/documento", {"motivo": "motivo valido"}), ("POST", "/clientes/{id}/sessoes/encerrar", {"motivo": "motivo valido"}),
])
def test_cabecalhos_no_store_e_noindex_em_toda_rota_inclusive_erro(m, ana, metodo, caminho, corpo):
    h = m.http("suporte", "suporte")
    r = h.request(metodo, P + caminho.replace("{id}", ana["id"]), json=corpo)
    assert r.headers["cache-control"] == "no-store" and r.headers["x-robots-tag"] == "noindex, nofollow"


def test_openapi_em_memoria_lista_as_quatro_rotas_com_corpo_estrito(m):
    paths = m.app.openapi()["paths"]
    assert set(paths[f"{P}/clientes/busca"]) == {"post"} and set(paths[f"{P}/clientes/{{cliente_id}}"]) == {"get"}
    assert set(paths[f"{P}/clientes/{{cliente_id}}/documento"]) == {"post"}
    assert set(paths[f"{P}/clientes/{{cliente_id}}/sessoes/encerrar"]) == {"post"}
    comps = m.app.openapi()["components"]["schemas"]
    assert comps["EntradaBusca"]["additionalProperties"] is False and comps["EntradaMotivo"]["additionalProperties"] is False


def test_preflight_cors_dos_posts_novos(m):
    from fastapi.testclient import TestClient
    from .helpers_plan012 import ORIGEM
    c = TestClient(m.app)
    r = c.options(f"{P}/clientes/busca", headers={"Origin": ORIGEM["suporte"], "Access-Control-Request-Method": "POST",
                                                  "Access-Control-Request-Headers": "content-type"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == ORIGEM["suporte"]


# ------------------------------------------------------------------------------------------------ revisão de segurança do C3

def test_alvo_valido_rejeita_quebra_de_linha_no_fim():
    from app.servicos import negativas
    u = "11111111-1111-4111-8111-111111111111"
    assert negativas.alvo_valido(u) == u and negativas.alvo_valido(u.upper()) == u
    for ruim in (u + "\n", u + "\r\n", "\n" + u, u + " ", None, 5):
        assert negativas.alvo_valido(ruim) is None


def test_403_com_uuid_seguido_de_quebra_de_linha_nao_grava_alvo(m):
    h = m.http("suporte", "suporte")
    r = h.post(f"{P}/clientes/11111111-1111-4111-8111-111111111111%0A/documento", json={"motivo": "motivo valido"})
    assert r.status_code == 403
    (l,) = m.auditoria("acesso_negado")
    assert l["alvo_id"] is None and l["alvo_tipo"] is None and "\n" not in json.dumps(l)


def test_ficha_com_uuid_seguido_de_quebra_de_linha_e_422(m, ana):
    h = m.http("suporte", "suporte")
    assert h.get(f"{P}/clientes/{ana['id']}%0A").status_code == 422
    assert h.get(f"{P}/clientes/%0A{ana['id']}").status_code in (404, 422)
    assert m.auditoria("ver_ficha") == []


def test_mesma_pessoa_negada_em_duas_acoes_no_minuto_grava_duas_linhas(m, ana):
    h = m.http("suporte", "admin")
    assert busca(h, "x@y.br").status_code == 403 and ficha(h, ana["id"]).status_code == 403
    assert busca(h, "x@y.br").status_code == 403
    assert sorted(l["motivo"] for l in m.auditoria("acesso_negado", h.membro_id)) == ["buscar_cliente:papel", "ver_ficha_resumida:papel"]


def test_429_em_duas_acoes_limitadas_grava_duas_linhas(m, ana):
    h = m.http("suporte", "suporte")
    for _ in range(60):
        limites.consumir(m.banco, h.membro_id, "buscar_cliente")
    for _ in range(120):
        limites.consumir(m.banco, h.membro_id, "ver_ficha")
    assert [busca(h, ana["email"]).status_code, busca(h, ana["email"]).status_code, ficha(h, ana["id"]).status_code] == [429, 429, 429]
    assert sorted(l["motivo"] for l in m.auditoria("limite_excedido", h.membro_id)) == ["buscar_cliente", "ver_ficha"]


def test_encerrar_negado_nao_mexe_em_sessoes_nem_na_fila_de_email(m, ana):
    h = m.http("suporte", "admin")
    assert encerrar(h, ana["id"]).status_code == 403
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ana["id"])["n"] == 3
    assert m.banco.todos("SELECT 1 FROM emails_saida") == []
    assert m.auditoria("equipe_encerrou_sessoes") == [] and len(m.auditoria("acesso_negado")) == 1
