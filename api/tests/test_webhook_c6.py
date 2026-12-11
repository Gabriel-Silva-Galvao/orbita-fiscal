"""PLAN-015 C6 (A6-1..A6-8): webhook do Asaas com a situação lida no Asaas (Q-02 b, D-D), id reaplicável (QA-046) e evento antes da assinatura.

Banco real em arquivo temporário, API inteira (`create_app`) e o duplo do Asaas (sem rede). O corpo do evento só DISPARA a leitura; quem decide o
acesso é o estado lido no Asaas. Falha de leitura nunca libera acesso (L-06/L-14 são decisões do dono: vale a regra mais conservadora)."""
from __future__ import annotations

import copy
import itertools
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import migracoes, rotinas
from app.config import get_settings
from app.db import Banco
from app.main import create_app
from app.asaas_sim.store import Store
from app.servicos import assinaturas
from app.servicos.base import Ator
from tests.duplo_asaas import DuploAsaas

TOKEN = get_settings().asaas_webhook_token
CPF = "52998224725"
HOJE = date.today().isoformat()
_ids = itertools.count(1)


class Amb:
    def __init__(self, tmp_path):
        self.banco = Banco(str(tmp_path / "c6.db"))
        migracoes.aplicar(self.banco.con)
        self.duplo = DuploAsaas()
        self.asaas = self.duplo.cliente()
        self.app = create_app(store=Store(), banco=self.banco, asaas=self.asaas)
        self.http = TestClient(self.app, raise_server_exceptions=False)

    def assinar(self, uid="u1", forma="pix"):
        r = assinaturas.assinar(self.banco, self.asaas, Ator.cliente(uid), uid, f"{uid}@exemplo.com", nome="Fulana de Teste", cpf_cnpj=CPF,
                                plano="bronze", forma=forma)
        return r["assinatura_id"]

    def cobrancas(self, sid):
        return [p for p in self.duplo.cobrancas.values() if p["subscription"] == sid]

    def paga(self, pid, vencimento=None):
        p = self.duplo.cobrancas[pid]
        p.update(status="RECEIVED", paymentDate=HOJE)
        if vencimento:
            p["dueDate"] = vencimento

    def nova_cobranca(self, sid, status, vencimento, pago=False):
        modelo = copy.deepcopy(self.cobrancas(sid)[0])
        pid = f"pay_extra_{next(_ids)}"
        modelo.update(id=pid, status=status, dueDate=vencimento, deleted=False, paymentDate=HOJE if pago else None)
        self.duplo.cobrancas[pid] = modelo
        return pid

    def evento(self, nome, sid, eid=None, token=TOKEN, pid=None):
        corpo = {"id": eid or f"evt_c6_{next(_ids)}", "event": nome, "payment": {"id": pid, "subscription": sid, "paymentDate": HOJE}}
        headers = {"asaas-access-token": token} if token is not None else {}
        return self.http.post("/webhooks/asaas", json=corpo, headers=headers)

    def status(self, uid="u1"):
        return self.banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = ?", uid)["status_acesso"]

    def linha(self, eid):
        return self.banco.um("SELECT * FROM eventos_webhook WHERE id = ?", eid)

    def leituras(self):
        return len(self.duplo.requisicoes)


@pytest.fixture
def amb(tmp_path):
    return Amb(tmp_path)


def test_a6_1_falha_no_efeito_deixa_o_id_reaplicavel_e_o_reenvio_aplica(amb, monkeypatch):
    sid = amb.assinar()
    [c] = amb.cobrancas(sid)
    amb.paga(c["id"])
    real = assinaturas.mudar_status
    chamadas = []

    def quebra(*a, **k):
        chamadas.append(1)
        raise RuntimeError("falha injetada depois de gravar o id")

    monkeypatch.setattr(assinaturas, "mudar_status", quebra)
    r = amb.evento("PAYMENT_RECEIVED", sid, eid="evt_a61")
    assert r.status_code == 500 and chamadas
    assert amb.status() == "pendente"
    assert amb.linha("evt_a61")["situacao"] == "falhou"
    monkeypatch.setattr(assinaturas, "mudar_status", real)
    r2 = amb.evento("PAYMENT_RECEIVED", sid, eid="evt_a61")  # o Asaas reenvia o MESMO id
    assert r2.status_code == 200 and not r2.json().get("duplicado")
    assert amb.status() == "ativo" and amb.linha("evt_a61")["situacao"] == "aplicado"
    r3 = amb.evento("PAYMENT_RECEIVED", sid, eid="evt_a61")
    assert r3.json() == {"ok": True, "duplicado": True}


def test_a6_1_rotina_reaplica_o_evento_que_falhou(amb, monkeypatch):
    sid = amb.assinar()
    amb.paga(amb.cobrancas(sid)[0]["id"])
    real = assinaturas.mudar_status
    monkeypatch.setattr(assinaturas, "mudar_status", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert amb.evento("PAYMENT_RECEIVED", sid, eid="evt_rot").status_code == 500
    monkeypatch.setattr(assinaturas, "mudar_status", real)
    feito = rotinas.reaplicar_eventos_webhook(amb.banco, 1_000_000.0, asaas=amb.asaas)
    assert feito["aplicados"] == 1 and amb.status() == "ativo" and amb.linha("evt_rot")["situacao"] == "aplicado"


def test_a6_2_corpo_forjado_nao_libera_cobranca_pendente_no_asaas(amb):
    sid = amb.assinar(forma="boleto")
    r = amb.evento("PAYMENT_RECEIVED", sid)  # token certo (ou vazado), mas o Asaas diz que a cobrança está PENDING
    assert r.status_code == 200
    assert amb.status() == "pendente"
    assert amb.banco.um("SELECT primeira_paga_em FROM assinaturas WHERE usuario_id = 'u1'")["primeira_paga_em"] is None


def test_a6_2_evento_de_assinatura_de_outra_conta_nao_muda_a_conta_errada(amb):
    sid1 = amb.assinar("u1")
    amb.assinar("u2")
    amb.paga(amb.cobrancas(sid1)[0]["id"])
    assert amb.evento("PAYMENT_RECEIVED", sid1).status_code == 200
    assert amb.status("u1") == "ativo" and amb.status("u2") == "pendente"


def test_a6_3_evento_antes_da_assinatura_local_fica_pendente_e_e_aplicado_quando_ela_nasce(amb):
    # Corrida: o Asaas já criou e confirmou a assinatura (cartão) e o webhook chegou ANTES de `assinar` gravar a linha local.
    original = amb.asaas.criar_assinatura
    visto = {}

    def criar_e_disparar_antes_de_gravar(**corpo):
        sub = original(**corpo)
        [cob] = amb.cobrancas(sub["id"])
        amb.paga(cob["id"])
        r = amb.evento("PAYMENT_RECEIVED", sub["id"], eid="evt_a63")
        visto["resposta"] = r
        visto["linha"] = amb.linha("evt_a63")
        return sub

    amb.asaas.criar_assinatura = criar_e_disparar_antes_de_gravar
    sid = amb.assinar()
    assert visto["resposta"].status_code == 200 and visto["resposta"].json().get("pendente") is True
    assert visto["linha"]["situacao"] == "pendente" and visto["linha"]["subscription_id"] == sid
    assert amb.status() == "ativo"
    assert amb.linha("evt_a63")["situacao"] == "aplicado"


def test_a6_4_replay_responde_duplicado_sem_efeito_e_sem_nova_leitura(amb):
    sid = amb.assinar()
    amb.paga(amb.cobrancas(sid)[0]["id"])
    assert amb.evento("PAYMENT_RECEIVED", sid, eid="evt_a64").status_code == 200
    lidas = amb.leituras()
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'suspenso' WHERE usuario_id = 'u1'")
    r = amb.evento("PAYMENT_RECEIVED", sid, eid="evt_a64")
    assert r.json() == {"ok": True, "duplicado": True} and amb.status() == "suspenso" and amb.leituras() == lidas


@pytest.mark.parametrize("token", [None, "", "errado", TOKEN[:-1] + "x", TOKEN + "x", "token-antigo-que-ja-foi-trocado-0123456789"])
def test_a6_4_token_ausente_errado_ou_antigo_responde_401_e_nao_grava_nada(amb, token):
    sid = amb.assinar()
    lidas = amb.leituras()
    r = amb.evento("PAYMENT_RECEIVED", sid, eid="evt_tok", token=token)
    assert r.status_code == 401
    assert amb.banco.um("SELECT COUNT(*) AS n FROM eventos_webhook")["n"] == 0 and amb.leituras() == lidas


def test_a6_5_vencida_velha_nao_suspende_quem_pagou_a_cobranca_seguinte(amb):
    sid = amb.assinar()
    [c1] = amb.cobrancas(sid)
    c1["status"], c1["dueDate"] = "OVERDUE", "2026-10-01"
    amb.nova_cobranca(sid, "RECEIVED", "2026-11-01", pago=True)
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo', primeira_paga_em = '2026-10-01' WHERE usuario_id = 'u1'")
    assert amb.evento("PAYMENT_OVERDUE", sid, pid=c1["id"]).status_code == 200  # o evento velho chega atrasado
    assert amb.status() == "ativo"


def test_a6_5_vencida_atual_suspende_e_pagar_a_seguinte_reativa(amb):
    sid = amb.assinar()
    [c1] = amb.cobrancas(sid)
    amb.paga(c1["id"], "2026-10-01")
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo', primeira_paga_em = '2026-10-01' WHERE usuario_id = 'u1'")
    c2 = amb.nova_cobranca(sid, "OVERDUE", "2026-11-01")
    assert amb.evento("PAYMENT_OVERDUE", sid, pid=c2).status_code == 200 and amb.status() == "suspenso"
    amb.paga(c2)
    assert amb.evento("PAYMENT_RECEIVED", sid, pid=c2).status_code == 200 and amb.status() == "ativo"


def test_a6_5_chargeback_suspende_e_pagamento_de_outra_cobranca_nao_reativa(amb):
    # L-06 (decisão do dono pendente): a regra mais conservadora, disputa aberta nunca libera.
    sid = amb.assinar()
    [c1] = amb.cobrancas(sid)
    amb.paga(c1["id"], "2026-10-01")
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo', primeira_paga_em = '2026-10-01' WHERE usuario_id = 'u1'")
    c2 = amb.nova_cobranca(sid, "CHARGEBACK_REQUESTED", "2026-11-01")
    assert amb.evento("PAYMENT_CHARGEBACK_REQUESTED", sid, pid=c2).status_code == 200 and amb.status() == "suspenso"
    c3 = amb.nova_cobranca(sid, "RECEIVED", "2026-12-01", pago=True)
    assert amb.evento("PAYMENT_RECEIVED", sid, pid=c3).status_code == 200 and amb.status() == "suspenso"


@pytest.mark.parametrize("travado", ["cancelado", "reembolsado", "reembolso_em_analise"])
@pytest.mark.parametrize("nome", ["PAYMENT_RECEIVED", "PAYMENT_CONFIRMED", "PAYMENT_OVERDUE", "PAYMENT_DELETED"])
def test_a6_6_evento_atrasado_nao_mexe_em_estado_travado(amb, travado, nome):
    sid = amb.assinar()
    amb.paga(amb.cobrancas(sid)[0]["id"])
    amb.banco.executar("UPDATE assinaturas SET status_acesso = ? WHERE usuario_id = 'u1'", travado)
    assert amb.evento(nome, sid).status_code == 200
    assert amb.status() == travado


def test_a6_7_reembolso_parcial_nao_muda_o_acesso(amb):
    # Regra: só o reembolso TOTAL (cobrança REFUNDED) muda o acesso; o parcial segue no QA-106. O evento é gravado como `ignorado`.
    sid = amb.assinar()
    amb.paga(amb.cobrancas(sid)[0]["id"])
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo' WHERE usuario_id = 'u1'")
    lidas = amb.leituras()
    assert amb.evento("PAYMENT_PARTIALLY_REFUNDED", sid, eid="evt_parc").status_code == 200
    assert amb.status() == "ativo" and amb.linha("evt_parc")["situacao"] == "ignorado" and amb.leituras() == lidas


def test_a6_7_pagamento_removido_relê_o_estado(amb):
    sid = amb.assinar()
    amb.paga(amb.cobrancas(sid)[0]["id"])
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo' WHERE usuario_id = 'u1'")
    extra = amb.nova_cobranca(sid, "PENDING", "2027-01-01")
    amb.duplo.cobrancas[extra]["deleted"] = True
    assert amb.evento("PAYMENT_DELETED", sid, eid="evt_del").status_code == 200
    assert amb.status() == "ativo" and amb.linha("evt_del")["situacao"] == "aplicado"


def test_a6_7_assinatura_inativada_no_asaas_cancela(amb):
    sid = amb.assinar()
    amb.duplo.assinaturas[sid]["status"] = "INACTIVE"
    assert amb.evento("SUBSCRIPTION_INACTIVATED", sid, eid="evt_inat").status_code == 200
    assert amb.status() == "cancelado"


def test_a6_7_reembolso_total_externo_continua_registrado_e_reembolsa(amb):
    sid = amb.assinar()
    [c] = amb.cobrancas(sid)
    amb.paga(c["id"])
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo', primeira_paga_em = ? WHERE usuario_id = 'u1'", HOJE)
    c["status"] = "REFUNDED"
    assert amb.evento("PAYMENT_REFUNDED", sid).status_code == 200
    assert amb.status() == "reembolsado"
    assert amb.banco.um("SELECT COUNT(*) AS n FROM pedidos_reembolso WHERE origem = 'externo'")["n"] == 1


def test_a6_8_leitura_do_asaas_falha_responde_200_pendente_nada_liberado_e_a_rotina_reaplica(amb):
    sid = amb.assinar()
    [c] = amb.cobrancas(sid)
    amb.paga(c["id"])  # no Asaas está pago, mas a leitura falha (timeout) 3 vezes: 1 tentativa + 2 novas
    amb.duplo.programar("GET", r"/subscriptions/[^/]+", "timeout_antes", vezes=3)
    r = amb.evento("PAYMENT_RECEIVED", sid, eid="evt_a68")
    assert r.status_code == 200 and r.json().get("pendente") is True
    assert amb.status() == "pendente" and amb.linha("evt_a68")["situacao"] == "pendente"
    feito = rotinas.reaplicar_eventos_webhook(amb.banco, 1_000_000.0, asaas=amb.asaas)
    assert feito["aplicados"] == 1 and amb.status() == "ativo" and amb.linha("evt_a68")["situacao"] == "aplicado"


def test_a6_8_rotina_respeita_o_teto_de_tentativas(amb):
    sid = amb.assinar()
    amb.paga(amb.cobrancas(sid)[0]["id"])
    amb.duplo.programar("GET", r"/subscriptions/[^/]+", "http", vezes=1000, status=500)
    assert amb.evento("PAYMENT_RECEIVED", sid, eid="evt_teto").status_code == 200
    for i in range(rotinas.TETO_TENTATIVAS_WEBHOOK + 3):
        rotinas.reaplicar_eventos_webhook(amb.banco, 1_000_000.0 + i, asaas=amb.asaas)
    linha = amb.linha("evt_teto")
    assert linha["situacao"] in ("pendente", "falhou") and linha["tentativas"] <= rotinas.TETO_TENTATIVAS_WEBHOOK
    assert amb.status() == "pendente"


def test_a6_8_sem_asaas_a_rotina_nao_faz_nada():
    assert rotinas.reaplicar_eventos_webhook(None, 1.0, asaas=None) == {"sem_asaas": True}


def test_limpeza_apaga_eventos_aplicados_e_ignorados_antigos_e_guarda_os_pendentes(amb):
    agora = 1_900_000_000.0
    velho = "datetime(%r, 'unixepoch', '-100 days')" % agora
    for eid, sit in (("a", "aplicado"), ("i", "ignorado"), ("p", "pendente"), ("f", "falhou")):
        amb.banco.executar(f"INSERT INTO eventos_webhook (id, evento, situacao, recebido_em) VALUES (?, 'X', ?, {velho})", eid, sit)
    amb.banco.executar("INSERT INTO eventos_webhook (id, evento, situacao, recebido_em) VALUES ('novo', 'X', 'aplicado', datetime(?, 'unixepoch'))", agora)
    rotinas.limpeza(amb.banco, agora)
    assert {r["id"] for r in amb.banco.todos("SELECT id FROM eventos_webhook")} == {"p", "f", "novo"}
