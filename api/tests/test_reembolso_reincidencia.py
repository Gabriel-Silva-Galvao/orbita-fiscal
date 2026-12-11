"""PLAN-005 / C2 (ARES-SEC-021): o segundo pedido de reembolso vai para a equipe, não para a aprovação por prazo.

Decisão do dono (01/12/2026): "segundo pedido de reembolso vai para a equipe". Se já existe um pedido APROVADO da mesma
conta, ou de outra conta com o mesmo CPF/CNPJ (em `assinantes`, comparado por JOIN), o novo pedido nasce com
`revisao_manual = 1`: continua `em_analise` (acesso suspenso), mas `aprovar_vencidos` o ignora. Ninguém é recusado e a
resposta ao cliente é idêntica à de um pedido comum: nada sinaliza que "este CPF já teve reembolso".

Limite conhecido (registrado, não corrigido): conta nova com OUTRO CPF continua sendo aprovada por prazo.
"""
from __future__ import annotations

import itertools
from datetime import date, timedelta
from email import message_from_bytes, policy

from app.config import get_settings
from app.servicos import assinaturas
from app.servicos.base import Ator
from tests.conftest import entrar
from tests.test_billing import CARTAO

TOKEN = get_settings().asaas_webhook_token
FIN = Ator("equipe", "e1", papel="financeiro", motivo="conferido")
CPF_A = "529.982.247-25"
CPF_B = "111.444.777-35"
_ids = itertools.count(1)


def _assinar_no_cartao(http, cpf: str = CPF_A, nome: str = "Teste Silva"):
    corpo = {"nome": nome, "cpf_cnpj": cpf, "plano": "prata", "forma": "cartao", "cartao": CARTAO}
    r = http.post("/billing/assinatura", json=corpo)
    assert r.status_code == 201, r.text
    return r


def _pedir(http):
    r = http.post("/billing/assinatura/reembolso", json={"motivo": "caro"})
    assert r.status_code == 202, r.text
    return r


def _id_do_ultimo_pedido(banco, uid: str) -> int:
    return banco.um("SELECT id FROM pedidos_reembolso WHERE usuario_id = ? ORDER BY id DESC LIMIT 1", uid)["id"]


def _aprovar(http, banco, pedido_id: int) -> None:
    assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pedido_id, aprovar=True)


def _conta_com_reembolso_aprovado(http, banco, uid: str, email: str, cpf: str = CPF_A) -> int:
    """Cria a conta, assina no cartão, pede o reembolso e a equipe aprova. Devolve o id do pedido aprovado."""
    entrar(http, banco, uid, email)
    _assinar_no_cartao(http, cpf)
    _pedir(http)
    pid = _id_do_ultimo_pedido(banco, uid)
    _aprovar(http, banco, pid)
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = ?", uid)["status_acesso"] == "reembolsado"
    return pid


def _segundo_pedido_da_mesma_conta(api):
    """u1 tem um reembolso aprovado, assina de novo no cartão e pede outro. Devolve (http, banco, resposta, id do pedido)."""
    http, _, banco = api
    _conta_com_reembolso_aprovado(http, banco, "u1", "ana@exemplo.com")
    _assinar_no_cartao(http)
    resposta = _pedir(http)
    return http, banco, resposta, _id_do_ultimo_pedido(banco, "u1")


def _dias_depois_do_prazo(banco, pedido_id: int) -> date:
    return date.fromisoformat(banco.um("SELECT prazo FROM pedidos_reembolso WHERE id = ?", pedido_id)["prazo"]) + timedelta(days=1)


def _evento(http, nome: str, sid: str):
    from tests.test_reembolso_historico import _estornar_no_asaas  # PLAN-015 C6 (Q-02 b): o reembolso tem de existir no Asaas

    _estornar_no_asaas(http, nome, sid)
    return http.post(
        "/webhooks/asaas",
        json={"id": f"evt_reinc_{next(_ids)}", "event": nome, "payment": {"subscription": sid, "paymentDate": "2026-11-30"}},
        headers={"asaas-access-token": TOKEN},
    )


def _emails_de_recebimento(banco) -> list[dict]:
    """Os e-mails 'Recebemos seu pedido', do mais antigo ao mais novo, com o assunto e o texto já decodificados."""
    linhas = banco.todos("SELECT assunto, mensagem FROM emails_saida WHERE tipo = 'reembolso' AND assunto LIKE 'Recebemos%' ORDER BY id")
    return [
        {"assunto": linha["assunto"], "texto": message_from_bytes(linha["mensagem"], policy=policy.default).get_content()}
        for linha in linhas
    ]


# ---------- segundo pedido da MESMA conta ----------
def test_segundo_reembolso_da_mesma_conta_nao_e_aprovado_por_prazo(api):
    http, banco, _, pid = _segundo_pedido_da_mesma_conta(api)
    asaas = http.app.state.asaas

    assert assinaturas.aprovar_vencidos(banco, asaas, _dias_depois_do_prazo(banco, pid)) == {"aprovados": 0, "falhas": 0}
    p = banco.um("SELECT situacao, decidido_em FROM pedidos_reembolso WHERE id = ?", pid)
    assert p == {"situacao": "em_analise", "decidido_em": None}
    # o acesso continua suspenso e nada foi estornado de novo
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u1'")["status_acesso"] == "reembolso_em_analise"
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1


def test_a_equipe_ainda_decide_o_pedido_em_revisao_manual(api):
    http, banco, _, pid = _segundo_pedido_da_mesma_conta(api)
    asaas = http.app.state.asaas
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1

    r = assinaturas.decidir_reembolso(banco, asaas, FIN, pid, aprovar=True)
    assert len(r["cobrancas_estornadas"]) == 1
    assert banco.um("SELECT situacao, decidido_por_tipo FROM pedidos_reembolso WHERE id = ?", pid) == {"situacao": "aprovado", "decidido_por_tipo": "equipe"}
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u1'")["status_acesso"] == "reembolsado"


def test_a_equipe_pode_recusar_o_pedido_em_revisao_manual_e_o_acesso_volta(api):
    http, banco, _, pid = _segundo_pedido_da_mesma_conta(api)
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1
    assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, pid, aprovar=False, motivo_recusa="indicio_de_fraude")
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u1'")["status_acesso"] == "ativo"
    assert banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", pid)["situacao"] == "recusado"


# ---------- mesmo CPF em OUTRA conta ----------
def test_reembolso_de_outra_conta_com_o_mesmo_cpf_vai_para_a_equipe(api):
    http, _, banco = api
    _conta_com_reembolso_aprovado(http, banco, "u1", "ana@exemplo.com", CPF_A)

    entrar(http, banco, "u2", "outra@exemplo.com")
    _assinar_no_cartao(http, "52998224725")  # mesmo CPF, só sem a pontuação
    _pedir(http)
    pid = _id_do_ultimo_pedido(banco, "u2")

    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, _dias_depois_do_prazo(banco, pid)) == {"aprovados": 0, "falhas": 0}
    assert banco.um("SELECT situacao FROM pedidos_reembolso WHERE id = ?", pid)["situacao"] == "em_analise"
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u2'")["status_acesso"] == "reembolso_em_analise"
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1


def test_o_cpf_e_comparado_mesmo_com_formatacao_diferente_no_banco(api):
    """A comparação é por JOIN em `assinantes.cpf_cnpj`; um valor gravado com pontuação (bancos antigos) também casa."""
    http, _, banco = api
    _conta_com_reembolso_aprovado(http, banco, "u1", "ana@exemplo.com", CPF_A)
    banco.executar("UPDATE assinantes SET cpf_cnpj = ? WHERE usuario_id = 'u1'", CPF_A)  # '529.982.247-25'

    entrar(http, banco, "u2", "outra@exemplo.com")
    _assinar_no_cartao(http, "52998224725")
    _pedir(http)
    pid = _id_do_ultimo_pedido(banco, "u2")
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1
    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, _dias_depois_do_prazo(banco, pid)) == {"aprovados": 0, "falhas": 0}


def test_reembolso_externo_aprovado_do_mesmo_cpf_tambem_conta(api):
    """Reembolso feito direto no painel do Asaas (origem 'externo') é um pedido aprovado como outro qualquer."""
    http, _, banco = api
    entrar(http, banco, "u1", "ana@exemplo.com")
    sid = _assinar_no_cartao(http, CPF_A).json()["assinatura_id"]
    assert _evento(http, "PAYMENT_REFUNDED", sid).status_code == 200
    assert banco.um("SELECT origem, situacao FROM pedidos_reembolso") == {"origem": "externo", "situacao": "aprovado"}

    entrar(http, banco, "u2", "outra@exemplo.com")
    _assinar_no_cartao(http, CPF_A)
    _pedir(http)
    pid = _id_do_ultimo_pedido(banco, "u2")

    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, _dias_depois_do_prazo(banco, pid)) == {"aprovados": 0, "falhas": 0}
    assert banco.um("SELECT situacao, revisao_manual FROM pedidos_reembolso WHERE id = ?", pid) == {"situacao": "em_analise", "revisao_manual": 1}


def test_pedido_recusado_nao_conta_como_reembolso_anterior(api):
    """Só pedido APROVADO põe o próximo na revisão manual: quem teve um pedido recusado continua no fluxo comum."""
    http, _, banco = api
    entrar(http, banco, "u1", "ana@exemplo.com")
    _assinar_no_cartao(http)
    _pedir(http)
    assinaturas.decidir_reembolso(banco, http.app.state.asaas, FIN, _id_do_ultimo_pedido(banco, "u1"), aprovar=False, motivo_recusa="indicio_de_fraude")
    _pedir(http)
    pid = _id_do_ultimo_pedido(banco, "u1")

    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, _dias_depois_do_prazo(banco, pid)) == {"aprovados": 1, "falhas": 0}
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 0


# ---------- limite conhecido ----------
def test_segundo_reembolso_com_outro_cpf_de_conta_nova_ainda_e_aprovado_por_prazo(api):
    """LIMITE CONHECIDO (PLAN-005 / C2, riscos): conta nova com outro CPF não tem nada em comum com o reembolso anterior,
    então segue o fluxo comum. A regra não pretende impedir isso; o teste documenta o limite para ninguém achar que fecha."""
    http, _, banco = api
    _conta_com_reembolso_aprovado(http, banco, "u1", "ana@exemplo.com", CPF_A)

    entrar(http, banco, "u2", "nova@exemplo.com")
    _assinar_no_cartao(http, CPF_B)
    _pedir(http)
    pid = _id_do_ultimo_pedido(banco, "u2")

    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, _dias_depois_do_prazo(banco, pid)) == {"aprovados": 1, "falhas": 0}
    assert banco.um("SELECT situacao, decidido_por_id FROM pedidos_reembolso WHERE id = ?", pid) == {
        "situacao": "aprovado", "decidido_por_id": "aprovado por prazo"}
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 0


# ---------- sem oráculo para o cliente ----------
def _sem_o_que_muda_sempre(resposta: dict) -> dict:
    """Tira só o que é próprio de cada pedido (número e carimbo de hora); o resto precisa ser igual."""
    pedido = {k: v for k, v in resposta["pedido"].items() if k not in ("id", "pedido_em")}
    return {**resposta, "pedido": pedido}


def test_resposta_do_segundo_pedido_e_igual_a_do_primeiro(api):
    http, _, banco = api
    entrar(http, banco, "u1", "ana@exemplo.com")
    _assinar_no_cartao(http)
    primeira = _pedir(http)
    _aprovar(http, banco, _id_do_ultimo_pedido(banco, "u1"))
    _assinar_no_cartao(http)
    segunda = _pedir(http)
    pid2 = _id_do_ultimo_pedido(banco, "u1")
    # a comparação só vale se o segundo pedido é mesmo o da revisão manual
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid2)["revisao_manual"] == 1

    assert segunda.status_code == primeira.status_code == 202
    assert set(segunda.json()) == set(primeira.json())
    assert set(segunda.json()["pedido"]) == set(primeira.json()["pedido"])
    assert _sem_o_que_muda_sempre(segunda.json()) == _sem_o_que_muda_sempre(primeira.json())
    assert "revisao_manual" not in segunda.text


def test_consulta_do_plano_nao_mostra_a_revisao_manual(api):
    """O Portal lê o pedido pelo resumo da assinatura: mesmos campos, nenhum sinal de reincidência."""
    http, banco, _, pid = _segundo_pedido_da_mesma_conta(api)
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1

    pedido = http.get("/billing/assinatura").json()["reembolso_pedido"]
    assert set(pedido) == {"id", "situacao", "pedido_em", "prazo", "decidido_em", "motivo_recusa"}
    assert pedido["situacao"] == "em_analise" and pedido["decidido_em"] is None and pedido["motivo_recusa"] is None
    assert "revisao" not in http.get("/billing/assinatura").text


def test_email_do_segundo_pedido_e_igual_ao_do_primeiro_e_nao_promete_aprovacao_automatica(api):
    http, banco, _, pid = _segundo_pedido_da_mesma_conta(api)
    assert banco.um("SELECT revisao_manual FROM pedidos_reembolso WHERE id = ?", pid)["revisao_manual"] == 1

    primeiro, segundo = _emails_de_recebimento(banco)
    assert segundo == primeiro  # mesmo assunto e mesmo texto: o e-mail também não denuncia a reincidência
    assert "automaticamente" not in segundo["texto"]
    assert "aprovado" not in segundo["texto"].lower()
