"""PLAN-014 C6 (D-15): senha + código do app NA PRÓPRIA AÇÃO, sem a janela de 5 minutos (seções 5 C6, 6, 8 e 9.5 do plano).

Rotas com `Regra.reauth` (documento inteiro, encerrar sessões, decisão de reembolso) pedem `confirmacao: {senha, codigo}` no corpo; o servidor
a confere na hora com as mesmas fases e limites da reautenticação (SEC-022/046/047/048), o código é de uso único, não há troca de token
nem `reauth_ate`, e a senha e o código nunca vão para a idempotência, a auditoria nem o log. Dados fictícios, banco temporário.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import logging
import time
import uuid

import pytest

from app.config import get_settings
from app.equipe.sessao import COOKIE
from app.servicos import assinaturas, decisao_reembolso, identidade_equipe as ide, permissoes, reembolsos_equipe, totp
from app.servicos.base import ErroDeNegocio

from .helpers_plan012 import P, SENHA_CONFIRMACAO, novo_mundo, semear_cliente, semear_pedido

S = get_settings()
MSG_RECUSADA = "Senha ou código incorretos."
MSG_REPETIDO = "Este código já foi usado. Espere o próximo código do app."
MOTIVO = "Pagamento conferido no Asaas"
RECUSAR = {"acao": "recusar", "motivo": "Pedido repetido da mesma conta", "motivoRecusa": "pedido_repetido"}


@pytest.fixture
def conf():
    assert importlib.util.find_spec("app.servicos.confirmacao_equipe") is not None, "app/servicos/confirmacao_equipe.py ainda nao existe"
    return importlib.import_module("app.servicos.confirmacao_equipe")


@pytest.fixture(autouse=True)
def _hoje(monkeypatch):
    from datetime import date

    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: date(2026, 12, 7))


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def fin(m):
    h = m.http("financeiro", "suporte")
    m.com_fator(h)
    return h


@pytest.fixture
def adm(m):
    h = m.http("admin", "admin")
    m.com_fator(h)
    return h


@pytest.fixture
def sup(m):
    h = m.http("suporte", "suporte")
    m.com_fator(h)
    return h


@pytest.fixture
def ped(m):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    return {"cliente": c, "id": semear_pedido(m, c)}


def chave() -> str:
    return str(uuid.uuid4())


def decidir(http, pid, corpo, confirmacao=None, k: str | None = "auto"):
    c = dict(corpo)
    if confirmacao is not None:
        c["confirmacao"] = confirmacao
    h = {} if k is None else {"Idempotency-Key": chave() if k == "auto" else k}
    return http.post(f"{P}/reembolsos/{pid}/decisao", json=c, headers=h)


def documento(http, cid, confirmacao=None, motivo=MOTIVO):
    c = {"motivo": motivo}
    if confirmacao is not None:
        c["confirmacao"] = confirmacao
    return http.post(f"{P}/clientes/{cid}/documento", json=c)


def encerrar(http, cid, confirmacao=None, motivo=MOTIVO):
    c = {"motivo": motivo}
    if confirmacao is not None:
        c["confirmacao"] = confirmacao
    return http.post(f"{P}/clientes/{cid}/sessoes/encerrar", json=c)


def passo_atual() -> int:
    return int(time.time() // totp.PASSO_PADRAO)


def ultimo_passo(m, h) -> int:
    return m.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id = ?", h.membro_id)["ultimo_passo"]


def linhas_do_fator(m, h, area: str) -> int:
    chave_fator = ide._chave_do_fator(ide._sha(f"conta:{h.membro_id}:{area}"))
    return m.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ?", chave_fator)["n"]


def tudo_em_texto(m) -> str:
    """As tabelas por onde a senha e o código poderiam vazar, linha a linha, tudo junto num texto só."""
    partes = []
    for tabela in ("equipe_idempotencia", "auditoria", "historico_conta"):
        for linha in m.banco.todos(f"SELECT * FROM {tabela}"):
            partes.append(repr(dict(linha)))
    return "\n".join(partes)


# ------------------------------------------------------------------------------------------------ D15-1: a janela não libera nada

def test_d15_1_janela_vigente_sem_confirmacao_leva_403_reautenticar_nas_tres_rotas(m, fin, adm, sup, ped):
    cid = ped["cliente"]["id"]
    for h in (fin, adm, sup):
        m.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ? WHERE equipe_id = ?", time.time() + 240, h.membro_id)
    r1 = decidir(fin, ped["id"], RECUSAR)
    r2 = documento(adm, cid)
    r3 = encerrar(sup, cid)
    for r in (r1, r2, r3):
        assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar", r.text
    assert "12345678900" not in r2.text
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", ped["id"])["situacao"] == "em_analise"
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", cid)["n"] > 0
    assert m.auditoria("ver_documento_inteiro") == [] and m.auditoria("equipe_encerrou_sessoes") == []


def test_d15_1_a_rota_de_reautenticar_continua_mas_nao_libera_acao_nenhuma(m, fin, ped):
    h = fin
    r = h.post(f"{P}/sessao/reautenticar", json={"senha": SENHA_CONFIRMACAO, "codigo": m.codigo(h)})
    assert r.status_code == 200 and r.json()["reauth_ate"] > time.time()
    novo = r.cookies.get(COOKIE["suporte"]) or r.headers["set-cookie"].split("=", 1)[1].split(";", 1)[0]
    r = h.post(f"{P}/reembolsos/{ped['id']}/decisao", json=RECUSAR, headers={"Idempotency-Key": chave(), "Cookie": f"{COOKIE['suporte']}={novo}"})
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar"
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", ped["id"])["situacao"] == "em_analise"


# ------------------------------------------------------------------------------------------------ D15-2: sucesso

def test_d15_2_confirmacao_certa_libera_grava_o_passo_e_nao_troca_token_nem_grava_reauth_ate(m, fin, ped):
    antes = m.banco.um("SELECT token_hash, criada_em, ultimo_uso FROM equipe_sessoes WHERE equipe_id = ?", fin.membro_id)
    r = decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin))
    assert r.status_code == 200, r.text
    assert "set-cookie" not in r.headers
    assert ultimo_passo(m, fin) == passo_atual()
    depois = m.banco.todos("SELECT token_hash, criada_em, reauth_ate FROM equipe_sessoes WHERE equipe_id = ?", fin.membro_id)
    assert len(depois) == 1 and depois[0]["token_hash"] == antes["token_hash"] and depois[0]["criada_em"] == antes["criada_em"]
    assert depois[0]["reauth_ate"] is None
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", ped["id"])["situacao"] == "recusado"


def test_d15_2_documento_e_encerrar_com_confirmacao_certa(m, adm, sup, ped):
    cid = ped["cliente"]["id"]
    r = documento(adm, cid, m.confirmacao(adm))
    assert r.status_code == 200 and r.json()["validoAte"], r.text
    r = encerrar(sup, cid, m.confirmacao(sup))
    assert r.status_code == 200 and r.json()["encerradas"] >= 1, r.text
    assert len(m.auditoria("ver_documento_inteiro")) == 1 and len(m.auditoria("equipe_encerrou_sessoes")) == 1


# ------------------------------------------------------------------------------------------------ D15-3: recusas e limites

@pytest.mark.parametrize("trocar", [{"senha": "Senha-Errada-12345"}, {"codigo": "000000"}, {"codigo": "abc"}, {"codigo": "12345"}, {"codigo": ""}],
                         ids=["senha-errada", "codigo-errado", "codigo-letras", "codigo-curto", "codigo-vazio"])
def test_d15_3_senha_ou_codigo_errados_ou_fora_de_formato_levam_403_com_o_mesmo_texto(m, fin, ped, trocar):
    c = m.confirmacao(fin, **trocar)
    r = decidir(fin, ped["id"], RECUSAR, c)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"codigo": "confirmacao_recusada", "mensagem": MSG_RECUSADA}
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", ped["id"])["situacao"] == "em_analise"
    assert m.banco.todos("SELECT * FROM equipe_idempotencia") == [] and m.banco.todos("SELECT * FROM equipe_uso") == []


def test_d15_3_limite_por_conta_area_e_rede_conta_e_a_resposta_segue_a_mesma(m, fin, ped):
    for _ in range(5):  # 5 tentativas com a senha errada na mesma rede: a 5ª bloqueia a conta+área+rede
        r = decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin, liberar=False, senha="Senha-Errada-12345"))
        assert r.status_code == 403 and r.json()["detail"]["codigo"] == "confirmacao_recusada"
    certa = m.confirmacao(fin, liberar=False)
    r = decidir(fin, ped["id"], RECUSAR, certa)  # agora até a confirmação certa vem da rede bloqueada
    assert r.status_code == 403 and r.json()["detail"] == {"codigo": "confirmacao_recusada", "mensagem": MSG_RECUSADA}
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", ped["id"])["situacao"] == "em_analise"
    assert ultimo_passo(m, fin) < passo_atual()  # o código nem chegou a ser aceito


def test_d15_3_limite_por_ip_leva_429_como_o_login(m, fin, ped):
    for _ in range(S.equipe_limite_ip):
        r = decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin, liberar=False, senha="Senha-Errada-12345"))
        assert r.status_code == 403
    r = decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin, liberar=False, senha="Senha-Errada-12345"))
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "muitas_tentativas"


def test_d15_3_dez_codigos_errados_com_a_senha_certa_trancam_o_fator_e_a_resposta_segue_a_mesma(m, fin, conf, ped):
    area = "suporte"
    for i in range(S.equipe_limite_fator):  # uma rede diferente a cada vez: só o orçamento do fator (todas as redes) segura
        with pytest.raises(ErroDeNegocio) as e:
            conf.confirmar(m.banco, token=fin.token, senha=SENHA_CONFIRMACAO, codigo="000000", ip=f"10.9.{i}.5", aparelho=None)
        assert (e.value.status, e.value.codigo, e.value.mensagem) == (403, "confirmacao_recusada", MSG_RECUSADA)
    assert m.banco.um("SELECT 1 AS x FROM equipe_bloqueios WHERE chave_hash = ?",
                      ide._chave_do_fator(ide._sha(f"conta:{fin.membro_id}:{area}"))) is not None
    # trancado: a confirmação CERTA, de uma rede nova, também leva o mesmo 403 e o código não é gasto
    with pytest.raises(ErroDeNegocio) as e:
        conf.confirmar(m.banco, token=fin.token, senha=SENHA_CONFIRMACAO, codigo=m.codigo(fin), ip="10.9.200.5", aparelho=None)
    assert (e.value.status, e.value.codigo) == (403, "confirmacao_recusada")
    assert ultimo_passo(m, fin) < passo_atual()


def test_d15_3_sessao_morta_leva_401(m, fin, conf):
    m.banco.executar("DELETE FROM equipe_sessoes WHERE equipe_id = ?", fin.membro_id)
    with pytest.raises(ErroDeNegocio) as e:
        conf.confirmar(m.banco, token=fin.token, senha=SENHA_CONFIRMACAO, codigo=m.codigo(fin), ip="10.1.1.1", aparelho=None)
    assert (e.value.status, e.value.codigo) == (401, "sem_sessao_equipe")


# ------------------------------------------------------------------------------------------------ D15-4: validação barata antes de gastar o código

def test_d15_4_motivo_curto_e_chave_ausente_levam_422_sem_gastar_o_codigo(m, fin, adm, ped):
    cid = ped["cliente"]["id"]
    antes_f, antes_a = ultimo_passo(m, fin), ultimo_passo(m, adm)
    c = m.confirmacao(fin)
    r = decidir(fin, ped["id"], {**RECUSAR, "motivo": "ab"}, c)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "motivo_obrigatorio"
    r = decidir(fin, ped["id"], RECUSAR, c, k=None)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "chave_idempotencia"
    r = decidir(fin, ped["id"], {**RECUSAR, "motivoRecusa": "inventado"}, c)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "motivo_recusa"
    r = documento(adm, cid, m.confirmacao(adm), motivo="x")
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "motivo_obrigatorio"
    assert ultimo_passo(m, fin) == m.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id = ?", fin.membro_id)["ultimo_passo"]
    assert ultimo_passo(m, fin) < passo_atual() and ultimo_passo(m, adm) < passo_atual()
    assert antes_f < passo_atual()
    assert m.banco.todos("SELECT * FROM equipe_tentativas") == []  # nem tentativa de confirmação foi reservada


def test_d15_4_limite_da_acao_estourado_leva_429_sem_gastar_o_codigo(m, fin, ped):
    ate = time.time()
    for _ in range(20):  # o teto de decisões (20 por hora) já foi usado
        m.banco.executar("INSERT INTO equipe_uso (equipe_id, acao, quando) VALUES (?, 'decidir_reembolso', ?)", fin.membro_id, ate)
    r = decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin))
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "limite_excedido"
    assert ultimo_passo(m, fin) < passo_atual()
    assert m.banco.todos("SELECT * FROM equipe_tentativas") == []


# ------------------------------------------------------------------------------------------------ D15-5: nada de senha ou código guardados

def test_d15_5_senha_e_codigo_nao_aparecem_no_banco_nem_no_log_e_o_hash_da_chave_ignora_a_confirmacao(m, fin, ped, caplog):
    caplog.set_level(logging.DEBUG)
    c1 = m.confirmacao(fin)
    k = chave()
    r = decidir(fin, ped["id"], RECUSAR, c1, k=k)
    assert r.status_code == 200
    c2 = m.confirmacao(fin, deslocamento=1, liberar=False)  # outro código (passo seguinte), mesma chave: repetição, não "chave reutilizada"
    assert c2["codigo"] != c1["codigo"]
    r2 = decidir(fin, ped["id"], RECUSAR, c2, k=k)
    assert r2.status_code == 200 and r2.json() == r.json()
    linha = m.banco.um("SELECT hash_pedido FROM equipe_idempotencia WHERE chave = ?", k)
    corpo_normal = {"acao": RECUSAR["acao"], "motivo": RECUSAR["motivo"], "motivoRecusa": RECUSAR["motivoRecusa"]}
    assert linha["hash_pedido"] == decisao_reembolso.hash_do_pedido(ped["id"], corpo_normal)
    documento_ = documento(m.http("admin", "admin"), ped["cliente"]["id"], m.confirmacao(m.http("admin", "admin")))
    assert documento_.status_code == 200
    texto = tudo_em_texto(m)
    log = "\n".join(rec.getMessage() for rec in caplog.records) + "\n" + caplog.text
    for segredo in (SENHA_CONFIRMACAO, c1["codigo"], c2["codigo"]):
        assert segredo not in texto and segredo not in log, segredo
    assert fin.token not in log and hashlib.sha256(fin.token.encode()).hexdigest() not in log


def test_d15_5_confirmacao_nao_vira_campo_do_corpo_do_servico(m, fin, ped, monkeypatch):
    vistos = []
    original = decisao_reembolso.decidir

    def espia(banco, asaas, ator, pedido_id, corpo, chave_, ip=None):
        vistos.append(dict(corpo))
        return original(banco, asaas, ator, pedido_id, corpo, chave_, ip=ip)

    monkeypatch.setattr(decisao_reembolso, "decidir", espia)
    r = decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin))
    assert r.status_code == 200 and len(vistos) == 1 and "confirmacao" not in vistos[0]


# ------------------------------------------------------------------------------------------------ D15-6: código repetido (Q-04)

def test_d15_6_codigo_repetido_com_a_senha_certa_leva_409_e_nao_conta_no_fator(m, fin, ped):
    c = m.confirmacao(fin)
    assert decidir(fin, ped["id"], RECUSAR, c).status_code == 200
    n_fator = linhas_do_fator(m, fin, "suporte")
    outro = semear_pedido(m, ped["cliente"])
    r = decidir(fin, outro, RECUSAR, c)  # o MESMO código, segundos depois
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"codigo": "codigo_repetido", "mensagem": MSG_REPETIDO}
    assert linhas_do_fator(m, fin, "suporte") == n_fator
    assert m.banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", outro)["situacao"] == "em_analise"
    proximo = m.confirmacao(fin, deslocamento=1, liberar=False)  # o código seguinte volta a valer
    assert decidir(fin, outro, RECUSAR, proximo).status_code == 200


def test_d15_6_repetir_muitas_vezes_nao_tranca_o_fator(m, fin, conf):
    c = m.confirmacao(fin)
    conf.confirmar(m.banco, token=fin.token, senha=c["senha"], codigo=c["codigo"], ip="10.7.0.1", aparelho=None)
    for i in range(S.equipe_limite_fator + 3):  # redes diferentes: só o orçamento do fator poderia trancar
        with pytest.raises(ErroDeNegocio) as e:
            conf.confirmar(m.banco, token=fin.token, senha=c["senha"], codigo=c["codigo"], ip=f"10.7.{i + 1}.1", aparelho=None)
        assert (e.value.status, e.value.codigo, e.value.mensagem) == (409, "codigo_repetido", MSG_REPETIDO)
    assert linhas_do_fator(m, fin, "suporte") == 0
    assert m.banco.um("SELECT 1 AS x FROM equipe_bloqueios WHERE chave_hash = ?",
                      ide._chave_do_fator(ide._sha(f"conta:{fin.membro_id}:suporte"))) is None
    conf.confirmar(m.banco, token=fin.token, senha=c["senha"], codigo=m.codigo(fin, 1), ip="10.8.0.1", aparelho=None)  # e o próximo código passa


def test_d15_6_codigo_repetido_com_a_senha_errada_leva_403_e_nao_diz_que_o_codigo_era_repetido(m, fin, ped):
    c = m.confirmacao(fin)
    assert decidir(fin, ped["id"], RECUSAR, c).status_code == 200
    outro = semear_pedido(m, ped["cliente"])
    r = decidir(fin, outro, RECUSAR, {"senha": "Senha-Errada-12345", "codigo": c["codigo"]})
    assert r.status_code == 403 and r.json()["detail"] == {"codigo": "confirmacao_recusada", "mensagem": MSG_RECUSADA}


# ------------------------------------------------------------------------------------------------ D15-7: o que pede e o que não pede

def test_d15_7_encerrar_sessoes_passa_a_pedir_confirmacao_e_a_matriz_diz_isso(m, sup, ped):
    assert permissoes.ACOES["encerrar_sessoes_cliente"].reauth is True
    r = encerrar(sup, ped["cliente"]["id"])
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar"
    assert m.banco.um("SELECT COUNT(*) AS n FROM sessoes WHERE usuario_id = ?", ped["cliente"]["id"])["n"] > 0
    r = sup.get(f"{P}/clientes/{ped['cliente']['id']}")
    ac = {a["id"]: a for a in r.json()["acoes"]}
    assert ac["encerrar_sessoes_cliente"]["reauth"] is True


def test_d15_7_leituras_nao_pedem_confirmacao(m, fin, adm, sup, ped):
    cid = ped["cliente"]["id"]
    assert sup.post(f"{P}/clientes/busca", json={"termo": "ana@exemplo.com.br"}).status_code == 200
    assert sup.get(f"{P}/clientes/{cid}").status_code == 200
    assert fin.get(f"{P}/reembolsos").status_code == 200
    assert fin.get(f"{P}/reembolsos/{ped['id']}").status_code == 200
    assert adm.get(f"{P}/auditoria").status_code == 200
    assert adm.get(f"{P}/auditoria/opcoes").status_code == 200
    assert adm.post(f"{P}/auditoria/cadeia", json={}).status_code == 200


def test_d15_7_mostrar_documento_continua_pedindo_a_cada_vez(m, adm, ped):
    cid = ped["cliente"]["id"]
    assert documento(adm, cid).status_code == 403
    assert documento(adm, cid, m.confirmacao(adm)).status_code == 200
    assert documento(adm, cid).status_code == 403  # a confirmação anterior não vale para o próximo pedido


def test_d15_7_toda_acao_da_matriz_com_reauth_tem_rota_que_pede_confirmacao():
    """Quem marcar `reauth=True` numa ação nova precisa ligar a confirmação na rota: este conjunto muda junto, de propósito."""
    com_reauth = {a for a, r in permissoes.ACOES.items() if r.reauth}
    assert com_reauth == {"ver_documento_inteiro", "encerrar_sessoes_cliente", "decidir_reembolso", "suspender_reativar_apagar",
                          "equipe_auditoria_seguranca_painel"}


def test_d15_7_confirmacao_com_campo_extra_ou_tipo_errado_leva_422(m, fin, ped):
    for c in ({"senha": SENHA_CONFIRMACAO, "codigo": "123456", "extra": 1}, {"senha": 1, "codigo": "123456"}, {"senha": "x" * 129, "codigo": "123456"},
              {"senha": SENHA_CONFIRMACAO}, "texto"):
        r = decidir(fin, ped["id"], RECUSAR, c)
        assert r.status_code == 422, (c, r.text)


# ------------------------------------------------------------------------------------------------ D15-8: ação que falha depois de confirmar gasta o código

def test_d15_8_acao_que_falha_depois_da_confirmacao_gasta_o_codigo(m, fin, ped):
    assert decidir(fin, ped["id"], RECUSAR, m.confirmacao(fin)).status_code == 200
    c2 = m.confirmacao(fin, deslocamento=1, liberar=False)
    r = decidir(fin, ped["id"], RECUSAR, c2)  # o pedido já foi decidido
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "ja_decidido"
    assert ultimo_passo(m, fin) == passo_atual() + 1  # o código foi gasto
    r = decidir(fin, ped["id"], RECUSAR, c2)
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "codigo_repetido"
