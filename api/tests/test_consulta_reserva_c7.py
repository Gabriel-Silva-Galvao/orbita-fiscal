"""PLAN-015 C7 (A7-1..A7-4): consulta de reserva. Quando o webhook não chega (sem túnel), a API confere no Asaas ao abrir o Portal
(`GET /billing/assinatura`) e numa rotina (`reconciliar_assinaturas`), e grava a situação pela D-D (`situacao_asaas`).

Banco real em arquivo temporário, API inteira (`create_app`) e o duplo do Asaas (sem rede). A rotina SÓ lê e grava a situação: nunca cria,
cancela nem estorna (A7-4: nenhuma escrita POST/PUT/DELETE no Asaas)."""
from __future__ import annotations

import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import migracoes, rotinas
from app.asaas.client import AsaasClient
from app.asaas_sim.store import Store
from app.config import get_settings
from app.db import Banco
from app.main import create_app
from app.servicos import assinaturas, situacao_asaas
from app.servicos.base import Ator
from tests.conftest import entrar
from tests.duplo_asaas import DuploAsaas

CPF = "52998224725"
HOJE = date.today().isoformat()
SO_A_ASSINATURA = r"/subscriptions/[^/]+"  # GET da assinatura (a leitura da D-D); `fullmatch` no duplo


class Amb:
    def __init__(self, tmp_path):
        self.banco = Banco(str(tmp_path / "c7.db"))
        migracoes.aplicar(self.banco.con)
        self.duplo = DuploAsaas()
        self.asaas = self.duplo.cliente()
        self.app = create_app(store=Store(), banco=self.banco, asaas=self.asaas)
        self.http = TestClient(self.app, raise_server_exceptions=False)

    def assinar(self, uid="u1", forma="pix") -> str:
        entrar(self.http, self.banco, uid, f"{uid}@exemplo.com")
        r = assinaturas.assinar(self.banco, self.asaas, Ator.cliente(uid), uid, f"{uid}@exemplo.com", nome="Fulana de Teste", cpf_cnpj=CPF,
                                plano="bronze", forma=forma)
        return r["assinatura_id"]

    def paga(self, sid: str) -> None:
        for p in self.duplo.cobrancas.values():
            if p["subscription"] == sid:
                p.update(status="RECEIVED", paymentDate=HOJE)

    def status(self, uid="u1") -> str:
        return self.banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = ?", uid)["status_acesso"]

    def portal(self) -> dict:
        r = self.http.get("/billing/assinatura")
        assert r.status_code == 200, r.text
        return r.json()

    def leituras_da_assinatura(self) -> int:
        return sum(1 for q in self.duplo.requisicoes if q.metodo == "GET" and q.caminho.count("/") == 2 and q.caminho.startswith("/subscriptions/"))

    def escritas(self) -> int:
        return sum(1 for q in self.duplo.requisicoes if q.metodo in ("POST", "PUT", "DELETE"))


@pytest.fixture(autouse=True)
def _limpa_marcas():
    getattr(assinaturas, "_consultas_reserva", {}).clear()
    yield
    getattr(assinaturas, "_consultas_reserva", {}).clear()


@pytest.fixture
def amb(tmp_path):
    return Amb(tmp_path)


# ------------------------------------------------------------------------------------------------------------------ A7-1
def test_a7_1_portal_libera_pagamento_confirmado_sem_webhook(amb):
    sid = amb.assinar()
    assert amb.status() == "pendente"
    amb.paga(sid)  # o Asaas recebeu o pagamento; nenhum webhook chegou
    r = amb.portal()
    assert r["status_acesso"] == "ativo" and r["tem_acesso"] is True
    assert amb.status() == "ativo"
    assert amb.banco.um("SELECT primeira_paga_em FROM assinaturas WHERE usuario_id = 'u1'")["primeira_paga_em"] == HOJE


def test_a7_1_rotina_libera_pagamento_confirmado_sem_webhook(amb):
    sid = amb.assinar()
    amb.paga(sid)
    feito = rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert feito["aplicados"] == 1 and feito["falhas"] == 0
    assert amb.status() == "ativo"
    assert rotinas.reconciliar_assinaturas(None, 1.0, asaas=None) == {"sem_asaas": True}


def test_a7_1_simulacao_com_webhook_desligado_portal_libera(tmp_path):
    """O caminho do P2: simulação do Asaas com a entrega do webhook falhando (`Store(enviar=...)`), "Simular pagamento" e abrir o Portal."""
    settings = get_settings()
    store = Store(enviar=lambda *_: 500)
    banco = Banco(str(tmp_path / "sim.db"))
    app = create_app(store=store, banco=banco, asaas=None)
    http = TestClient(app)
    app.state.asaas = AsaasClient("http://testserver/asaas-sim/v3", settings.asaas_api_key, http=http)
    entrar(http, banco)
    r = http.post("/billing/assinatura", json={"nome": "Teste Silva", "cpf_cnpj": "529.982.247-25", "plano": "bronze", "forma": "pix"})
    assert r.status_code == 201, r.text
    assert http.post("/billing/assinatura/simular-pagamento").status_code == 200
    assert any(e["event"] == "PAYMENT_RECEIVED" for e in store.eventos) and store.entregas and all(x["status"] == 500 for x in store.entregas)
    assert banco.um("SELECT COUNT(*) AS n FROM eventos_webhook")["n"] == 0  # nenhum webhook chegou
    got = http.get("/billing/assinatura").json()
    assert got["status_acesso"] == "ativo" and got["tem_acesso"] is True


def test_a7_1_flag_de_desenvolvimento_desliga_a_entrega_do_webhook_da_simulacao(tmp_path, monkeypatch):
    """P2: `ASAAS_SIM_WEBHOOK_PAUSADO=true` cadastra o webhook interrompido; padrão desligado (entrega normal)."""
    settings = get_settings()
    assert settings.asaas_sim_webhook_pausado is False
    for pausado in (False, True):
        monkeypatch.setattr(settings, "asaas_sim_webhook_pausado", pausado)
        store = Store(enviar=lambda *_: 200)
        create_app(store=store, banco=Banco(str(tmp_path / f"p{pausado}.db")), asaas=None)
        [wh] = store.webhooks.values()
        assert wh["interrupted"] is pausado
        cus = store.criar_cliente({"name": "A", "cpfCnpj": CPF})["id"]
        store.criar_assinatura({"customer": cus, "billingType": "PIX", "value": 50, "nextDueDate": HOJE, "cycle": "MONTHLY"})
        [pid] = [p["id"] for p in store.cobrancas.values()]
        store.confirmar_no_sandbox(pid)
        assert any(e["event"] == "PAYMENT_RECEIVED" for e in store.eventos)  # o evento nasce sempre (aparece em /_eventos)
        assert bool(store.entregas) is (not pausado)  # mas só é entregue com a flag desligada


# ------------------------------------------------------------------------------------------------------------------ A7-2
def test_a7_2_asaas_fora_nada_muda_e_o_portal_mostra_o_de_sempre(amb):
    sid = amb.assinar()
    amb.paga(sid)
    amb.duplo.programar("GET", SO_A_ASSINATURA, "http", vezes=99, status=503)
    r = amb.portal()
    assert r["status_acesso"] == "pendente" and r["tem_acesso"] is False
    assert amb.status() == "pendente"
    assert amb.banco.um("SELECT COUNT(*) AS n FROM historico_conta WHERE acao = 'situacao_da_assinatura'")["n"] == 0
    feito = rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert feito["aplicados"] == 0 and feito["falhas"] >= 1
    assert amb.status() == "pendente"


@pytest.mark.parametrize("travado", ["cancelado", "reembolsado", "reembolso_em_analise"])
def test_a7_2_travados_nunca_sao_mexidos_pelo_portal_nem_pela_rotina(amb, travado):
    sid = amb.assinar()
    amb.paga(sid)
    amb.banco.executar("UPDATE assinaturas SET status_acesso = ? WHERE usuario_id = 'u1'", travado)
    amb.portal()
    assert amb.status() == travado
    rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert amb.status() == travado
    assert amb.banco.um("SELECT COUNT(*) AS n FROM historico_conta WHERE acao = 'situacao_da_assinatura'")["n"] == 0


def test_a7_2_portal_nao_rebaixa_nem_libera_quando_nada_foi_pago(amb):
    amb.assinar()
    assert amb.portal()["status_acesso"] == "pendente"
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'ativo' WHERE usuario_id = 'u1'")
    assert amb.portal()["status_acesso"] == "ativo"  # derivada `pendente` = não decide, nunca rebaixa


# ------------------------------------------------------------------------------------------------------------------ A7-3
def test_a7_3_duas_leituras_do_portal_em_menos_de_30s_fazem_uma_chamada_ao_asaas(amb, monkeypatch):
    agora = [1000.0]
    monkeypatch.setattr(assinaturas, "_relogio", lambda: agora[0])
    amb.assinar()
    base = amb.leituras_da_assinatura()  # o próprio `assinar` já leu uma vez (D-D); o Portal conta a partir daqui
    amb.portal()
    amb.portal()
    assert amb.leituras_da_assinatura() == base + 1
    agora[0] += assinaturas.INTERVALO_CONSULTA_RESERVA - 1
    amb.portal()
    assert amb.leituras_da_assinatura() == base + 1
    agora[0] += 2
    amb.portal()
    assert amb.leituras_da_assinatura() == base + 2


def test_a7_3_o_limite_e_por_conta(amb):
    amb.assinar("u1")
    amb.assinar("u2")
    base = amb.leituras_da_assinatura()
    amb.portal()  # o cliente HTTP ficou com a sessão da u2
    entrar(amb.http, amb.banco, "u1", "u1@exemplo.com")
    amb.portal()  # outra conta: não é barrada pela marca da u2
    amb.portal()
    assert amb.leituras_da_assinatura() == base + 2


def test_a7_3_pulou_a_leitura_o_portal_mostra_o_de_sempre(amb, monkeypatch):
    monkeypatch.setattr(assinaturas, "_relogio", lambda: 1000.0)
    sid = amb.assinar()
    assert amb.portal()["status_acesso"] == "pendente"
    amb.paga(sid)
    r = amb.portal()  # dentro dos 30 s: não consulta, mas o resto do Portal continua igual (cobranças lidas como sempre)
    assert r["status_acesso"] == "pendente" and r["cobrancas"][0]["status"] == "RECEIVED"


def test_a7_3_a_rotina_respeita_o_teto_por_rodada_e_vai_das_mais_antigas(amb, monkeypatch):
    monkeypatch.setattr(situacao_asaas, "LIMITE_POR_RODADA", 2)
    sids = {}
    for i in range(1, 6):
        uid = f"u{i}"
        sids[uid] = amb.assinar(uid)
        amb.paga(sids[uid])
        amb.banco.executar("UPDATE assinaturas SET criada_em = ? WHERE usuario_id = ?", f"2026-01-0{i}", uid)
    base = amb.leituras_da_assinatura()
    feito = rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert feito["aplicados"] == 2
    assert amb.leituras_da_assinatura() == base + 2
    assert [amb.status(f"u{i}") for i in range(1, 6)] == ["ativo", "ativo", "pendente", "pendente", "pendente"]
    rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert [amb.status(f"u{i}") for i in range(1, 6)] == ["ativo"] * 4 + ["pendente"]


def test_a7_3_a_rotina_esta_na_lista_a_cada_10_minutos():
    intervalo, funcao = rotinas.ROTINAS["reconciliar_assinaturas"]
    assert intervalo == 600 and funcao is not None


# ------------------------------------------------------------------------------------------------------------------ A7-4
def _intencoes(banco, uid="u1"):
    return banco.todos("SELECT * FROM cobranca_intencoes WHERE usuario_id = ? ORDER BY criada_em, id", uid)


def test_a7_4_rotina_fecha_incerta_achada_adotando_e_sem_efeito_quando_nao_achou(amb):
    amb.duplo.programar("POST", r"/subscriptions", "timeout_depois")
    with pytest.raises(Exception):
        assinaturas.assinar(amb.banco, amb.asaas, Ator.cliente("u1"), "u1", "u1@exemplo.com", nome="Fulana de Teste", cpf_cnpj=CPF,
                            plano="bronze", forma="pix")
    assert [i["estado"] for i in _intencoes(amb.banco)] == ["incerta"]
    (criada,) = [s for s in amb.duplo.assinaturas.values() if not s["deleted"]]
    assert amb.banco.um("SELECT * FROM assinaturas WHERE usuario_id = 'u1'") is None
    antes = amb.escritas()

    # recém-criada (menos de 2 min): ainda não mexe
    assert rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)["aplicados"] == 0
    assert [i["estado"] for i in _intencoes(amb.banco)] == ["incerta"]

    rotinas.reconciliar_assinaturas(amb.banco, time.time() + 180, asaas=amb.asaas)
    assert [i["estado"] for i in _intencoes(amb.banco)] == ["concluida"]
    assert _intencoes(amb.banco)[0]["subscription_id"] == criada["id"]
    assert amb.banco.um("SELECT subscription_id FROM assinaturas WHERE usuario_id = 'u1'")["subscription_id"] == criada["id"]
    assert len([s for s in amb.duplo.assinaturas.values() if not s["deleted"]]) == 1  # nada criado a mais
    assert amb.escritas() == antes  # só leu

    # outra conta: intenção `em_curso` velha e nada no Asaas -> `sem_efeito`
    from app.servicos import intencoes_cobranca as ic

    iid = ic.criar(amb.banco, "u2", "bronze", "pix")
    amb.banco.executar("UPDATE cobranca_intencoes SET atualizada_em = ? WHERE id = ?", time.time() - 600, iid)
    rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert [i["estado"] for i in _intencoes(amb.banco, "u2")] == ["sem_efeito"]
    assert amb.escritas() == antes


def test_a7_4_rotina_fecha_evento_falhou_e_nunca_escreve_no_asaas(amb):
    sid = amb.assinar()
    amb.paga(sid)
    amb.banco.executar(
        "INSERT INTO eventos_webhook (id, evento, situacao, subscription_id, atualizado_em, tentativas) VALUES ('evt_c7', 'PAYMENT_RECEIVED', 'falhou', ?, ?, 1)",
        sid, time.time() - 600,
    )
    antes = amb.escritas()
    feito = rotinas.reconciliar_assinaturas(amb.banco, time.time(), asaas=amb.asaas)
    assert feito["aplicados"] >= 1 and feito["falhas"] == 0
    assert amb.banco.um("SELECT situacao FROM eventos_webhook WHERE id = 'evt_c7'")["situacao"] == "aplicado"
    assert amb.status() == "ativo"
    assert amb.escritas() == antes  # nenhum POST/PUT/DELETE novo


def test_a7_4_nunca_cria_cancela_nem_estorna(amb):
    """Todos os estados juntos: a rotina não faz nenhuma escrita no Asaas, mesmo com pagamento, intenção velha e evento pendente."""
    sid = amb.assinar()
    amb.paga(sid)
    amb.assinar("u2")
    amb.banco.executar("UPDATE assinaturas SET status_acesso = 'reembolso_em_analise' WHERE usuario_id = 'u2'")
    antes = amb.escritas()
    rotinas.reconciliar_assinaturas(amb.banco, time.time() + 600, asaas=amb.asaas)
    assert amb.escritas() == antes
    assert not [q for q in amb.duplo.requisicoes[-20:] if q.metodo in ("POST", "PUT", "DELETE") and "/refund" in q.caminho]
