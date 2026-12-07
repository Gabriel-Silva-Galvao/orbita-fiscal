"""PLAN-012 C5: API de leitura de Reembolsos da equipe (`GET /equipe/v1/reembolsos` e `/reembolsos/{id}`): fila por aba com cursor, contagens,
filtros, DTO por lista permitida, detalhe (revisão, questionário, foto de uso, pagamentos do Asaas, motivos de recusa) e auditoria de
leitura. Só leitura: nada de decisão, nada de `Idempotency-Key`, nada de estorno. Dados fictícios, Asaas falso, banco temporário."""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone

import pytest

from app.asaas.client import AsaasError
from app.servicos import reembolsos_equipe
from app.servicos.assinaturas import MOTIVOS_RECUSA, ROTULOS_MOTIVO_RECUSA
from app.servicos.base import Ator, ErroDeNegocio

from .helpers_plan012 import (DOCUMENTO_CHAVE, P, USO_PADRAO, chaves_do_json, novo_mundo, semear_cliente, semear_membro, semear_pedido,
                              semear_varios)

HOJE = date(2026, 12, 7)  # segunda-feira
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ITEM = {"id", "situacao", "aba", "cliente", "plano", "pedidoEm", "prazo", "vencido", "diaN", "pagoEm", "revisaoManual", "origem", "decisaoEstado"}
DETALHE = {"revisao", "questionario", "fotoUso", "pagamentos", "pagamentosErro", "valorEstornavelCentavos", "motivosRecusa"}
PROIBIDAS = {"cpf_cnpj", "cpf", "cnpj", "documento", "telefone", "phone", "ip", "detalhe", "decisao_chave", "decisaoChave", "decisao_por_equipe",
             "decisaoPorEquipe", "uso_plugin", "usoPlugin", "email", "senha", "senha_hash", "decidido_por_id", "decididoPorId", "equipe_id",
             "feedback_id", "subscription_id", "subscriptionId", "customer_id", "invoiceUrl", "bankSlipUrl", "description", "pixTransaction"}


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: HOJE)


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def fin(m):
    return m.http("financeiro", "suporte")


@pytest.fixture
def abas(m):
    """Seis pedidos, dois em cada aba (c0 e c1 para decidir; c2 e c3 em análise; c4 aprovado e c5 recusado)."""
    cs = semear_varios(m, 6)
    carla = semear_membro(m)
    ids = {
        "p1": semear_pedido(m, cs[0], prazo="2026-12-08"),
        "p2": semear_pedido(m, cs[1], prazo="2026-12-04", revisao_manual=1),
        "p3": semear_pedido(m, cs[2], prazo="2026-12-03", decisao_pendente="aprovar", decisao_estado="em_curso"),
        "p4": semear_pedido(m, cs[3], prazo="2026-12-09", decisao_pendente="aprovar", decisao_estado="nao_confirmado"),
        "p5": semear_pedido(m, cs[4], situacao="aprovado", decidido_em="2026-12-05 10:00:00", decidido_por_tipo="equipe", decidido_por_id=carla),
        "p6": semear_pedido(m, cs[5], situacao="recusado", decidido_em="2026-12-06 11:00:00", decidido_por_tipo="equipe", decidido_por_id=carla,
                            motivo_recusa="pedido_repetido"),
    }
    return {"clientes": cs, **ids}


def fila(http, **params):
    return http.get(f"{P}/reembolsos", params=params)


def detalhe(http, pid):
    return http.get(f"{P}/reembolsos/{pid}")


def ids(r) -> list[int]:
    return [i["id"] for i in r.json()["itens"]]


def iso_de(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ abas, contagens e filtros

def test_tres_abas_separam_pedidos_pela_aba_e_nao_pela_situacao(m, fin, abas):
    """RB-02: `situacao` é o valor do banco (`em_analise` serve às duas primeiras abas); quem decide a aba é `aba`."""
    esperado = {"para_decidir": ([abas["p2"], abas["p1"]], {"em_analise"}),  # por prazo: p2 (04/12) antes de p1 (08/12) "em_analise": ([abas["p3"], abas["p4"]], {"em_analise"}),
                "decididos": ([abas["p6"], abas["p5"]], {"aprovado", "recusado"})}
    for aba, (lista, situacoes) in esperado.items():
        r = fila(fin, aba=aba)
        assert r.status_code == 200, r.text
        assert ids(r) == lista, aba
        assert {i["aba"] for i in r.json()["itens"]} == {aba}
        assert {i["situacao"] for i in r.json()["itens"]} == situacoes


def test_aba_padrao_e_para_decidir_e_ordem_e_prazo_depois_id(m, fin, abas):
    r = fila(fin)
    assert [i["prazo"] for i in r.json()["itens"]] == sorted(i["prazo"] for i in r.json()["itens"])
    assert ids(r) == [abas["p2"], abas["p1"]] and ids(r) == ids(fila(fin, aba="para_decidir"))  # p2 vence antes (04/12) que p1 (08/12)
    assert ids(fila(fin, aba="em_analise")) == [abas["p3"], abas["p4"]]  # 03/12 antes de 09/12


def test_contagens_das_tres_abas_e_vencidos(m, fin, abas):
    c = fila(fin).json()["contagens"]
    assert c == {"paraDecidir": 2, "emAnalise": 2, "decididos": 2, "vencidos": 2}  # vencidos: p2 (04/12) e p3 (03/12); p4 e p1 ainda no prazo


def test_vencido_e_prazo_menor_que_hoje_em_sao_paulo_e_o_dia_do_prazo_nao_vence(m, fin, monkeypatch):
    cs = semear_varios(m, 3)
    a = semear_pedido(m, cs[0], prazo="2026-12-06")
    b = semear_pedido(m, cs[1], prazo="2026-12-07")  # prazo = hoje: ainda vale
    c = semear_pedido(m, cs[2], prazo="2026-12-08")
    itens = {i["id"]: i for i in fila(fin).json()["itens"]}
    assert (itens[a]["vencido"], itens[b]["vencido"], itens[c]["vencido"]) == (True, False, False)
    assert fila(fin).json()["contagens"]["vencidos"] == 1
    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: date(2026, 12, 8))
    assert fila(fin).json()["contagens"]["vencidos"] == 2


def test_hoje_usa_o_fuso_de_brasilia_fixo_na_virada_da_meia_noite_utc():
    # 02:30 UTC de 08/12 ainda é 23:30 de 07/12 em Brasília (UTC-3); 03:00 UTC já é 08/12.
    assert reembolsos_equipe.hoje_em_sao_paulo(datetime(2026, 12, 8, 2, 59, 59, tzinfo=timezone.utc)) == date(2026, 12, 7)
    assert reembolsos_equipe.hoje_em_sao_paulo(datetime(2026, 12, 8, 3, 0, 0, tzinfo=timezone.utc)) == date(2026, 12, 8)


def test_filtros_revisao_e_vencido_filtram_a_lista_mas_nao_as_contagens(m, fin, abas):
    todas = fila(fin).json()["contagens"]
    r = fila(fin, aba="para_decidir", revisao=1)
    assert ids(r) == [abas["p2"]] and r.json()["contagens"] == todas
    assert ids(fila(fin, aba="para_decidir", revisao=0)) == [abas["p1"]]
    assert ids(fila(fin, aba="para_decidir", vencido=1)) == [abas["p2"]]
    assert ids(fila(fin, aba="para_decidir", vencido=0)) == [abas["p1"]]
    assert ids(fila(fin, aba="em_analise", vencido=1)) == [abas["p3"]]
    assert ids(fila(fin, aba="para_decidir", vencido=1, revisao=0)) == []
    assert fila(fin, aba="para_decidir", vencido=1, revisao=0).json()["contagens"] == todas


def test_vencido_so_vale_para_pedido_aberto_decididos_nunca_estao_vencidos(m, fin, abas):
    assert all(i["vencido"] is False for i in fila(fin, aba="decididos").json()["itens"])
    assert ids(fila(fin, aba="decididos", vencido=1)) == []
    assert len(ids(fila(fin, aba="decididos", vencido=0))) == 2


@pytest.mark.parametrize("params", [{"limite": 0}, {"limite": 51}, {"limite": "a"}, {"limite": -1}, {"limite": 1.5}, {"aba": "decidir"},
                                    {"aba": ""}, {"revisao": 2}, {"revisao": "sim"}, {"vencido": 3}, {"vencido": "x"}, {"extra": "1"},
                                    {"aba": "para_decidir", "ordem": "id"}, {"offset": 10}, {"limite": 10, "pagina": 2}])
def test_parametros_fora_da_lista_fechada_levam_a_422(m, fin, abas, params):
    r = fila(fin, **params)
    assert r.status_code == 422, r.text
    assert set(r.json()) == {"detail"} and {"codigo", "mensagem"} <= set(r.json()["detail"])


def test_limite_1_e_50_valem_e_o_padrao_e_25(m, fin):
    cs = semear_varios(m, 30)
    for c in cs:
        semear_pedido(m, c)
    assert len(fila(fin).json()["itens"]) == 25 and fila(fin).json()["proximoCursor"]
    assert len(fila(fin, limite=1).json()["itens"]) == 1
    assert len(fila(fin, limite=50).json()["itens"]) == 30 and fila(fin, limite=50).json()["proximoCursor"] is None


# ------------------------------------------------------------------------------------------------ cursor

def percorrer(http, **params):
    """Segue o cursor até o fim; devolve (páginas, ids na ordem)."""
    paginas, todos, cursor = [], [], None
    for _ in range(50):
        r = http.get(f"{P}/reembolsos", params={**params, **({"cursor": cursor} if cursor else {})})
        assert r.status_code == 200, r.text
        paginas.append(r.json())
        todos += [i["id"] for i in r.json()["itens"]]
        cursor = r.json()["proximoCursor"]
        if cursor is None:
            return paginas, todos
    raise AssertionError("o cursor não terminou")


def test_cursor_percorre_a_aba_aberta_sem_repetir_nem_pular_e_com_empates_de_prazo(m, fin):
    cs = semear_varios(m, 7)
    prazos = ["2026-12-08", "2026-12-08", "2026-12-08", "2026-12-09", "2026-12-04", "2026-12-08", "2026-12-10"]
    pedidos = [semear_pedido(m, c, prazo=p) for c, p in zip(cs, prazos)]
    esperado = [i for _, i in sorted(zip(prazos, pedidos))]
    paginas, todos = percorrer(fin, aba="para_decidir", limite=2)
    assert todos == esperado and len(set(todos)) == 7
    assert [len(p["itens"]) for p in paginas] == [2, 2, 2, 1]
    assert [p["proximoCursor"] is None for p in paginas] == [False, False, False, True]
    assert len(percorrer(fin, aba="para_decidir", limite=7)[0]) == 1  # cabe numa página: sem cursor


def test_cursor_percorre_decididos_por_data_decrescente_com_empates(m, fin):
    cs = semear_varios(m, 6)
    quando = ["2026-12-05 10:00:00", "2026-12-05 10:00:00", "2026-12-06 09:00:00", "2026-12-01 08:00:00", "2026-12-05 10:00:00", "2026-12-06 09:00:00"]
    pedidos = [semear_pedido(m, c, situacao="aprovado", decidido_em=q, decidido_por_tipo="sistema", decidido_por_id="aprovado por prazo")
               for c, q in zip(cs, quando)]
    esperado = [i for _, i in sorted(zip(quando, pedidos), reverse=True)]
    paginas, todos = percorrer(fin, aba="decididos", limite=2)
    assert todos == esperado and len(set(todos)) == 6 and len(paginas) == 3


def test_cursor_com_filtro_continua_filtrado(m, fin):
    cs = semear_varios(m, 6)
    rev = [semear_pedido(m, c, prazo="2026-12-08", revisao_manual=1) for c in cs[:3]]
    for c in cs[3:]:
        semear_pedido(m, c, prazo="2026-12-08")
    _, todos = percorrer(fin, aba="para_decidir", revisao=1, limite=2)
    assert todos == rev


def forjar(**campos):
    base = {"a": "para_decidir", "r": None, "v": None, "k": "2026-12-08", "i": 1}
    return reembolsos_equipe._codificar_cursor({**base, **campos})


def trocar(texto: str, pos: int) -> str:
    return texto[:pos] + ("A" if texto[pos] != "A" else "B") + texto[pos + 1:]


def pagina_com_cursor(m, fin):
    for c in semear_varios(m, 3):
        semear_pedido(m, c)
    cursor = fila(fin, limite=1).json()["proximoCursor"]
    assert cursor and len(cursor) <= 512
    return cursor


def test_cursor_valido_e_aceito_e_o_forjado_com_a_chave_do_processo_tambem_so_se_tiver_o_formato(m, fin):
    cursor = pagina_com_cursor(m, fin)
    assert fila(fin, limite=1, cursor=cursor).status_code == 200
    assert fila(fin, limite=1, cursor=forjar()).status_code == 200  # carga bem formada e assinada


@pytest.mark.parametrize("como", ["assinatura", "carga", "sem_ponto", "ponto_a_mais"])
def test_cursor_adulterado_leva_a_422_cursor_invalido(m, fin, como):
    cursor = pagina_com_cursor(m, fin)
    carga, assinatura = cursor.split(".")
    ruim = {"assinatura": f"{carga}.{trocar(assinatura, 3)}", "carga": f"{trocar(carga, 4)}.{assinatura}", "sem_ponto": carga + assinatura,
            "ponto_a_mais": cursor + ".x"}[como]
    r = fila(fin, limite=1, cursor=ruim)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "cursor_invalido"
    assert ruim not in r.text  # não ecoa o que veio


@pytest.mark.parametrize("lixo", ["x", ".", "a.b", "....", "%%%.%%%", "'--", "' OR 1=1 --", "e30.e30", "a" * 600, "a" * 300 + "." + "b" * 300, ""])
def test_cursor_lixo_ou_grande_demais_leva_a_422_cursor_invalido(m, fin, lixo):
    pagina_com_cursor(m, fin)
    r = fila(fin, cursor=lixo)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "cursor_invalido", r.text


def test_cursor_de_outra_aba_ou_de_outro_filtro_leva_a_422(m, fin, abas):
    cursor = fila(fin, aba="para_decidir", limite=1).json()["proximoCursor"]
    assert cursor
    for params in ({"aba": "em_analise"}, {"aba": "decididos"}, {"aba": "para_decidir", "revisao": 1}, {"aba": "para_decidir", "vencido": 1}):
        r = fila(fin, limite=1, cursor=cursor, **params)
        assert r.status_code == 422 and r.json()["detail"]["codigo"] == "cursor_invalido", params
    assert fila(fin, aba="para_decidir", limite=1, cursor=cursor).status_code == 200


def test_cursor_assinado_com_carga_de_tipo_errado_ou_chaves_a_mais_leva_a_422(m, fin):
    for carga in ({"k": 123}, {"i": "x"}, {"i": True}, {"i": 0}, {"i": -4}, {"i": 10 ** 15}, {"k": "nao-e-data"}, {"k": "2026-12-08 10:00:00"}, {"r": 2},
                  {"v": "1"}, {"a": "outra"}, {"a": None}):
        r = fila(fin, cursor=forjar(**carga))
        assert r.status_code == 422 and r.json()["detail"]["codigo"] == "cursor_invalido", carga
    extra = reembolsos_equipe._codificar_cursor({"a": "para_decidir", "r": None, "v": None, "k": "2026-12-08", "i": 1, "x": 1})
    assert fila(fin, cursor=extra).status_code == 422
    faltando = reembolsos_equipe._codificar_cursor({"a": "para_decidir", "r": None, "v": None, "k": "2026-12-08"})
    assert fila(fin, cursor=faltando).status_code == 422


def test_cursor_de_antes_de_reiniciar_o_processo_deixa_de_valer(m, fin, monkeypatch):
    cursor = pagina_com_cursor(m, fin)
    monkeypatch.setattr(reembolsos_equipe, "_CHAVE_CURSOR", b"outra-chave-de-outro-processo-32by")
    r = fila(fin, limite=1, cursor=cursor)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "cursor_invalido"


def test_cursor_nao_da_permissao_ela_e_conferida_de_novo_a_cada_pagina(m, fin):
    cursor = pagina_com_cursor(m, fin)
    r = m.http("suporte", "suporte").get(f"{P}/reembolsos", params={"limite": 1, "cursor": cursor})
    assert r.status_code == 403 and "itens" not in r.text


# ------------------------------------------------------------------------------------------------ item: formato e allow-list

def test_item_tem_exatamente_as_chaves_e_tipos_do_contrato(m, fin, abas):
    r = fila(fin, aba="para_decidir")
    assert set(r.json()) == {"itens", "contagens", "proximoCursor"} and r.json()["proximoCursor"] is None
    i = r.json()["itens"][1]  # p1
    assert set(i) == ITEM and i["id"] == abas["p1"] and isinstance(i["id"], int)
    assert i["cliente"] == {"id": abas["clientes"][0]["id"], "nome": "Cliente c0", "emailMascarado": "c***@exemplo.com.br"}
    assert i["plano"] == {"id": "prata", "nome": "Prata"} and i["origem"] == "cliente" and i["decisaoEstado"] is None
    assert ISO.match(i["pedidoEm"]) and i["pedidoEm"] == "2026-12-07T15:00:00Z" and DATA.match(i["prazo"]) and i["prazo"] == "2026-12-08"
    assert i["vencido"] is False and i["revisaoManual"] is False and isinstance(i["revisaoManual"], bool)
    assert "decisao" not in i
    assert set(fila(fin, aba="para_decidir").json()["contagens"]) == {"paraDecidir", "emAnalise", "decididos", "vencidos"}


def test_item_em_analise_traz_o_estado_da_decisao_e_so_ele(m, fin, abas):
    por_id = {i["id"]: i for i in fila(fin, aba="em_analise").json()["itens"]}
    assert por_id[abas["p3"]]["decisaoEstado"] == "em_curso" and por_id[abas["p4"]]["decisaoEstado"] == "nao_confirmado"
    assert por_id[abas["p3"]]["vencido"] is True and por_id[abas["p4"]]["vencido"] is False


def test_item_de_decididos_traz_decisao_com_so_o_nome_de_quem_decidiu(m, fin, abas):
    por_id = {i["id"]: i for i in fila(fin, aba="decididos").json()["itens"]}
    assert set(por_id[abas["p5"]]) == ITEM | {"decisao"}
    assert por_id[abas["p5"]]["decisao"] == {"resultado": "aprovado", "origem": "equipe", "motivoRecusa": None,
                                             "decididoEm": "2026-12-05T10:00:00Z", "decididoPor": {"tipo": "equipe", "nome": "Carla Financeiro"}}
    assert por_id[abas["p6"]]["decisao"]["resultado"] == "recusado" and por_id[abas["p6"]]["decisao"]["motivoRecusa"] == "pedido_repetido"
    assert por_id[abas["p5"]]["decisaoEstado"] is None


def test_origem_da_decisao_equipe_prazo_externo_e_pessoa_removida(m, fin):
    cs = semear_varios(m, 5)
    carla = semear_membro(m)
    t = "2026-12-05 10:00:00"
    equipe = semear_pedido(m, cs[0], situacao="aprovado", decidido_em=t, decidido_por_tipo="equipe", decidido_por_id=carla)
    prazo = semear_pedido(m, cs[1], situacao="aprovado", decidido_em=t, decidido_por_tipo="sistema", decidido_por_id="aprovado por prazo")
    externo = semear_pedido(m, cs[2], situacao="aprovado", decidido_em=t, decidido_por_tipo="sistema", decidido_por_id="webhook_asaas",
                            origem="externo", feedback=None)
    removida = semear_pedido(m, cs[3], situacao="aprovado", decidido_em=t, decidido_por_tipo="equipe", decidido_por_id="m-que-nao-existe-mais")
    motivo_antigo = semear_pedido(m, cs[4], situacao="recusado", decidido_em=t, decidido_por_tipo="equipe", decidido_por_id=carla,
                                  motivo_recusa="motivo_que_saiu_da_lista")
    d = {i["id"]: i["decisao"] for i in fila(fin, aba="decididos", limite=50).json()["itens"]}
    assert (d[equipe]["origem"], d[equipe]["decididoPor"]) == ("equipe", {"tipo": "equipe", "nome": "Carla Financeiro"})
    assert (d[prazo]["origem"], d[prazo]["decididoPor"]) == ("prazo", {"tipo": "sistema", "nome": None})
    assert (d[externo]["origem"], d[externo]["decididoPor"]) == ("externo", {"tipo": "sistema", "nome": None})
    assert (d[removida]["origem"], d[removida]["decididoPor"]) == ("equipe", {"tipo": "equipe", "nome": None})
    assert d[motivo_antigo]["motivoRecusa"] is None  # id fora da lista fechada não sai
    r = fila(fin, aba="decididos", limite=50)
    assert {i["origem"] for i in r.json()["itens"] if i["id"] == externo} == {"externo"}


@pytest.mark.parametrize("email,esperado", [
    ("ana@exemplo.com.br", "an***@exemplo.com.br"), ("ab@x.com", "a***@x.com"), ("abc@x.com", "ab***@x.com"),
    ("a@x.com", "***@x.com"),  # C5-3: parte local de 1 letra nunca aparece
    ("é@x.com", "***@x.com"), ("éb@x.com", "é***@x.com"),
    ("maria.silva@empresa.com.br", "ma***@empresa.com.br"), ("semarroba", "***"), ("@x.com", "***"), ("a@", "***"), ("a@b@c.com", "***"),
    ("a b@x.com", "***"), ("", "***"), (None, "***"), (123, "***"),
])
def test_mascara_do_email_nunca_mostra_a_parte_local_inteira(email, esperado):
    assert reembolsos_equipe.mascarar_email(email) == esperado


def test_email_mascarado_no_item_nao_deixa_o_email_inteiro_em_lugar_nenhum(m, fin):
    c = semear_cliente(m, "joana", email="joana.prado@exemplo.com.br", nome="Joana", doc="11122233344")
    pid = semear_pedido(m, c)
    i = [x for x in fila(fin).json()["itens"] if x["id"] == pid][0]
    assert i["cliente"]["emailMascarado"] == "jo***@exemplo.com.br"
    assert "joana.prado" not in fila(fin).text and "joana.prado" not in detalhe(fin, pid).text


def test_item_nao_traz_dado_proibido_nem_ids_da_equipe_em_lugar_nenhum(m, fin, abas):
    for aba in ("para_decidir", "em_analise", "decididos"):
        r = fila(fin, aba=aba)
        assert not (set(chaves_do_json(r.json())) & PROIBIDAS), set(chaves_do_json(r.json())) & PROIBIDAS
        for segredo in ("m-carla-id", "carla@orbita.test", DOCUMENTO_CHAVE, "m-quem-iniciou-id", "00000001000", "SENHA-HASH-NAO-SAI", "sub_c0"):
            assert segredo not in r.text, (aba, segredo)


# ------------------------------------------------------------------------------------------------ diaN, pagoEm e plano (sem Asaas)

def marcar_pago(m, cliente, dia: str) -> None:
    m.banco.executar("UPDATE assinaturas SET primeira_paga_em = ? WHERE usuario_id = ?", dia, cliente["id"])


@pytest.mark.parametrize("pedido_em,dia_n,disponivel", [
    ("2026-12-07 15:00:00", 7, False),  # 01/12 pago, pedido em 07/12 (SP) = 6 dias depois
    ("2026-12-08 02:30:00", 7, False),  # 02:30 UTC de 08/12 = 23:30 de 07/12 em SP: ainda dia 7
    # C5-1: `reembolsar` (cliente) ACEITA até pago + 7 dias (`(hoje - pago).days <= 7`), que é `diaN` 8: ainda dentro do prazo.
    ("2026-12-08 15:00:00", 8, False),  # pago + 7: o cliente foi aceito no prazo, a equipe não pode recusar por "fora do prazo"
    ("2026-12-09 02:59:59", 8, False),  # 23:59:59 de 08/12 em SP (em UTC já seria 09/12): ainda pago + 7
    ("2026-12-09 03:00:00", 9, True),  # meia-noite de Brasília: pago + 8, fora do prazo
    ("2026-12-10 12:00:00", 10, True),
    ("2026-12-01 03:00:00", 1, False),  # no dia do pagamento
])
def test_dia_n_e_fora_do_prazo_na_fronteira_dos_7_dias_e_da_meia_noite(m, fin, pedido_em, dia_n, disponivel):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    marcar_pago(m, c, "2026-12-01")
    pid = semear_pedido(m, c, pedido_em=pedido_em)
    item = fila(fin).json()["itens"][0]
    assert item["diaN"] == dia_n and item["pagoEm"] == "2026-12-01"
    motivos = {x["id"]: x["disponivel"] for x in detalhe(fin, pid).json()["motivosRecusa"]}
    assert motivos["fora_do_prazo"] is disponivel
    assert all(motivos[k] is True for k in ("pagamento_nao_identificado", "pedido_repetido", "indicio_de_fraude"))


def test_dia_n_antes_do_pagamento_e_desconhecido_e_fora_do_prazo_fica_indisponivel(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    marcar_pago(m, c, "2026-12-05")
    pid = semear_pedido(m, c, pedido_em="2026-12-01 12:00:00")  # dado torto: pedido antes de pagar
    assert fila(fin).json()["itens"][0]["diaN"] is None
    assert {x["id"]: x["disponivel"] for x in detalhe(fin, pid).json()["motivosRecusa"]}["fora_do_prazo"] is False


def test_pago_em_e_plano_vem_da_assinatura_do_proprio_pedido_inclusive_a_anterior(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br", plano="ouro")
    m.banco.executar(
        "INSERT INTO assinaturas_anteriores (usuario_id, subscription_id, plano, forma, status_acesso, primeira_paga_em) VALUES (?,?,?,?,?,?)",
        c["id"], "sub_velha", "bronze", "pix", "reembolsado", "2026-12-02")
    velho = semear_pedido(m, c, situacao="aprovado", decidido_em="2026-12-03 10:00:00", decidido_por_tipo="sistema", subscription_id="sub_velha",
                          pedido_em="2026-12-03 12:00:00")
    atual = semear_pedido(m, c, subscription_id="sub_ana", pedido_em="2026-12-07 15:00:00")
    marcar_pago(m, c, "2026-12-06")
    a = fila(fin, aba="para_decidir").json()["itens"][0]
    v = fila(fin, aba="decididos").json()["itens"][0]
    assert a["id"] == atual and (a["plano"]["id"], a["pagoEm"], a["diaN"]) == ("ouro", "2026-12-06", 2)
    assert v["id"] == velho and (v["plano"], v["pagoEm"], v["diaN"]) == ({"id": "bronze", "nome": "Bronze"}, "2026-12-02", 2)


def test_subconsultas_de_assinaturas_anteriores_usam_o_indice_da_conta(m):
    """C5-7: sem filtrar também pela conta, cada linha da fila varria `assinaturas_anteriores` inteira."""
    plano = " | ".join(l[3] for l in m.banco.con.execute("EXPLAIN QUERY PLAN " + reembolsos_equipe._SELECT + " WHERE p.id = ?", (1,)).fetchall())
    assert "assinaturas_anteriores_usuario" in plano and "SCAN x" not in plano, plano


def test_assinatura_anterior_de_outra_conta_com_o_mesmo_subscription_id_nao_vaza(m, fin):
    c1, c2 = semear_varios(m, 2)
    m.banco.executar(
        "INSERT INTO assinaturas_anteriores (usuario_id, subscription_id, plano, forma, status_acesso, primeira_paga_em) VALUES (?,?,?,?,?,?)",
        c2["id"], "sub_velha", "ouro", "pix", "reembolsado", "2026-11-01")
    semear_pedido(m, c1, subscription_id="sub_velha")
    i = fila(fin).json()["itens"][0]
    assert (i["plano"], i["pagoEm"], i["diaN"]) == (None, None, None)


def test_assinatura_desconhecida_deixa_plano_pago_em_e_dia_n_nulos_sem_inventar(m, fin):
    c1, c2 = semear_varios(m, 2)
    semear_pedido(m, c1, subscription_id=None)
    semear_pedido(m, c2, subscription_id="sub_que_ninguem_conhece")
    for i in fila(fin).json()["itens"]:
        assert (i["plano"], i["pagoEm"], i["diaN"]) == (None, None, None)


def test_a_fila_nunca_chama_o_asaas(m, fin, abas):
    for aba in ("para_decidir", "em_analise", "decididos"):
        fila(fin, aba=aba)
    assert m.asaas.chamadas == 0


# ------------------------------------------------------------------------------------------------ auditoria da fila

def test_cada_pedido_da_fila_grava_uma_linha_sem_alvo_nem_motivo(m, fin, abas):
    assert m.auditoria("ver_fila_reembolsos") == []
    fila(fin)
    fila(fin, aba="decididos", limite=1)
    linhas = m.auditoria("ver_fila_reembolsos")
    assert len(linhas) == 2
    for l in linhas:
        assert (l["equipe_id"], l["papel"], l["alvo_tipo"], l["alvo_id"], l["motivo"]) == (fin.membro_id, "financeiro", None, None, None)
    assert m.auditoria("ver_reembolso") == []


def test_falha_da_auditoria_da_fila_vira_500_sem_dado(m, abas, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")
    monkeypatch.setattr(reembolsos_equipe, "auditar_em", quebra)
    r = fila(m.http("financeiro", "suporte", quieto=True))
    assert r.status_code == 500 and "itens" not in r.text and "Cliente c0" not in r.text and "exemplo.com.br" not in r.text
    assert m.auditoria("ver_fila_reembolsos") == []


def test_pagina_de_erro_nao_audita_leitura(m, fin, abas):
    assert fila(fin, limite=0).status_code == 422 and fila(fin, cursor="lixo").status_code == 422
    assert m.auditoria("ver_fila_reembolsos") == []


def test_403_do_suporte_nao_le_nada_e_vira_acesso_negado_sem_dado_do_cliente(m, abas):
    r = fila(m.http("suporte", "suporte"))
    assert r.status_code == 403 and "Cliente" not in r.text and m.auditoria("ver_fila_reembolsos") == []
    linha = m.auditoria("acesso_negado")[0]
    assert linha["motivo"] == "ver_reembolsos:papel" and linha["alvo_id"] is None


# ------------------------------------------------------------------------------------------------ serviço sem FastAPI: defesa em profundidade

@pytest.mark.parametrize("ator", [Ator("equipe", "x", papel="suporte", area="suporte"), Ator("equipe", "x", papel="admin", area="admin"),
                                  Ator("equipe", "x", papel="financeiro", area="admin"), Ator("equipe", None, papel="financeiro", area="suporte"),
                                  Ator("equipe", "x", papel="financeiro", area=None), Ator.cliente("u"), Ator.sistema("rotina")])
def test_servico_recusa_quem_a_matriz_nao_libera_mesmo_sem_a_rota(m, abas, ator):
    with pytest.raises(ErroDeNegocio) as e:
        reembolsos_equipe.fila(m.banco, ator)
    assert e.value.status == 403
    with pytest.raises(ErroDeNegocio) as e:
        reembolsos_equipe.detalhe(m.banco, m.asaas, ator, abas["p1"])
    assert e.value.status == 403
    assert m.auditoria() == [] and m.asaas.chamadas == 0


def test_servico_valida_aba_limite_e_filtros_sozinho(m):
    a = Ator("equipe", "x", papel="financeiro", area="suporte")
    for ruim in ({"aba": "x"}, {"limite": 0}, {"limite": 51}, {"limite": True}, {"revisao": 2}, {"vencido": "1"}):
        with pytest.raises(ErroDeNegocio) as e:
            reembolsos_equipe.fila(m.banco, a, **ruim)
        assert e.value.status == 422


# ------------------------------------------------------------------------------------------------ detalhe: forma e erros

def test_detalhe_de_pedido_aberto_tem_as_chaves_do_contrato(m, fin, abas):
    r = detalhe(fin, abas["p1"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == ITEM | DETALHE and d["id"] == abas["p1"] and d["aba"] == "para_decidir" and "decisao" not in d
    assert d["revisao"] is None and d["questionario"] == {"motivo": "nao_usei", "melhorar": "Texto do cliente"}
    assert [x["id"] for x in d["motivosRecusa"]] == list(MOTIVOS_RECUSA)


def test_detalhe_de_pedido_decidido_traz_decisao_e_nao_chama_o_asaas(m, fin, abas):
    for chave in ("p5", "p6"):
        d = detalhe(fin, abas[chave]).json()
        assert set(d) == ITEM | DETALHE | {"decisao"} and d["aba"] == "decididos"
        assert (d["pagamentos"], d["pagamentosErro"], d["valorEstornavelCentavos"]) == (None, None, None)
    assert m.asaas.chamadas == 0
    assert detalhe(fin, abas["p5"]).json()["decisao"]["decididoPor"] == {"tipo": "equipe", "nome": "Carla Financeiro"}


def test_detalhe_em_analise_traz_o_estado_da_decisao(m, fin, abas):
    assert detalhe(fin, abas["p4"]).json()["decisaoEstado"] == "nao_confirmado"
    assert detalhe(fin, abas["p4"]).json()["aba"] == "em_analise"


def test_detalhe_inexistente_e_404_pedido_inexistente(m, fin, abas):
    r = detalhe(fin, 999999)
    assert r.status_code == 404 and r.json()["detail"] == {"codigo": "pedido_inexistente", "mensagem": "Não encontramos este pedido."}
    assert m.auditoria("ver_reembolso") == [] and m.asaas.chamadas == 0


@pytest.mark.parametrize("pid", ["abc", "1234567890123", "-1", "1.5", "0x10", "1e3", "٣", "%20", "1%27--", "1;DROP", "%27", "+1", " 1"])
def test_detalhe_com_id_fora_do_formato_e_422(m, fin, abas, pid):
    r = fin.get(f"{P}/reembolsos/{pid}")
    assert r.status_code == 422, (pid, r.status_code)
    assert "itens" not in r.text and m.auditoria("ver_reembolso") == []


def test_detalhe_com_12_digitos_passa_na_validacao_e_da_404(m, fin):
    assert detalhe(fin, "123456789012").status_code == 404
    assert detalhe(fin, "000000000007").status_code == 404


# ------------------------------------------------------------------------------------------------ revisão manual

def test_revisao_mesma_conta_nao_traz_outra_conta(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    semear_pedido(m, c, situacao="aprovado", decidido_em="2026-11-20 10:00:00", decidido_por_tipo="equipe", decidido_por_id="m1",
                  subscription_id="sub_antiga", pedido_em="2026-11-19 10:00:00")
    pid = semear_pedido(m, c, revisao_manual=1)
    d = detalhe(fin, pid).json()
    assert d["revisao"] == {"tipo": "mesma_conta", "outraContaId": None} and d["revisaoManual"] is True


def test_revisao_mesmo_documento_traz_a_outra_conta_e_nunca_o_documento(m, fin):
    x = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="52998224725")
    y = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="529.982.247-25")  # mesmo CPF, outra pontuação
    outra = semear_pedido(m, y, situacao="aprovado", decidido_em="2026-11-20 10:00:00", decidido_por_tipo="sistema", decidido_por_id="x")
    pid = semear_pedido(m, x, revisao_manual=1)
    r = detalhe(fin, pid)
    assert r.json()["revisao"] == {"tipo": "mesmo_documento", "outraContaId": y["id"]}
    for doc in ("52998224725", "529.982.247-25", "529.982", "247-25", "998224"):
        assert doc not in r.text
    assert detalhe(fin, outra).json()["revisao"] is None  # o aprovado não está em revisão
    assert "revisao" not in {k for i in fila(fin).json()["itens"] for k in i}  # o item só tem a bandeira


def test_revisao_nao_conta_o_proprio_pedido_nem_pedido_que_nao_foi_aprovado(m, fin):
    x = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="52998224725")
    y = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    semear_pedido(m, y, situacao="recusado", decidido_em="2026-11-20 10:00:00", decidido_por_tipo="equipe", decidido_por_id="m1",
                  motivo_recusa="pedido_repetido")
    pid = semear_pedido(m, x, revisao_manual=1)
    d = detalhe(fin, pid).json()
    # nenhuma aprovação encontrada (o marcador existe, mas a origem sumiu): não inventa uma outra conta
    assert d["revisao"] == {"tipo": "mesmo_documento", "outraContaId": None}


def test_revisao_sem_marcador_e_nula_mesmo_com_outro_aprovado_do_mesmo_documento(m, fin):
    x = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="52998224725")
    y = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    semear_pedido(m, y, situacao="aprovado", decidido_em="2026-11-20 10:00:00", decidido_por_tipo="equipe", decidido_por_id="m1")
    assert detalhe(fin, semear_pedido(m, x)).json()["revisao"] is None


# ------------------------------------------------------------------------------------------------ questionário

HOSTIL = "<script>alert(1)</script> \"'><img src=x onerror=alert(document.cookie)> ' OR 1=1 -- %s {{7*7}} ‮ rtl"


def test_questionario_hostil_volta_literal_sem_escapar_nem_cortar(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    pid = semear_pedido(m, c, feedback=("outro", HOSTIL))
    assert detalhe(fin, pid).json()["questionario"] == {"motivo": "outro", "melhorar": HOSTIL}


def test_questionario_vazio_e_nulo_para_externo_ou_sem_resposta(m, fin):
    cs = semear_varios(m, 3)
    vazio = semear_pedido(m, cs[0], feedback=(None, None))
    externo = semear_pedido(m, cs[1], origem="externo", feedback=None, situacao="aprovado", decidido_em="2026-12-01 10:00:00",
                            decidido_por_tipo="sistema", decidido_por_id="webhook_asaas")
    sem_linha = semear_pedido(m, cs[2], feedback=None)
    assert detalhe(fin, vazio).json()["questionario"] == {"motivo": "", "melhorar": ""}
    assert detalhe(fin, externo).json()["questionario"] is None and detalhe(fin, externo).json()["fotoUso"] is None
    assert detalhe(fin, sem_linha).json()["questionario"] is None and detalhe(fin, sem_linha).json()["fotoUso"] is None


def test_questionario_de_externo_e_ignorado_mesmo_que_exista_linha(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    pid = semear_pedido(m, c, origem="externo", situacao="aprovado", decidido_em="2026-12-01 10:00:00", decidido_por_tipo="sistema",
                        decidido_por_id="webhook_asaas")
    d = detalhe(fin, pid).json()
    assert d["questionario"] is None and d["fotoUso"] is None


# ------------------------------------------------------------------------------------------------ foto de uso

def test_foto_de_uso_so_com_a_lista_permitida_e_formatos_do_contrato(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    foto = detalhe(fin, semear_pedido(m, c)).json()["fotoUso"]
    assert foto == {"baixou": True, "downloads": 2, "primeiraConexao": iso_de(1_796_000_000.0), "ultimaConexao": iso_de(1_796_086_400.0),
                    "diasEntrePrimeiraEUltima": 1.0, "perguntas": 14,
                    "ias": [{"ia": "claude", "perguntas": 9}, {"ia": "chatgpt", "perguntas": 5}]}
    assert ISO.match(foto["primeiraConexao"])


@pytest.mark.parametrize("papel", ["financeiro", "admin"])
def test_foto_de_uso_aparece_para_financeiro_e_admin_em_suporte(m, papel):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    d = detalhe(m.http(papel, "suporte"), semear_pedido(m, c)).json()
    assert "fotoUso" in d and d["fotoUso"]["perguntas"] == 14


def test_foto_de_uso_some_do_json_quando_a_matriz_nao_libera(m, fin, monkeypatch):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    pid = semear_pedido(m, c)
    from app.servicos import permissoes
    real = permissoes.pode
    monkeypatch.setattr(permissoes, "pode", lambda p, a, acao: False if acao == "ver_plugin_uso_no_reembolso" else real(p, a, acao))
    d = detalhe(fin, pid).json()
    assert "fotoUso" not in d and set(d) == (ITEM | DETALHE) - {"fotoUso"}  # ausência de chave, não null
    assert "perguntas" not in json.dumps(d)


def test_foto_de_uso_nao_traz_campos_crus_do_blob(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    blob = {**USO_PADRAO, "segredo": "NAO-SAI", "ias": [{"ia": "claude", "perguntas": 9, "primeira": 1.0, "ultima": 2.0, "extra": "NAO-SAI"}]}
    r = detalhe(fin, semear_pedido(m, c, uso=blob))
    assert "NAO-SAI" not in r.text and "primeira_conexao" not in r.text and "uso_plugin" not in r.text and "dias_de_uso" not in r.text
    assert r.json()["fotoUso"]["ias"] == [{"ia": "claude", "perguntas": 9}]


MALFORMADOS = [
    "isto não é json", "", "[]", "null", '"texto"', "42", "{", "{}", '{"baixou": true}',
    {**USO_PADRAO, "baixou": "sim"}, {**USO_PADRAO, "downloads": True}, {**USO_PADRAO, "downloads": -1}, {**USO_PADRAO, "downloads": 1.5},
    {**USO_PADRAO, "perguntas": "muitas"}, {**USO_PADRAO, "dias_de_uso": "um"}, {**USO_PADRAO, "dias_de_uso": float("nan")},
    {**USO_PADRAO, "dias_de_uso": float("inf")}, {**USO_PADRAO, "ultima_conexao": "ontem"}, {**USO_PADRAO, "primeira_conexao": [1]},
    {**USO_PADRAO, "ias": "claude"}, {**USO_PADRAO, "ias": [{"ia": 5, "perguntas": 1}]}, {**USO_PADRAO, "ias": [{"ia": "x", "perguntas": "1"}]},
    {**USO_PADRAO, "ias": ["claude"]}, {**USO_PADRAO, "ias": None}, {k: v for k, v in USO_PADRAO.items() if k != "baixou"},
    {**USO_PADRAO, "ias": [{"ia": "x" * 500, "perguntas": 1}]}, {**USO_PADRAO, "ias": [{"ia": "x", "perguntas": 1}] * 500},
]


@pytest.mark.parametrize("blob", MALFORMADOS, ids=[str(i) for i in range(len(MALFORMADOS))])
def test_blob_de_uso_malformado_vira_null_e_o_resto_do_detalhe_segue(m, fin, blob):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    pid = semear_pedido(m, c, uso=blob)
    r = detalhe(fin, pid)
    assert r.status_code == 200, r.text
    assert r.json()["fotoUso"] is None and r.json()["questionario"] == {"motivo": "nao_usei", "melhorar": "Texto do cliente"}


def test_blob_de_uso_nulo_no_banco_vira_null(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    assert detalhe(fin, semear_pedido(m, c, uso=None)).json()["fotoUso"] is None


def test_foto_de_uso_com_conexao_ausente_aceita_nulo(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    blob = {**USO_PADRAO, "conectou": False, "primeira_conexao": None, "ultima_conexao": None, "dias_de_uso": 0, "perguntas": 0, "ias": [],
            "baixou": False, "downloads": 0, "primeiro_download": None}
    foto = detalhe(fin, semear_pedido(m, c, uso=blob)).json()["fotoUso"]
    assert foto == {"baixou": False, "downloads": 0, "primeiraConexao": None, "ultimaConexao": None, "diasEntrePrimeiraEUltima": 0,
                    "perguntas": 0, "ias": []}


# ------------------------------------------------------------------------------------------------ pagamentos do Asaas

def test_pagamentos_com_codigos_fechados_sem_link_qr_nem_descricao(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    r = detalhe(fin, semear_pedido(m, c))
    d = r.json()
    assert d["pagamentos"] == [
        {"data": "2026-12-05", "valorCentavos": 5990, "forma": "boleto", "situacao": "pendente"},
        {"data": "2026-11-05", "valorCentavos": 5990, "forma": "pix", "situacao": "paga"},
        {"data": "2026-10-05", "valorCentavos": 5990, "forma": "cartao", "situacao": "atrasada"},
        {"data": "2026-09-05", "valorCentavos": 1990, "forma": "pix", "situacao": "estornada"},
    ]
    assert d["pagamentosErro"] is None and d["valorEstornavelCentavos"] == 5990
    for nao_sai in ("asaas.example", "TEXTO-CRU", "PIXTX", "34191", "pay_1", "cus_1", "invoiceUrl", "nossoNumero", "description"):
        assert nao_sai not in r.text
    assert m.asaas.chamadas == 1 and m.asaas.sids == ["sub_ana"]  # a assinatura DO PEDIDO


def test_pagamentos_le_a_assinatura_do_pedido_e_nao_a_atual(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    detalhe(fin, semear_pedido(m, c, subscription_id="sub_da_epoca"))
    assert m.asaas.sids == ["sub_da_epoca"]


def test_valor_estornavel_soma_so_confirmed_e_received_em_centavos(m, fin):
    m.asaas.cobrancas = [
        {"id": "a", "status": "CONFIRMED", "value": 59.9, "dueDate": "2026-11-05", "billingType": "PIX"},
        {"id": "b", "status": "RECEIVED", "value": 19.9, "dueDate": "2026-12-05", "paymentDate": "2026-12-05", "billingType": "CREDIT_CARD"},
        {"id": "c", "status": "RECEIVED_IN_CASH", "value": 10.0, "dueDate": "2026-12-05", "billingType": "PIX"},  # não é estornável (a decisão não o estorna)
        {"id": "d", "status": "PENDING", "value": 5.0, "dueDate": "2026-12-05", "billingType": "BOLETO"},
        {"id": "e", "status": "REFUNDED", "value": 7.0, "dueDate": "2026-12-05", "billingType": "PIX"},
        {"id": "f", "status": "CONFIRMED", "value": 0.1, "dueDate": "2026-01-05", "billingType": "UNDEFINED"},
    ]
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    d = detalhe(fin, semear_pedido(m, c)).json()
    assert d["valorEstornavelCentavos"] == 5990 + 1990 + 10 and isinstance(d["valorEstornavelCentavos"], int)
    assert {p["forma"] for p in d["pagamentos"]} == {"pix", "cartao", "boleto", "outra"}


def test_item_malformado_do_asaas_e_descartado_e_nao_entra_na_soma(m, fin):
    m.asaas.cobrancas = [
        None, "texto", 42, [], {}, {"id": "x"}, {"status": 7, "value": 1, "dueDate": "2026-12-01"},
        {"status": "CONFIRMED", "value": "abc", "dueDate": "2026-12-01", "billingType": "PIX"},
        {"status": "CONFIRMED", "value": -5, "dueDate": "2026-12-01", "billingType": "PIX"},
        {"status": "CONFIRMED", "value": True, "dueDate": "2026-12-01", "billingType": "PIX"},
        {"status": "CONFIRMED", "value": float("nan"), "dueDate": "2026-12-01", "billingType": "PIX"},
        {"status": "STATUS_NOVO_DO_ASAAS", "value": 9.0, "dueDate": "2026-12-01", "billingType": "PIX"},
        {"status": "CONFIRMED", "value": 9.0, "dueDate": "01/12/2026", "billingType": "PIX"},
        {"status": "CONFIRMED", "value": 30.0, "dueDate": "2026-12-01", "paymentDate": "2026-12-01", "billingType": {"x": 1}},
    ]
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    r = detalhe(fin, semear_pedido(m, c))
    assert r.status_code == 200
    assert r.json()["pagamentos"] == [{"data": "2026-12-01", "valorCentavos": 3000, "forma": "outra", "situacao": "paga"}]
    assert r.json()["valorEstornavelCentavos"] == 3000 + 900  # o de data torta não aparece na lista, mas o Asaas o estornaria: entra na soma


def test_lista_de_pagamentos_tem_teto(m, fin):
    m.asaas.cobrancas = [{"id": f"p{i}", "status": "CONFIRMED", "value": 1.0, "dueDate": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "billingType": "PIX"}
                         for i in range(60)]
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    d = detalhe(fin, semear_pedido(m, c)).json()
    assert len(d["pagamentos"]) == 24 and d["valorEstornavelCentavos"] == 6000


@pytest.mark.parametrize("falha", [AsaasError(503, [{"code": "asaas_indisponivel", "description": "SEGREDO-DO-ASAAS"}]),
                                   AsaasError(504, [], ambiguo=True), RuntimeError("SEGREDO-DO-ASAAS"), KeyError("x")])
def test_falha_do_asaas_derruba_so_os_campos_de_pagamento(m, fin, falha, caplog):
    caplog.set_level(logging.DEBUG)
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    pid = semear_pedido(m, c)
    if isinstance(falha, AsaasError):
        m.asaas.falha = falha
    else:
        m.asaas.cobrancas_da_assinatura = lambda *a, **k: (_ for _ in ()).throw(falha)
    r = detalhe(fin, pid)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["pagamentos"], d["pagamentosErro"], d["valorEstornavelCentavos"]) == (None, "asaas_indisponivel", None)
    assert d["questionario"] == {"motivo": "nao_usei", "melhorar": "Texto do cliente"} and d["fotoUso"] and len(d["motivosRecusa"]) == 4
    assert d["cliente"]["nome"] == "Ana Exemplo"
    assert "SEGREDO-DO-ASAAS" not in r.text and "SEGREDO-DO-ASAAS" not in caplog.text and "ana@exemplo" not in caplog.text
    assert len(m.auditoria("ver_reembolso")) == 1  # o detalhe saiu e foi auditado


def test_pedido_sem_assinatura_conhecida_nao_chama_o_asaas(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    d = detalhe(fin, semear_pedido(m, c, subscription_id=None)).json()
    assert (d["pagamentos"], d["pagamentosErro"], d["valorEstornavelCentavos"]) == (None, None, None) and m.asaas.chamadas == 0


def test_pedido_decidido_nunca_consulta_o_asaas(m, fin):
    cs = semear_varios(m, 2)
    for c, s in zip(cs, ("aprovado", "recusado")):
        pid = semear_pedido(m, c, situacao=s, decidido_em="2026-12-05 10:00:00", decidido_por_tipo="equipe", decidido_por_id="m1",
                            motivo_recusa="pedido_repetido" if s == "recusado" else None)
        d = detalhe(fin, pid).json()
        assert (d["pagamentos"], d["pagamentosErro"], d["valorEstornavelCentavos"]) == (None, None, None)
    assert m.asaas.chamadas == 0


# ------------------------------------------------------------------------------------------------ motivos de recusa

def test_motivos_de_recusa_ordem_fixa_rotulos_e_textos_da_api(m, fin):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    marcar_pago(m, c, "2026-12-06")
    motivos = detalhe(fin, semear_pedido(m, c)).json()["motivosRecusa"]
    assert [x["id"] for x in motivos] == ["fora_do_prazo", "pagamento_nao_identificado", "pedido_repetido", "indicio_de_fraude"]
    for x in motivos:
        assert set(x) == {"id", "rotulo", "textoCliente", "disponivel"}
        assert x["textoCliente"] == MOTIVOS_RECUSA[x["id"]] and x["rotulo"] == ROTULOS_MOTIVO_RECUSA[x["id"]] and x["rotulo"]
        assert isinstance(x["disponivel"], bool)
    assert [x["rotulo"] for x in motivos] == ["Fora do prazo de 7 dias", "Pagamento não identificado", "Pedido repetido", "Indício de fraude"]
    assert motivos[0]["disponivel"] is False and all(x["disponivel"] for x in motivos[1:])
    assert not any("uso" in x["id"] for x in motivos)  # nunca um motivo "uso"


def test_rotulos_cobrem_exatamente_os_motivos_da_api():
    assert list(ROTULOS_MOTIVO_RECUSA) == list(MOTIVOS_RECUSA)


# ------------------------------------------------------------------------------------------------ auditoria do detalhe

def test_detalhe_grava_uma_linha_ver_reembolso_com_a_conta_como_alvo(m, fin, abas):
    detalhe(fin, abas["p1"])
    detalhe(fin, abas["p5"])
    l1, l2 = m.auditoria("ver_reembolso")
    assert (l1["equipe_id"], l1["papel"], l1["alvo_tipo"], l1["alvo_id"], l1["motivo"]) == (fin.membro_id, "financeiro", "conta",
                                                                                              abas["clientes"][0]["id"], None)
    assert l2["alvo_id"] == abas["clientes"][4]["id"]
    assert m.auditoria("ver_fila_reembolsos") == []


def test_falha_da_auditoria_do_detalhe_vira_500_sem_dado(m, abas, monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("auditoria fora")
    monkeypatch.setattr(reembolsos_equipe, "auditar_em", quebra)
    r = detalhe(m.http("financeiro", "suporte", quieto=True), abas["p1"])
    assert r.status_code == 500 and "Cliente c0" not in r.text and "questionario" not in r.text and "Texto do cliente" not in r.text
    assert m.auditoria("ver_reembolso") == []


def test_detalhe_le_antes_e_audita_depois_na_ordem_do_contrato(m, fin, abas, monkeypatch):
    ordem = []
    real = m.asaas.cobrancas_da_assinatura
    m.asaas.cobrancas_da_assinatura = lambda *a, **k: (ordem.append("asaas"), real(*a, **k))[1]
    original = reembolsos_equipe.auditar_em
    monkeypatch.setattr(reembolsos_equipe, "auditar_em", lambda *a, **k: (ordem.append("auditoria"), original(*a, **k))[1])
    assert detalhe(fin, abas["p1"]).status_code == 200
    assert ordem == ["asaas", "auditoria"]


# ------------------------------------------------------------------------------------------------ entrada hostil

@pytest.mark.parametrize("params", [{"aba": "'"}, {"aba": "para_decidir' OR '1'='1"}, {"limite": "1; DROP TABLE pedidos_reembolso;--"}, {"revisao": "%"},
                                    {"vencido": "--"}, {"cursor": "'--"}, {"cursor": "%"}, {"aba": "decididos", "cursor": "' UNION SELECT 1--"}])
def test_entrada_com_aspas_traco_e_percentual_leva_a_422_e_o_banco_segue_intacto(m, fin, abas, params):
    r = fila(fin, **params)
    assert r.status_code == 422, r.text
    assert "OperationalError" not in r.text and "sqlite" not in r.text.lower() and "Traceback" not in r.text
    assert len(ids(fila(fin))) == 2 and m.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 6


def test_a_fila_nao_altera_nenhuma_linha_de_pedido(m, fin, abas):
    antes = m.banco.todos("SELECT * FROM pedidos_reembolso ORDER BY id")
    for aba in ("para_decidir", "em_analise", "decididos"):
        fila(fin, aba=aba)
    for k in ("p1", "p3", "p5"):
        detalhe(fin, abas[k])
    assert m.banco.todos("SELECT * FROM pedidos_reembolso ORDER BY id") == antes
