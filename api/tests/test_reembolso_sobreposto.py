"""PLAN-006 / D2 (ARES-SEC-038): dois pedidos do mesmo CPF/CNPJ abertos ao mesmo tempo não são aprovados por prazo juntos.

A regra de reincidência (SEC-021) é avaliada quando o pedido nasce e só conta pedidos já APROVADOS. Duas contas com o
mesmo CPF/CNPJ que pedem enquanto nenhum dos dois foi decidido nascem as duas com `revisao_manual = 0`, e a rotina
`aprovar_vencidos` aprovava as duas. A conferência agora é refeita imediatamente antes de aprovar cada pedido: o que
passou a ter outro pedido aprovado do mesmo CPF/CNPJ (ou da mesma conta) vira `revisao_manual = 1` e fica para a equipe.
"""
from __future__ import annotations

from app.servicos import assinaturas
from app.servicos.base import Ator
from tests.conftest import entrar
from tests.test_reembolso_reincidencia import (
    CPF_A,
    CPF_B,
    _assinar_no_cartao,
    _dias_depois_do_prazo,
    _emails_de_recebimento,
    _id_do_ultimo_pedido,
    _pedir,
)


def _pedido_aberto(http, banco, uid: str, email: str, cpf: str) -> int:
    """Cria a conta, assina no cartão e pede o reembolso, sem ninguém decidir. Devolve o id do pedido."""
    entrar(http, banco, uid, email)
    _assinar_no_cartao(http, cpf)
    _pedir(http)
    return _id_do_ultimo_pedido(banco, uid)


def _estado(banco, pedido_id: int) -> dict:
    return banco.um("SELECT situacao, revisao_manual FROM pedidos_reembolso WHERE id = ?", pedido_id)


def test_dois_pedidos_do_mesmo_cpf_sobrepostos_aprovam_so_um(api):
    http, _, banco = api
    p1 = _pedido_aberto(http, banco, "u1", "ana@exemplo.com", CPF_A)
    p2 = _pedido_aberto(http, banco, "u2", "outra@exemplo.com", "52998224725")  # mesmo CPF, sem pontuação
    # a premissa da falha: nenhum dos dois nasceu em revisão manual, porque nenhum estava aprovado quando o outro foi pedido
    assert _estado(banco, p1) == {"situacao": "em_analise", "revisao_manual": 0}
    assert _estado(banco, p2) == {"situacao": "em_analise", "revisao_manual": 0}

    depois = max(_dias_depois_do_prazo(banco, p1), _dias_depois_do_prazo(banco, p2))
    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, depois) == {"aprovados": 1, "falhas": 0}

    assert _estado(banco, p1) == {"situacao": "aprovado", "revisao_manual": 0}  # o mais antigo é decidido primeiro
    assert _estado(banco, p2) == {"situacao": "em_analise", "revisao_manual": 1}
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u1'")["status_acesso"] == "reembolsado"
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u2'")["status_acesso"] == "reembolso_em_analise"


def test_segunda_rodada_da_rotina_nao_aprova_o_pedido_enviado_para_a_equipe(api):
    http, _, banco = api
    p1 = _pedido_aberto(http, banco, "u1", "ana@exemplo.com", CPF_A)
    p2 = _pedido_aberto(http, banco, "u2", "outra@exemplo.com", CPF_A)
    depois = max(_dias_depois_do_prazo(banco, p1), _dias_depois_do_prazo(banco, p2))
    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, depois) == {"aprovados": 1, "falhas": 0}

    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, depois) == {"aprovados": 0, "falhas": 0}
    assert _estado(banco, p2) == {"situacao": "em_analise", "revisao_manual": 1}


def test_a_equipe_ainda_decide_o_pedido_enviado_para_revisao_na_rotina(api):
    http, _, banco = api
    p1 = _pedido_aberto(http, banco, "u1", "ana@exemplo.com", CPF_A)
    p2 = _pedido_aberto(http, banco, "u2", "outra@exemplo.com", CPF_A)
    depois = max(_dias_depois_do_prazo(banco, p1), _dias_depois_do_prazo(banco, p2))
    assinaturas.aprovar_vencidos(banco, http.app.state.asaas, depois)

    fin = Ator("equipe", "e1", papel="financeiro", motivo="conferido")
    assinaturas.decidir_reembolso(banco, http.app.state.asaas, fin, p2, aprovar=False, motivo_recusa="indicio_de_fraude")
    assert _estado(banco, p2)["situacao"] == "recusado"
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u2'")["status_acesso"] == "ativo"


def test_pedidos_sobrepostos_de_cpfs_diferentes_aprovam_os_dois(api):
    """Sem reincidência (CPFs diferentes) nada muda: a rotina continua aprovando todos os vencidos."""
    http, _, banco = api
    p1 = _pedido_aberto(http, banco, "u1", "ana@exemplo.com", CPF_A)
    p2 = _pedido_aberto(http, banco, "u2", "outra@exemplo.com", CPF_B)
    depois = max(_dias_depois_do_prazo(banco, p1), _dias_depois_do_prazo(banco, p2))

    assert assinaturas.aprovar_vencidos(banco, http.app.state.asaas, depois) == {"aprovados": 2, "falhas": 0}
    assert _estado(banco, p1) == {"situacao": "aprovado", "revisao_manual": 0}
    assert _estado(banco, p2) == {"situacao": "aprovado", "revisao_manual": 0}


def test_e_mail_dos_pedidos_sobrepostos_e_o_mesmo_para_os_dois_clientes(api):
    """Sem oráculo: o aviso de recebimento não depende de o pedido ter ido (ou ir) para a revisão manual."""
    http, _, banco = api
    p1 = _pedido_aberto(http, banco, "u1", "ana@exemplo.com", CPF_A)
    p2 = _pedido_aberto(http, banco, "u2", "outra@exemplo.com", CPF_A)
    depois = max(_dias_depois_do_prazo(banco, p1), _dias_depois_do_prazo(banco, p2))
    emails_antes = _emails_de_recebimento(banco)

    assinaturas.aprovar_vencidos(banco, http.app.state.asaas, depois)

    primeiro, segundo = emails_antes
    assert segundo == primeiro
    assert "automaticamente" not in segundo["texto"]
    assert _estado(banco, p2)["revisao_manual"] == 1
    # a rotina não manda aviso extra ao cliente que foi para a equipe: o único e-mail de recebimento continua o mesmo
    assert _emails_de_recebimento(banco)[1] == segundo
