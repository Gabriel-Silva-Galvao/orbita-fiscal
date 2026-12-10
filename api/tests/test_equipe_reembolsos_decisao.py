"""PLAN-012 C6: decisão de reembolso pela equipe (`POST /equipe/v1/reembolsos/{id}/decisao`): `Idempotency-Key` com reserva atômica, intenção
condicional antes do Asaas, recusa na mesma transação, aprovação com estorno só das cobranças pagas, os três resultados do Asaas (200, 502
sem efeito, 202 não confirmado), reconciliação (repetição com a mesma chave e rotina), auditoria na transação e o que muda no caminho da rotina
(`decidir_reembolso`, `aprovar_vencidos`, webhook). Dados fictícios, Asaas falso com contadores e falhas injetadas, banco temporário, sem rede."""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import date
from email import policy
from email.parser import BytesParser

import pytest
from fastapi.testclient import TestClient

from app import rotinas
from app.asaas.client import AsaasError
from app.config import get_settings
from app.equipe import limites
from app.equipe.sessao import COOKIE
from app.servicos import assinaturas, decisao_reembolso, reembolsos_equipe
from app.servicos.base import Ator, ErroDeNegocio

from .helpers_plan012 import CELULAS, ORIGEM, P, novo_mundo, semear_cliente, semear_pedido

S = get_settings()
APROVAR = {"acao": "aprovar", "motivo": "Pagamento conferido no Asaas"}
RECUSAR = {"acao": "recusar", "motivo": "Pedido repetido da mesma conta", "motivoRecusa": "pedido_repetido"}
CAMPOS_DECISAO = ("decisao_pendente", "decisao_chave", "decisao_iniciada_em", "decisao_por_equipe", "decisao_estado")


def recusa_certa() -> AsaasError:
    return AsaasError(422, [{"code": "invalid_action", "description": "Cobrança não pode ser estornada."}], ambiguo=False)


def sem_resposta() -> AsaasError:
    return AsaasError(504, [{"code": "asaas_sem_resposta", "description": "O Asaas não respondeu a tempo."}], ambiguo=True)


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(reembolsos_equipe, "_hoje", lambda: date(2026, 12, 7))


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def fin(m):
    h = m.http("financeiro", "suporte")
    m.reautenticar(h)
    return h


@pytest.fixture
def ped(m):
    """Pedido de Ana em análise: acesso suspenso (como `reembolsar` deixa), primeira cobrança paga em 05/12 (pedido no 3º dia)."""
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    return {"cliente": c, "id": semear_pedido(m, c)}


def chave() -> str:
    return str(uuid.uuid4())


def decidir(http, pid, corpo, k: str | None = "auto", **headers):
    h = {} if k is None else {"Idempotency-Key": chave() if k == "auto" else k}
    return http.post(f"{P}/reembolsos/{pid}/decisao", json=corpo, headers={**h, **headers})


def pedido(m, pid) -> dict:
    return m.banco.um("SELECT * FROM pedidos_reembolso WHERE id = ?", pid)


def assinatura(m, c) -> dict:
    return m.banco.um("SELECT status_acesso, reembolso_em, acesso_ate FROM assinaturas WHERE usuario_id = ?", c["id"])


def linha_chave(m, http, k: str) -> dict | None:
    return m.banco.um("SELECT * FROM equipe_idempotencia WHERE equipe_id = ? AND chave = ?", http.membro_id, k)


def sem_decisao(p: dict) -> bool:
    return all(p[c] is None for c in CAMPOS_DECISAO)


def texto_do_email(bruto: bytes) -> str:
    return BytesParser(policy=policy.default).parsebytes(bruto).get_content()


def acoes_auditadas(m) -> list[str]:
    return [l["acao"] for l in m.auditoria()]


def instantaneo(m) -> tuple:
    """Tudo que uma recusa antes do efeito não pode mexer."""
    return (m.banco.todos("SELECT * FROM pedidos_reembolso ORDER BY id"), m.banco.todos("SELECT * FROM assinaturas ORDER BY usuario_id"),
            m.banco.todos("SELECT id FROM auditoria ORDER BY id"), m.banco.todos("SELECT * FROM equipe_idempotencia"),
            m.banco.todos("SELECT id FROM emails_saida"), m.banco.todos("SELECT id FROM historico_conta"))


# ------------------------------------------------------------------------------------------------ aprovar

def test_aprovar_estorna_so_as_pagas_cancela_a_assinatura_e_conclui(m, fin, ped):
    k = chave()
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 200, r.text
    assert r.json() == {"pedido": {"id": ped["id"], "situacao": "aprovado"}}
    assert m.asaas.estornos == ["pay_1"] and m.asaas.tentativas_estorno == ["pay_1"]  # a pendente, a vencida e a já estornada ficam de fora
    assert m.asaas.cancelamentos == ["sub_ana"]
    p = pedido(m, ped["id"])
    assert p["situacao"] == "aprovado" and p["decidido_por_tipo"] == "equipe" and p["decidido_por_id"] == fin.membro_id
    assert p["decidido_em"] and p["motivo_recusa"] is None and sem_decisao(p)
    a = assinatura(m, ped["cliente"])
    assert a["status_acesso"] == "reembolsado" and a["reembolso_em"] == date.today().isoformat() and a["acesso_ate"] is None
    assert acoes_auditadas(m) == ["reembolso_decisao_iniciada", "reembolso_aprovado"]
    for l in m.auditoria():
        assert (l["equipe_id"], l["papel"], l["alvo_tipo"], l["alvo_id"], l["motivo"]) == (fin.membro_id, "financeiro", "conta", ped["cliente"]["id"], APROVAR["motivo"])
    h = m.banco.todos("SELECT acao, ator_tipo, ator_id FROM historico_conta WHERE acao = 'reembolso_aprovado'")
    assert h == [{"acao": "reembolso_aprovado", "ator_tipo": "equipe", "ator_id": fin.membro_id}]
    chave_gravada = linha_chave(m, fin, k)
    assert chave_gravada["estado"] == "concluido" and chave_gravada["status_http"] == 200 and json.loads(chave_gravada["resposta"]) == r.json()
    assert m.banco.todos("SELECT destino, assunto FROM emails_saida") == [{"destino": "ana@exemplo.com.br", "assunto": "Seu reembolso foi aprovado · Órbita"}]


def test_aprovar_com_varias_pagas_estorna_cada_uma_uma_vez(m, fin, ped):
    m.asaas.pagas(3)
    assert decidir(fin, ped["id"], APROVAR).status_code == 200
    assert m.asaas.estornos == ["pay_1", "pay_2", "pay_3"] == m.asaas.tentativas_estorno  # a pendente (pay_p) não é estornada


def test_a_decisao_vai_para_a_aba_decididos_e_sai_da_fila(m, fin, ped):
    assert decidir(fin, ped["id"], APROVAR).status_code == 200
    c = fin.get(f"{P}/reembolsos").json()["contagens"]
    assert (c["paraDecidir"], c["emAnalise"], c["decididos"]) == (0, 0, 1)
    d = fin.get(f"{P}/reembolsos", params={"aba": "decididos"}).json()["itens"][0]
    assert d["decisao"]["origem"] == "equipe" and d["decisao"]["resultado"] == "aprovado"


def test_cancelar_assinatura_ja_cancelada_e_sucesso(m, fin, ped):
    m.asaas.falha_cancelamento = AsaasError(404, [{"code": "invalid_object", "description": "Assinatura não encontrada."}], ambiguo=False)
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 200 and pedido(m, ped["id"])["situacao"] == "aprovado"


# ------------------------------------------------------------------------------------------------ recusar

def test_recusar_conclui_na_mesma_transacao_sem_chamar_o_asaas(m, fin, ped):
    k = chave()
    r = decidir(fin, ped["id"], RECUSAR, k)
    assert r.status_code == 200 and r.json() == {"pedido": {"id": ped["id"], "situacao": "recusado"}}
    assert m.asaas.chamadas == 0 and m.asaas.tentativas_estorno == [] and m.asaas.cancelamentos == []
    p = pedido(m, ped["id"])
    assert p["situacao"] == "recusado" and p["motivo_recusa"] == "pedido_repetido" and p["decidido_por_tipo"] == "equipe"
    assert p["decidido_por_id"] == fin.membro_id and sem_decisao(p)
    assert assinatura(m, ped["cliente"])["status_acesso"] == "ativo"  # `status_anterior` de volta
    assert acoes_auditadas(m) == ["reembolso_decisao_iniciada", "reembolso_recusado"]
    assert m.banco.um("SELECT acao FROM historico_conta WHERE acao = 'reembolso_recusado'") is not None
    assert linha_chave(m, fin, k)["estado"] == "concluido"
    [email] = m.banco.todos("SELECT destino, assunto, mensagem FROM emails_saida")
    assert email["destino"] == "ana@exemplo.com.br" and email["assunto"] == "Sobre seu pedido de reembolso · Órbita"
    assert "Já existe outro pedido de reembolso" in texto_do_email(email["mensagem"])
    assert RECUSAR["motivo"] not in texto_do_email(email["mensagem"])  # o motivo interno não vai ao cliente


def test_o_servidor_ignora_user_agent_e_largura_recusar_com_celular_passa_igual(m, fin, ped):
    r = decidir(fin, ped["id"], RECUSAR, **{"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
                                            "Sec-CH-UA-Mobile": "?1", "Viewport-Width": "390"})
    assert r.status_code == 200 and pedido(m, ped["id"])["situacao"] == "recusado"


def test_recusar_com_fora_do_prazo_so_se_estiver_disponivel(m, fin, ped):
    corpo = {**RECUSAR, "motivoRecusa": "fora_do_prazo"}
    antes = instantaneo(m)
    r = decidir(fin, ped["id"], corpo)  # pedido no 3º dia: o prazo de 7 dias não o excluiria
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "motivo_indisponivel"
    assert instantaneo(m) == antes
    m.banco.executar("UPDATE assinaturas SET primeira_paga_em = '2026-11-20' WHERE usuario_id = ?", ped["cliente"]["id"])
    assert decidir(fin, ped["id"], corpo).status_code == 200
    assert pedido(m, ped["id"])["motivo_recusa"] == "fora_do_prazo"


# ------------------------------------------------------------------------------------------------ corpo, cabeçalho e formato

@pytest.mark.parametrize("corpo,codigo", [
    ({"acao": "estornar", "motivo": "Pagamento conferido"}, "entrada_invalida"),
    ({"motivo": "Pagamento conferido"}, "entrada_invalida"),
    ({"acao": "aprovar"}, "entrada_invalida"),
    ({"acao": "aprovar", "motivo": "ab"}, "motivo_obrigatorio"),
    ({"acao": "aprovar", "motivo": "   a   "}, "motivo_obrigatorio"),
    ({"acao": "aprovar", "motivo": "x" * 301}, "motivo_invalido"),
    ({"acao": "aprovar", "motivo": "Pagamento conferido", "decididoPor": "m1"}, "entrada_invalida"),
    ({"acao": "aprovar", "motivo": "Pagamento conferido", "situacao": "aprovado"}, "entrada_invalida"),
    ({"acao": "aprovar", "motivo": "Pagamento conferido", "motivoRecusa": "pedido_repetido"}, "motivo_recusa"),
    ({"acao": "recusar", "motivo": "Pedido repetido da conta"}, "motivo_recusa"),
    ({"acao": "recusar", "motivo": "Pedido repetido da conta", "motivoRecusa": None}, "motivo_recusa"),
    ({"acao": "recusar", "motivo": "Pedido repetido da conta", "motivoRecusa": "uso"}, "motivo_recusa"),  # nunca um motivo "uso"
    ({"acao": "recusar", "motivo": "Pedido repetido da conta", "motivoRecusa": "usou demais"}, "motivo_recusa"),
    ({"acao": "recusar", "motivo": "Pedido repetido da conta", "motivoRecusa": ["pedido_repetido"]}, "entrada_invalida"),
])
def test_corpo_invalido_leva_422_e_nada_muda(m, fin, ped, corpo, codigo):
    antes = instantaneo(m)
    r = decidir(fin, ped["id"], corpo)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == codigo, r.text
    assert instantaneo(m) == antes and m.asaas.chamadas == 0 and m.asaas.tentativas_estorno == []


def test_corpo_que_nao_e_objeto_json_leva_422(m, fin, ped):
    for conteudo in (b"[]", b"nao e json", b'"aprovar"', b""):
        r = fin.post(f"{P}/reembolsos/{ped['id']}/decisao", content=conteudo, headers={"Idempotency-Key": chave(), "Content-Type": "application/json"})
        assert r.status_code == 422, conteudo
    assert pedido(m, ped["id"])["situacao"] == "em_analise" and m.asaas.chamadas == 0


@pytest.mark.parametrize("valor", [None, "", "abc", "123", "12345678-1234-1234-1234-123456789012", "g2345678-1234-4234-8234-123456789012",
                                   "12345678-1234-1234-8234-123456789012",  # versão 1
                                   "12345678-1234-4234-0234-123456789012",  # variante errada
                                   "12345678123442348234123456789012", "x" * 500])
def test_chave_de_idempotencia_obrigatoria_e_uuid_v4(m, fin, ped, valor):
    antes = instantaneo(m)
    r = decidir(fin, ped["id"], APROVAR, valor)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "chave_idempotencia", r.text
    assert instantaneo(m) == antes and m.asaas.chamadas == 0


def test_chave_uuid_v4_em_maiusculas_vale_e_e_a_mesma_chave(m, fin, ped):
    k = chave()
    r1 = decidir(fin, ped["id"], APROVAR, k.upper())
    r2 = decidir(fin, ped["id"], APROVAR, k)
    assert r1.status_code == r2.status_code == 200 and r1.json() == r2.json() and m.asaas.estornos == ["pay_1"]


@pytest.mark.parametrize("caminho", ["abc", "0x10", "1.5", "-1", "1234567890123", "%20", "1;2"])
def test_id_do_pedido_so_com_ate_12_digitos(m, fin, caminho):
    r = fin.post(f"{P}/reembolsos/{caminho}/decisao", json=APROVAR, headers={"Idempotency-Key": chave()})
    assert r.status_code in (404, 422) and m.asaas.chamadas == 0
    if r.status_code == 422:
        assert r.json()["detail"]["codigo"] == "entrada_invalida"


def test_pedido_inexistente_leva_404_e_nao_deixa_chave(m, fin):
    k = chave()
    r = decidir(fin, 999999, APROVAR, k)
    assert r.status_code == 404 and r.json()["detail"]["codigo"] == "pedido_inexistente"
    assert linha_chave(m, fin, k) is None and m.asaas.chamadas == 0


# ------------------------------------------------------------------------------------------------ matriz (papel x área x reauth)

@pytest.mark.parametrize("reauth", [False, True], ids=["sem-reauth", "com-reauth"])
@pytest.mark.parametrize("celula", CELULAS, ids=lambda c: f"{c[0]}-em-{c[1]}")
def test_matriz_status_exato_papel_area_reautenticacao(m, ped, celula, reauth):
    papel, area = celula
    h = m.http(papel, area)
    if reauth:
        m.reautenticar(h)
    antes = instantaneo(m)
    r = decidir(h, ped["id"], RECUSAR)
    if area == "admin":
        esperado = (403, "area_recusada")  # no admin. nem o Admin decide (D-01)
    elif papel == "suporte":
        esperado = (403, "papel")
    else:
        esperado = (200, None) if reauth else (403, "reautenticar")
    assert r.status_code == esperado[0], (celula, reauth, r.text)
    if esperado[1]:
        assert r.json()["detail"]["codigo"] == esperado[1]
    assert r.headers["cache-control"] == "no-store" and r.headers["x-robots-tag"] == "noindex, nofollow"
    if esperado[0] == 403:
        assert pedido(m, ped["id"])["situacao"] == "em_analise" and m.asaas.chamadas == 0
        assert [l["acao"] for l in m.auditoria()] == ["acesso_negado"]  # o 403 é auditado; nada mais
        assert m.banco.todos("SELECT * FROM equipe_idempotencia") == [] and m.banco.todos("SELECT * FROM equipe_uso") == []
        assert antes[0] == instantaneo(m)[0]
    else:
        assert pedido(m, ped["id"])["situacao"] == "recusado"


def test_403_vem_antes_da_validacao_do_corpo_e_da_chave(m, ped):
    h = m.http("suporte", "suporte")
    r = decidir(h, ped["id"], {"lixo": 1}, None)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "papel"
    r = decidir(h, 999999, {"lixo": 1}, "lixo")
    assert r.status_code == 403  # nem diz se o pedido existe


def test_sem_sessao_leva_401_antes_de_tudo(m, ped):
    r = TestClient(m.app, headers={"Origin": ORIGEM["suporte"]}).post(f"{P}/reembolsos/{ped['id']}/decisao", json={})
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "sem_sessao_equipe"
    assert r.headers["cache-control"] == "no-store"
    assert pedido(m, ped["id"])["situacao"] == "em_analise" and m.auditoria() == []


@pytest.mark.parametrize("origem", ["https://evil.example", "null", S.site_url])
def test_origem_estranha_leva_403_e_nada_muda(m, fin, ped, origem):
    antes = instantaneo(m)
    r = fin.post(f"{P}/reembolsos/{ped['id']}/decisao", json=RECUSAR, headers={"Idempotency-Key": chave(), "Origin": origem})
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "origem_recusada"
    assert "access-control-allow-origin" not in r.headers and instantaneo(m) == antes


def test_sem_origem_leva_403(m, fin, ped):
    http = TestClient(m.app, headers={"Cookie": f"{COOKIE['suporte']}={fin.token}"})
    r = http.post(f"{P}/reembolsos/{ped['id']}/decisao", json=RECUSAR, headers={"Idempotency-Key": chave()})
    assert r.status_code == 403 and pedido(m, ped["id"])["situacao"] == "em_analise"


def test_reautenticacao_vencida_leva_403_reautenticar(m, fin, ped):
    # PLAN-014 C6 (D-15): a janela não existe mais; sem `confirmacao` no corpo (cliente sem a confirmação automática do helper) é 403 `reautenticar`.
    sem = m.http("financeiro", "suporte", novo=True)
    m.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ? WHERE equipe_id = ?", time.time() - 1, sem.membro_id)
    r = decidir(sem, ped["id"], APROVAR)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "reautenticar" and m.asaas.chamadas == 0


def test_preflight_cors_da_rota_aceita_idempotency_key(m):
    r = TestClient(m.app).options(f"{P}/reembolsos/1/decisao", headers={
        "Origin": S.suporte_url, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type, idempotency-key"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == S.suporte_url
    assert "idempotency-key" in r.headers["access-control-allow-headers"].lower()


# ------------------------------------------------------------------------------------------------ chave: repetição

def test_mesma_chave_e_mesmo_corpo_devolve_a_resposta_guardada_sem_repetir_nada(m, fin, ped):
    k = chave()
    r1 = decidir(fin, ped["id"], APROVAR, k)
    antes = instantaneo(m)
    r2 = decidir(fin, ped["id"], APROVAR, k)
    assert (r2.status_code, r2.json()) == (r1.status_code, r1.json()) == (200, {"pedido": {"id": ped["id"], "situacao": "aprovado"}})
    assert instantaneo(m) == antes and m.asaas.tentativas_estorno == ["pay_1"] and m.asaas.cancelamentos == ["sub_ana"]


def test_mesma_chave_e_mesmo_corpo_na_recusa_devolve_o_mesmo_200(m, fin, ped):
    k = chave()
    r1 = decidir(fin, ped["id"], RECUSAR, k)
    antes = instantaneo(m)
    r2 = decidir(fin, ped["id"], {**RECUSAR, "motivo": "  Pedido   repetido da mesma conta "}, k)  # espaços normalizados: o mesmo corpo
    assert (r2.status_code, r2.json()) == (r1.status_code, r1.json()) and instantaneo(m) == antes


@pytest.mark.parametrize("outro", [
    {**APROVAR, "motivo": "Outro motivo qualquer"}, RECUSAR, {**RECUSAR, "motivoRecusa": "indicio_de_fraude"}])
def test_mesma_chave_com_outro_corpo_leva_422_chave_reutilizada(m, fin, ped, outro):
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 200
    antes = instantaneo(m)
    r = decidir(fin, ped["id"], outro, k)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "chave_reutilizada" and instantaneo(m) == antes


def test_mesma_chave_em_outro_pedido_leva_422_chave_reutilizada(m, fin, ped):
    outra = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="12345678901")
    outro_id = semear_pedido(m, outra)
    k = chave()
    assert decidir(fin, ped["id"], RECUSAR, k).status_code == 200
    r = decidir(fin, outro_id, RECUSAR, k)
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "chave_reutilizada"
    assert pedido(m, outro_id)["situacao"] == "em_analise"


def test_a_chave_e_por_pessoa_outra_pessoa_com_a_mesma_chave_nao_reaproveita(m, fin, ped):
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 200
    outra = m.http("admin", "suporte", novo=True)
    m.reautenticar(outra)
    r = decidir(outra, ped["id"], APROVAR, k)  # é uma chave nova para ela: vai ao pedido e acha o pedido já decidido
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "ja_decidido"
    assert m.asaas.tentativas_estorno == ["pay_1"]


def test_chave_em_curso_leva_409_em_andamento(m, fin, ped):
    k = chave()
    m.banco.executar("INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em) VALUES (?,?,?,?,?,?,?)",
                     fin.membro_id, k, "x", decisao_reembolso.hash_do_pedido(ped["id"], {"acao": "aprovar", "motivo": APROVAR["motivo"], "motivoRecusa": None}),
                     "em_curso", time.time(), time.time())
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "em_andamento"
    assert m.asaas.chamadas == 0 and pedido(m, ped["id"])["situacao"] == "em_analise" and sem_decisao(pedido(m, ped["id"]))


def test_a_resposta_guardada_nao_leva_dado_pessoal(m, fin, ped):
    ks = [chave(), chave()]
    decidir(fin, ped["id"], APROVAR, ks[0])
    outra = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="12345678901")
    decidir(fin, semear_pedido(m, outra), RECUSAR, ks[1])
    for l in m.banco.todos("SELECT * FROM equipe_idempotencia"):
        bruto = json.dumps(l, default=str).lower()
        for proibido in ("ana", "bia", "@", "exemplo", APROVAR["motivo"].lower(), RECUSAR["motivo"].lower(), "12345678900", "sub_ana"):
            assert proibido not in bruto, (proibido, l)
        assert set(json.loads(l["resposta"])) == {"pedido"} and set(json.loads(l["resposta"])["pedido"]) == {"id", "situacao"}


# ------------------------------------------------------------------------------------------------ estado do pedido

def test_pedido_ja_decidido_leva_409_ja_decidido_e_nao_deixa_chave(m, fin, ped):
    assert decidir(fin, ped["id"], RECUSAR).status_code == 200
    k = chave()
    antes = instantaneo(m)
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "ja_decidido"
    assert linha_chave(m, fin, k) is None and m.asaas.chamadas == 0
    assert instantaneo(m)[:1] == antes[:1]


@pytest.mark.parametrize("estado", ["em_curso", "nao_confirmado"])
def test_pedido_com_decisao_em_curso_leva_409_em_andamento(m, fin, estado):
    c = semear_cliente(m, "caio", email="caio@exemplo.com.br", doc="12345678902")
    pid = semear_pedido(m, c, decisao_pendente="aprovar", decisao_estado=estado)
    antes = pedido(m, pid)
    r = decidir(fin, pid, APROVAR)
    assert r.status_code == 409 and r.json()["detail"]["codigo"] == "em_andamento"
    assert pedido(m, pid) == antes and m.asaas.chamadas == 0 and m.auditoria() == []


def test_pedido_externo_ja_decidido_leva_409(m, fin):
    c = semear_cliente(m, "caio", email="caio@exemplo.com.br", doc="12345678902")
    pid = semear_pedido(m, c, situacao="aprovado", origem="externo", decidido_em="2026-12-05 10:00:00", decidido_por_tipo="sistema",
                        decidido_por_id="webhook_asaas", feedback=None)
    assert decidir(fin, pid, APROVAR).status_code == 409


# ------------------------------------------------------------------------------------------------ Asaas: os três resultados

def test_falha_certa_antes_do_primeiro_estorno_volta_para_para_decidir_com_502(m, fin, ped):
    m.asaas.plano_estorno = [("antes", recusa_certa())]
    k = chave()
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 502 and r.json()["detail"]["codigo"] == "asaas_recusou" and r.json()["detail"]["mensagem"]
    assert m.asaas.estornos == [] and m.asaas.cancelamentos == []
    p = pedido(m, ped["id"])
    assert p["situacao"] == "em_analise" and sem_decisao(p)
    assert assinatura(m, ped["cliente"])["status_acesso"] == assinaturas.EM_ANALISE  # segue em análise, acesso suspenso
    assert acoes_auditadas(m) == ["reembolso_decisao_iniciada", "reembolso_estorno_falhou"]
    l = linha_chave(m, fin, k)
    assert l["estado"] == "sem_efeito" and l["status_http"] == 502 and json.loads(l["resposta"]) == r.json()
    assert fin.get(f"{P}/reembolsos").json()["contagens"] == {"paraDecidir": 1, "emAnalise": 0, "decididos": 0, "vencidos": 0}
    assert m.banco.todos("SELECT id FROM emails_saida") == []  # nada foi decidido: nenhum e-mail ao cliente


def test_falha_certa_repetida_com_a_mesma_chave_devolve_o_mesmo_502_sem_chamar_o_asaas(m, fin, ped):
    m.asaas.plano_estorno = [("antes", recusa_certa())]
    k = chave()
    r1 = decidir(fin, ped["id"], APROVAR, k)
    tentativas = list(m.asaas.tentativas_estorno), m.asaas.chamadas
    r2 = decidir(fin, ped["id"], APROVAR, k)
    assert (r2.status_code, r2.json()) == (r1.status_code, r1.json()) and (m.asaas.tentativas_estorno, m.asaas.chamadas) == (tentativas[0], tentativas[1])


def test_depois_da_falha_certa_uma_chave_nova_decide_normalmente(m, fin, ped):
    m.asaas.plano_estorno = [("antes", recusa_certa())]
    assert decidir(fin, ped["id"], APROVAR).status_code == 502
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 200 and m.asaas.estornos == ["pay_1"] and pedido(m, ped["id"])["situacao"] == "aprovado"


def test_asaas_fora_do_ar_na_leitura_e_falha_certa(m, fin, ped):
    m.asaas.falha = AsaasError(503, [{"code": "asaas_indisponivel", "description": "Fora do ar."}], ambiguo=False)
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 502 and r.json()["detail"]["codigo"] == "asaas_recusou"
    assert m.asaas.tentativas_estorno == [] and sem_decisao(pedido(m, ped["id"]))


def test_resposta_torta_do_asaas_na_leitura_e_falha_certa_e_nao_estorna(m, fin, ped):
    m.asaas.cobrancas = [{"id": 7, "status": "RECEIVED"}]  # id que não é texto numa cobrança paga
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 502 and m.asaas.tentativas_estorno == [] and sem_decisao(pedido(m, ped["id"]))


def test_a_mensagem_do_502_nao_repete_o_texto_do_asaas(m, fin, ped):
    m.asaas.plano_estorno = [("antes", AsaasError(422, [{"code": "x", "description": "SEGREDO-DO-ASAAS ana@exemplo.com.br"}], ambiguo=False))]
    r = decidir(fin, ped["id"], APROVAR)
    assert "SEGREDO-DO-ASAAS" not in r.text and "ana@" not in r.text


def test_tempo_esgotado_depois_do_estorno_leva_202_nao_confirmado_e_nada_se_repete(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    k = chave()
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 202 and r.json() == {"codigo": "nao_confirmado"}
    p = pedido(m, ped["id"])
    assert p["situacao"] == "em_analise" and p["decisao_pendente"] == "aprovar" and p["decisao_estado"] == "nao_confirmado"
    assert p["decisao_chave"] == k and p["decisao_por_equipe"] == fin.membro_id and p["decisao_iniciada_em"]
    assert m.asaas.estornos == ["pay_1"] and m.asaas.tentativas_estorno == ["pay_1"] and m.asaas.cancelamentos == []  # nada repetido sozinho
    assert acoes_auditadas(m) == ["reembolso_decisao_iniciada", "reembolso_nao_confirmado"]
    assert linha_chave(m, fin, k)["estado"] == "nao_confirmado" and linha_chave(m, fin, k)["status_http"] == 202
    # a aba "Em análise" mostra o pedido como não confirmado
    em_analise = fin.get(f"{P}/reembolsos", params={"aba": "em_analise"}).json()["itens"]
    assert [(i["id"], i["decisaoEstado"]) for i in em_analise] == [(ped["id"], "nao_confirmado")]
    assert assinatura(m, ped["cliente"])["status_acesso"] == assinaturas.EM_ANALISE
    assert m.banco.todos("SELECT id FROM emails_saida") == []


def test_com_decisao_nao_confirmada_outra_chave_leva_409_em_andamento_e_nao_estorna(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    assert decidir(fin, ped["id"], APROVAR).status_code == 202
    for corpo in (APROVAR, RECUSAR):
        r = decidir(fin, ped["id"], corpo)
        assert r.status_code == 409 and r.json()["detail"]["codigo"] == "em_andamento"
    assert m.asaas.tentativas_estorno == ["pay_1"]


def test_5xx_numa_escrita_e_ambiguo_mesmo_sem_estorno_aceito(m, fin, ped):
    m.asaas.plano_estorno = [("antes", AsaasError(500, [{"code": "http_500", "description": "erro"}], ambiguo=True))]
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 202 and pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"


def test_falha_certa_depois_de_um_estorno_aceito_e_parcial_e_leva_202(m, fin, ped):
    m.asaas.pagas(2)
    m.asaas.plano_estorno = [("ok", None), ("antes", recusa_certa())]
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 202 and r.json() == {"codigo": "nao_confirmado"}
    assert m.asaas.estornos == ["pay_1"] and m.asaas.tentativas_estorno == ["pay_1", "pay_2"] and m.asaas.cancelamentos == []
    assert pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"


def test_falha_no_cancelamento_depois_dos_estornos_e_nao_confirmada(m, fin, ped):
    m.asaas.falha_cancelamento = AsaasError(500, [{"code": "http_500", "description": "erro"}], ambiguo=True)
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 202 and m.asaas.estornos == ["pay_1"] and pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"


def test_falha_certa_no_cancelamento_sem_nenhuma_cobranca_paga_nao_tem_efeito(m, fin, ped):
    m.asaas.cobrancas = [{"id": "pay_p", "status": "PENDING", "value": 59.9, "dueDate": "2026-12-05", "billingType": "PIX"}]
    m.asaas.falha_cancelamento = AsaasError(422, [{"code": "x", "description": "x"}], ambiguo=False)
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 502 and m.asaas.tentativas_estorno == [] and sem_decisao(pedido(m, ped["id"]))


def test_sem_cobranca_paga_aprova_e_cancela_a_assinatura(m, fin, ped):
    m.asaas.cobrancas = [{"id": "pay_p", "status": "PENDING", "value": 59.9, "dueDate": "2026-12-05", "billingType": "PIX"}]
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 200 and m.asaas.tentativas_estorno == [] and m.asaas.cancelamentos == ["sub_ana"]


# ------------------------------------------------------------------------------------------------ reconciliação

def test_repetir_com_a_mesma_chave_reconcilia_e_conclui_quando_tudo_foi_estornado(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    r = decidir(fin, ped["id"], APROVAR, k)  # "Conferir de novo": o mesmo POST com a mesma chave
    assert r.status_code == 200 and r.json() == {"pedido": {"id": ped["id"], "situacao": "aprovado"}}
    assert m.asaas.tentativas_estorno == ["pay_1"]  # a conferência lê, não estorna
    assert m.asaas.cancelamentos == ["sub_ana"]  # e termina o que faltava (cancelar)
    p = pedido(m, ped["id"])
    assert p["situacao"] == "aprovado" and sem_decisao(p) and p["decidido_por_tipo"] == "equipe" and p["decidido_por_id"] == fin.membro_id
    assert assinatura(m, ped["cliente"])["status_acesso"] == "reembolsado"
    assert acoes_auditadas(m) == ["reembolso_decisao_iniciada", "reembolso_nao_confirmado", "reembolso_aprovado"]
    l = linha_chave(m, fin, k)
    assert l["estado"] == "concluido" and l["status_http"] == 200
    assert m.banco.um("SELECT COUNT(*) AS n FROM emails_saida")["n"] == 1
    again = decidir(fin, ped["id"], APROVAR, k)  # e a repetição seguinte devolve a resposta guardada
    assert (again.status_code, again.json()) == (r.status_code, r.json()) and m.asaas.chamadas == 2


def test_reconciliar_sem_nenhum_estorno_e_asaas_respondendo_volta_para_para_decidir(m, fin, ped):
    m.asaas.pagas(1)  # sem cobrança já estornada no histórico (ver o limite conhecido em `reconciliar`)
    m.asaas.plano_estorno = [("antes", sem_resposta())]  # ambíguo, mas o Asaas não fez nada
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 502 and r.json()["detail"]["codigo"] == "asaas_recusou"
    p = pedido(m, ped["id"])
    assert p["situacao"] == "em_analise" and sem_decisao(p) and m.asaas.estornos == [] and m.asaas.cancelamentos == []
    l = linha_chave(m, fin, k)
    assert l["estado"] == "sem_efeito" and l["status_http"] == 502
    assert acoes_auditadas(m)[-1] == "reembolso_estorno_falhou"
    assert fin.get(f"{P}/reembolsos").json()["contagens"]["paraDecidir"] == 1
    assert decidir(fin, ped["id"], APROVAR).status_code == 200  # e agora dá para decidir de novo, com chave nova


def test_reconciliar_parcial_continua_nao_confirmado(m, fin, ped):
    m.asaas.pagas(2)
    m.asaas.plano_estorno = [("ok", None), ("antes", recusa_certa())]
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 202 and r.json() == {"codigo": "nao_confirmado"}
    assert m.asaas.tentativas_estorno == ["pay_1", "pay_2"] and pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"
    assert linha_chave(m, fin, k)["estado"] == "nao_confirmado"


def test_reconciliar_com_o_asaas_fora_do_ar_continua_nao_confirmado(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    m.asaas.falha = AsaasError(503, [{"code": "asaas_indisponivel", "description": "x"}], ambiguo=False)
    r = decidir(fin, ped["id"], APROVAR, k)
    assert r.status_code == 202 and pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado" and m.asaas.cancelamentos == []
    m.asaas.falha = None
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 200  # quando o Asaas volta, a mesma chave conclui


def test_reconciliar_com_estorno_feito_mas_cancelamento_falhando_continua_nao_confirmado(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    m.asaas.falha_cancelamento = AsaasError(500, [{"code": "http_500", "description": "x"}], ambiguo=True)
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    assert pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"


def test_a_rotina_reconcilia_so_os_nao_confirmados_com_mais_de_2_minutos(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    agora = time.time()
    assert rotinas.reconciliar_reembolsos(m.banco, agora, m.asaas)["conferidos"] == 0  # recém-iniciado: espera
    assert pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", agora - 121, ped["id"])
    feito = rotinas.reconciliar_reembolsos(m.banco, agora, m.asaas)
    assert feito == {"conferidos": 1, "concluidos": 1, "sem_efeito": 0, "pendentes": 0}
    assert pedido(m, ped["id"])["situacao"] == "aprovado" and linha_chave(m, fin, k)["estado"] == "concluido"
    assert m.asaas.tentativas_estorno == ["pay_1"]  # a rotina nunca estorna
    assert rotinas.reconciliar_reembolsos(m.banco, agora, m.asaas)["conferidos"] == 0  # e repetir não faz nada
    r = decidir(fin, ped["id"], APROVAR, k)  # a pessoa que repete depois vê o resultado final
    assert r.status_code == 200 and r.json()["pedido"]["situacao"] == "aprovado"


def test_a_rotina_volta_para_para_decidir_o_que_nao_teve_efeito(m, fin, ped):
    m.asaas.pagas(1)
    m.asaas.plano_estorno = [("antes", sem_resposta())]
    k = chave()
    assert decidir(fin, ped["id"], APROVAR, k).status_code == 202
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", time.time() - 300, ped["id"])
    assert rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas) == {"conferidos": 1, "concluidos": 0, "sem_efeito": 1, "pendentes": 0}
    assert sem_decisao(pedido(m, ped["id"])) and linha_chave(m, fin, k)["estado"] == "sem_efeito"


def test_a_rotina_deixa_pendente_o_que_o_asaas_nao_deixa_concluir(m, fin, ped):
    m.asaas.pagas(2)
    m.asaas.plano_estorno = [("ok", None), ("antes", recusa_certa())]
    assert decidir(fin, ped["id"], APROVAR).status_code == 202
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", time.time() - 300, ped["id"])
    assert rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas) == {"conferidos": 1, "concluidos": 0, "sem_efeito": 0, "pendentes": 1}
    assert pedido(m, ped["id"])["decisao_estado"] == "nao_confirmado"


def test_a_rotina_sem_asaas_nao_faz_nada_e_esta_no_agendador(m, ped):
    assert rotinas.reconciliar_reembolsos(m.banco, time.time(), None) == {"sem_asaas": True}
    intervalo, _ = rotinas.ROTINAS["reconciliar_reembolsos"]
    assert intervalo > 61  # não muda o ritmo das outras rotinas nos testes de agendamento


def test_a_rotina_ignora_pedido_em_curso_e_sem_chave_registrada(m, fin):
    m.asaas.pagas(1)
    c = semear_cliente(m, "caio", email="caio@exemplo.com.br", doc="12345678902")
    em_curso = semear_pedido(m, c, decisao_pendente="aprovar", decisao_estado="em_curso")
    c2 = semear_cliente(m, "dora", email="dora@exemplo.com.br", doc="12345678903")
    sem_chave = semear_pedido(m, c2, decisao_pendente="aprovar", decisao_estado="nao_confirmado")  # sem linha em equipe_idempotencia
    feito = rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas)  # `pay_1` segue paga e nada foi estornado: volta para decidir
    assert feito == {"conferidos": 1, "concluidos": 0, "sem_efeito": 1, "pendentes": 0}
    assert pedido(m, em_curso)["decisao_estado"] == "em_curso" and sem_decisao(pedido(m, sem_chave))


def test_a_limpeza_apaga_chaves_com_mais_de_30_dias_e_so_elas(m):
    agora = time.time()
    for nome, idade in (("velha", 31 * 86400), ("limite", 29 * 86400), ("nova", 60)):
        m.banco.executar("INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em) VALUES ('m1',?,?,?,?,?,?)",
                         nome, "r", "h", "concluido", agora - idade, agora - idade)
    feito = rotinas.limpeza(m.banco, agora)
    assert feito["equipe_idempotencia"] == 1
    assert {l["chave"] for l in m.banco.todos("SELECT chave FROM equipe_idempotencia")} == {"limite", "nova"}


# ------------------------------------------------------------------------------------------------ auditoria na transação

def _falhar_auditoria(monkeypatch, *acoes: str):
    real = decisao_reembolso.auditar_em

    def falha(con, **kw):
        if kw["acao"] in acoes:
            raise RuntimeError("auditoria indisponível")
        return real(con, **kw)

    monkeypatch.setattr(decisao_reembolso, "auditar_em", falha)


@pytest.mark.parametrize("corpo", [APROVAR, RECUSAR], ids=["aprovar", "recusar"])
def test_falha_na_auditoria_da_intencao_nada_muda_e_o_asaas_nao_e_chamado(m, ped, monkeypatch, corpo):
    _falhar_auditoria(monkeypatch, "reembolso_decisao_iniciada")
    h = m.http("financeiro", "suporte", quieto=True)
    m.reautenticar(h)
    antes = instantaneo(m)
    k = chave()
    r = decidir(h, ped["id"], corpo, k)
    assert r.status_code == 500 and r.json()["detail"]["codigo"] == "erro_interno" and "auditoria" not in r.text
    assert m.asaas.chamadas == 0 and m.asaas.tentativas_estorno == [] and m.asaas.cancelamentos == []
    antes_sem_uso, depois = antes, instantaneo(m)
    assert depois == antes_sem_uso  # nem a chave, nem a intenção, nem a auditoria, nem o e-mail
    monkeypatch.undo()
    assert decidir(h, ped["id"], corpo, k).status_code == 200  # e a mesma chave ainda serve: não ficou reservada


def test_falha_na_auditoria_da_recusa_desfaz_a_intencao_e_a_recusa(m, ped, monkeypatch):
    _falhar_auditoria(monkeypatch, "reembolso_recusado")
    h = m.http("financeiro", "suporte", quieto=True)
    m.reautenticar(h)
    antes = instantaneo(m)
    r = decidir(h, ped["id"], RECUSAR)
    assert r.status_code == 500
    assert instantaneo(m) == antes and assinatura(m, ped["cliente"])["status_acesso"] == assinaturas.EM_ANALISE and m.asaas.chamadas == 0


def test_falha_na_auditoria_da_conclusao_depois_do_estorno_vira_nao_confirmado_nunca_perdido(m, ped, monkeypatch):
    _falhar_auditoria(monkeypatch, "reembolso_aprovado")
    h = m.http("financeiro", "suporte", quieto=True)
    m.reautenticar(h)
    k = chave()
    r = decidir(h, ped["id"], APROVAR, k)
    assert r.status_code == 202 and r.json() == {"codigo": "nao_confirmado"}  # o dinheiro saiu: não pode virar "nada aconteceu"
    p = pedido(m, ped["id"])
    assert p["situacao"] == "em_analise" and p["decisao_estado"] == "nao_confirmado" and m.asaas.estornos == ["pay_1"]
    assert linha_chave(m, h, k)["estado"] == "nao_confirmado"
    monkeypatch.undo()
    assert decidir(h, ped["id"], APROVAR, k).status_code == 200  # a conferência conclui com a auditoria de volta


# ------------------------------------------------------------------------------------------------ limite

def test_limite_de_20_decisoes_por_hora_leva_429_antes_de_qualquer_efeito(m, fin, ped):
    for _ in range(20):
        limites.consumir(m.banco, fin.membro_id, "decidir_reembolso")
    antes = instantaneo(m)
    r = decidir(fin, ped["id"], APROVAR)
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "limite_excedido"
    assert instantaneo(m)[:2] == antes[:2] and m.asaas.chamadas == 0
    assert [l["acao"] for l in m.auditoria()] == ["limite_excedido"]


def test_corpo_invalido_nao_gasta_limite(m, fin, ped):
    decidir(fin, ped["id"], {"acao": "aprovar", "motivo": "ab"})
    decidir(fin, ped["id"], APROVAR, None)
    assert m.banco.um("SELECT COUNT(*) AS n FROM equipe_uso")["n"] == 0


# ------------------------------------------------------------------------------------------------ o que existe: rotina, webhook, cliente

def test_webhook_payment_refunded_durante_a_decisao_nao_cria_pedido_externo_nem_muda_o_estado(m, ped):
    c = ped["cliente"]
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_pendente='aprovar', decisao_estado='em_curso', decisao_chave='k', decisao_iniciada_em=?,"
                     " decisao_por_equipe='m1' WHERE id = ?", time.time(), ped["id"])
    antes = (pedido(m, ped["id"]), assinatura(m, c))
    assinaturas.aplicar_evento(m.banco, "PAYMENT_REFUNDED", {"subscription": "sub_ana", "paymentDate": "2026-12-07"}, {})
    assert m.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso WHERE origem = 'externo'")["n"] == 0
    assert m.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso")["n"] == 1
    assert (pedido(m, ped["id"]), assinatura(m, c)) == antes


def test_aprovar_vencidos_ignora_pedido_com_decisao_pendente(m, ped):
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_pendente='aprovar', decisao_estado='nao_confirmado', decisao_chave='k', decisao_iniciada_em=?,"
                     " decisao_por_equipe='m1', prazo = '2026-12-01' WHERE id = ?", time.time(), ped["id"])
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 7)) == {"aprovados": 0, "falhas": 0}
    assert m.asaas.chamadas == 0 and m.asaas.tentativas_estorno == [] and pedido(m, ped["id"])["situacao"] == "em_analise"


def test_aprovar_vencidos_continua_aprovando_o_que_nao_tem_decisao_e_limpa_as_colunas(m, ped):
    m.banco.executar("UPDATE pedidos_reembolso SET prazo = '2026-12-01' WHERE id = ?", ped["id"])
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 7)) == {"aprovados": 1, "falhas": 0}
    p = pedido(m, ped["id"])
    assert p["situacao"] == "aprovado" and p["decidido_por_tipo"] == "sistema" and sem_decisao(p) and m.asaas.estornos == ["pay_1"]


def test_decidir_reembolso_da_rotina_nao_passa_por_cima_de_uma_decisao_da_equipe(m, fin, ped):
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    assert decidir(fin, ped["id"], APROVAR).status_code == 202
    ator = Ator("equipe", "e1", papel="financeiro", motivo="conferido")
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(m.banco, m.asaas, ator, ped["id"], aprovar=True)
    assert (e.value.status, e.value.codigo) == (409, "em_andamento")
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(m.banco, m.asaas, ator, ped["id"], aprovar=False, motivo_recusa="pedido_repetido")
    assert e.value.codigo == "em_andamento" and m.asaas.tentativas_estorno == ["pay_1"]


def test_decidir_reembolso_da_rotina_falha_certa_devolve_erro_do_cliente_e_o_pedido_segue_para_decidir(m, ped):
    m.asaas.plano_estorno = [("antes", AsaasError(422, [{"code": "invalid_action", "description": "Sem saldo."}], ambiguo=False))]
    with pytest.raises(ErroDeNegocio) as e:
        assinaturas.decidir_reembolso(m.banco, m.asaas, Ator("equipe", "e1", papel="financeiro", motivo="conferido"), ped["id"], aprovar=True)
    assert (e.value.status, e.value.codigo, str(e.value)) == (400, "invalid_action", "Sem saldo.")  # `erro_asaas`, como sempre
    p = pedido(m, ped["id"])
    assert p["situacao"] == "em_analise" and sem_decisao(p)
    assert assinaturas.decidir_reembolso(m.banco, m.asaas, Ator("equipe", "e1", papel="financeiro", motivo="conferido"), ped["id"], aprovar=True)  # tenta de novo


def test_decidir_reembolso_da_rotina_falha_ambigua_nao_e_repetida_pela_rotina(m, ped):
    m.banco.executar("UPDATE pedidos_reembolso SET prazo = '2026-12-01' WHERE id = ?", ped["id"])
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 7)) == {"aprovados": 0, "falhas": 1}
    p = pedido(m, ped["id"])
    assert p["decisao_estado"] == "nao_confirmado" and p["decisao_pendente"] == "aprovar" and p["decisao_chave"] is None
    assert assinaturas.aprovar_vencidos(m.banco, m.asaas, date(2026, 12, 8)) == {"aprovados": 0, "falhas": 0}
    assert m.asaas.tentativas_estorno == ["pay_1"]  # nada se repete sozinho
    # a reconciliação da rotina fecha o que o Asaas já fez (sem chave de idempotência para atualizar)
    m.banco.executar("UPDATE pedidos_reembolso SET decisao_iniciada_em = ? WHERE id = ?", time.time() - 300, ped["id"])
    assert rotinas.reconciliar_reembolsos(m.banco, time.time(), m.asaas)["concluidos"] == 1
    p = pedido(m, ped["id"])
    assert p["situacao"] == "aprovado" and p["decidido_por_tipo"] == "sistema" and sem_decisao(p)


def test_recusa_da_rotina_continua_igual_e_limpa_as_colunas(m, ped):
    r = assinaturas.decidir_reembolso(m.banco, m.asaas, Ator("equipe", "e1", papel="financeiro", motivo="conferido"), ped["id"], aprovar=False,
                                      motivo_recusa="pedido_repetido")
    assert r["pedido"]["situacao"] == "recusado" and sem_decisao(pedido(m, ped["id"])) and m.asaas.chamadas == 0
    assert assinatura(m, ped["cliente"])["status_acesso"] == "ativo"


# ------------------------------------------------------------------------------------------------ logs

def test_logs_sem_email_documento_motivo_nem_texto_do_cliente(m, fin, ped, caplog):
    caplog.set_level(logging.DEBUG)
    outra = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="12345678901")
    p2 = semear_pedido(m, outra)
    m.asaas.plano_estorno = [("antes", recusa_certa()), ("depois", sem_resposta())]
    decidir(fin, ped["id"], APROVAR)  # falha certa
    decidir(fin, p2, APROVAR)  # ambígua
    decidir(fin, p2, APROVAR, "lixo")
    log = caplog.text
    for proibido in ("ana@exemplo", "bia@exemplo", "12345678900", "12345678901", APROVAR["motivo"], RECUSAR["motivo"], "Texto do cliente"):
        assert proibido not in log, proibido


# ------------------------------------------------------------------------------------------------ contrato

def test_chaves_e_cabecalhos_das_respostas(m, fin, ped):
    m.asaas.plano_estorno = [("antes", recusa_certa())]
    r502 = decidir(fin, ped["id"], APROVAR)
    r200 = decidir(fin, ped["id"], APROVAR)
    m.asaas.pagas(1)
    c2 = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="12345678901")
    m.asaas.plano_estorno = [("depois", sem_resposta())]
    r202 = decidir(fin, semear_pedido(m, c2), APROVAR)
    assert (r502.status_code, r200.status_code, r202.status_code) == (502, 200, 202)
    assert set(r200.json()) == {"pedido"} and set(r200.json()["pedido"]) == {"id", "situacao"} and isinstance(r200.json()["pedido"]["id"], int)
    assert r202.json() == {"codigo": "nao_confirmado"}
    assert set(r502.json()) == {"detail"} and set(r502.json()["detail"]) == {"codigo", "mensagem"}
    for r in (r200, r202, r502):
        assert r.headers["cache-control"] == "no-store" and r.headers["x-robots-tag"] == "noindex, nofollow"
        assert r.headers["content-type"].split(";")[0] == "application/json" and r.headers["x-content-type-options"] == "nosniff"


def test_metodos_que_nao_sao_post_na_rota_da_decisao_levam_405(m, fin, ped):
    for metodo in ("GET", "PUT", "PATCH", "DELETE"):
        r = fin.request(metodo, f"{P}/reembolsos/{ped['id']}/decisao", json=APROVAR)
        assert r.status_code == 405 and r.headers["allow"] == "POST"
    assert pedido(m, ped["id"])["situacao"] == "em_analise"
