"""Matriz de permissões da equipe (PLAN-010, F1-T2; DESIGN 2.2 e PLAN-010 seção 7).

A tabela esperada abaixo é escrita à mão, de propósito: ela NÃO é derivada de `ACOES`, senão o teste seria uma
tautologia. Cada célula (ação × papel × área) tem uma asserção própria. Quem muda a matriz muda aqui também.
"""
from __future__ import annotations

import pytest

from app.servicos import permissoes
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.permissoes import (
    ACOES,
    conferir,
    conferir_mudanca_de_papel,
    conferir_remocao,
    pode,
)

# Colunas: (papel, área). Suporte, Financeiro e Admin em `suporte.`; Admin em `admin.`.
# Suporte e Financeiro em `admin.` não existem (não entram), então negam tudo.
S_SUP = ("suporte", "suporte")
F_SUP = ("financeiro", "suporte")
A_SUP = ("admin", "suporte")
A_ADM = ("admin", "admin")
S_ADM = ("suporte", "admin")
F_ADM = ("financeiro", "admin")

# ação: (suporte, financeiro, admin em suporte., admin em admin.)
ESPERADO: dict[str, tuple[bool, bool, bool, bool]] = {
    "ver_propria_sessao": (True, True, True, True),
    "sair": (True, True, True, True),
    "reautenticar": (True, True, True, True),
    "buscar_cliente": (True, True, True, True),
    "ver_ficha_resumida": (True, True, True, True),
    "ver_plugin_resumo": (True, True, True, True),
    # "só no reembolso": a ação geral nega; a sub-ação do reembolso libera Financeiro e Admin em suporte.
    "ver_plugin_uso": (False, False, False, True),
    "ver_plugin_uso_no_reembolso": (False, True, True, True),
    "ver_documento_inteiro": (False, False, False, True),
    "ver_assinatura_faturas": (False, True, True, True),
    "chamados_ler_responder": (True, True, True, True),
    "encerrar_sessoes_cliente": (True, True, True, True),
    # PLAN-012 Q-01: ler lista e detalhe de reembolsos; Financeiro/Admin em suporte.; ninguem em admin. (D-01).
    "ver_reembolsos": (False, True, True, False),
    "decidir_reembolso": (False, True, True, False),
    "suspender_reativar_apagar": (False, False, False, True),
    "equipe_auditoria_seguranca_painel": (False, False, False, True),
    # PLAN-014 C3 (MD-2): o CPF/CNPJ mascarado sai da ficha do Suporte; a situação de pagamento entra só para ele.
    "ver_documento_mascarado": (False, True, True, True),
    "ver_quitacao": (True, False, False, False),
    # PLAN-014 C4 (D-16, D-H): ler a auditoria e conferir a cadeia; só Admin em admin.; leituras (sem reauth, sem motivo).
    "ver_auditoria": (False, False, False, True),
    "conferir_cadeia_auditoria": (False, False, False, True),
    # PLAN-014 C8 (D-12): pedir o bilhete de troca de área; todos, nas duas áreas (quem vai para o admin. é decidido pelo serviço).
    "trocar_area": (True, True, True, True),
}

# ação: (reauth, motivo)
REGRAS_ESPERADAS: dict[str, tuple[bool, str]] = {
    "ver_propria_sessao": (False, "nao"),
    "sair": (False, "nao"),
    "reautenticar": (False, "nao"),
    "buscar_cliente": (False, "nao"),
    "ver_ficha_resumida": (False, "nao"),
    "ver_plugin_resumo": (False, "nao"),
    "ver_plugin_uso": (False, "nao"),
    "ver_plugin_uso_no_reembolso": (False, "nao"),
    "ver_documento_inteiro": (True, "obrigatorio"),
    "ver_assinatura_faturas": (False, "nao"),
    "chamados_ler_responder": (False, "nao"),
    "encerrar_sessoes_cliente": (True, "obrigatorio"),
    "ver_reembolsos": (False, "nao"),
    "decidir_reembolso": (True, "obrigatorio"),
    "suspender_reativar_apagar": (True, "obrigatorio"),
    "equipe_auditoria_seguranca_painel": (True, "obrigatorio"),
    "ver_documento_mascarado": (False, "nao"),
    "ver_quitacao": (False, "nao"),
    "ver_auditoria": (False, "nao"),
    "conferir_cadeia_auditoria": (False, "nao"),
    "trocar_area": (False, "nao"),
}

CELULAS = [
    (acao, papel_area, esperado)
    for acao, valores in ESPERADO.items()
    for papel_area, esperado in zip((S_SUP, F_SUP, A_SUP, A_ADM), valores)
]


@pytest.mark.parametrize(
    "acao,papel_area,esperado", CELULAS, ids=[f"{a}-{p[0]}@{p[1]}" for a, p, _ in CELULAS]
)
def test_celula_da_matriz(acao, papel_area, esperado):
    papel, area = papel_area
    assert pode(papel, area, acao) is esperado


@pytest.mark.parametrize("acao", sorted(ESPERADO))
@pytest.mark.parametrize("papel_area", [S_ADM, F_ADM], ids=["suporte@admin", "financeiro@admin"])
def test_suporte_e_financeiro_nao_entram_no_admin(acao, papel_area):
    papel, area = papel_area
    assert pode(papel, area, acao) is False


def test_acoes_cadastradas_sao_exatamente_as_da_matriz():
    assert set(ACOES) == set(ESPERADO)


@pytest.mark.parametrize("acao", sorted(REGRAS_ESPERADAS))
def test_reauth_e_motivo_por_acao(acao):
    reauth, motivo = REGRAS_ESPERADAS[acao]
    regra = ACOES[acao]
    assert regra.reauth is reauth
    assert regra.motivo == motivo


# --- negar por padrão ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("acao", ["", "inexistente", "SAIR", "sair ", "__class__", "ACOES", None, 5])
def test_acao_desconhecida_e_negada(acao):
    for papel, area in (S_SUP, F_SUP, A_SUP, A_ADM):
        assert pode(papel, area, acao) is False


@pytest.mark.parametrize("papel", ["", "root", "Admin", "ADMIN", "cliente", "servidor", None, 0])
def test_papel_desconhecido_e_negado(papel):
    for area in ("suporte", "admin"):
        assert pode(papel, area, "ver_propria_sessao") is False


@pytest.mark.parametrize("area", ["", "equipe", "Suporte", "ADMIN", "api", None, 1])
def test_area_desconhecida_e_negada(area):
    for papel in ("suporte", "financeiro", "admin"):
        assert pode(papel, area, "ver_propria_sessao") is False


def test_nenhuma_regra_vazia_ou_com_papel_fora_dos_tres():
    for regra in ACOES.values():
        assert regra.papeis_por_area, "regra sem papéis cairia em liberar ou negar sem querer"
        assert set(regra.papeis_por_area) <= {"suporte", "admin"}
        for papeis in regra.papeis_por_area.values():
            assert papeis <= {"suporte", "financeiro", "admin"}


def test_regras_sao_imutaveis():
    regra = ACOES["sair"]
    with pytest.raises(Exception):
        regra.reauth = True  # type: ignore[misc]
    with pytest.raises(TypeError):
        regra.papeis_por_area["suporte"] = frozenset({"admin"})  # type: ignore[index]
    with pytest.raises(TypeError):
        permissoes.ACOES["nova"] = regra  # type: ignore[index]


# --- conferir -----------------------------------------------------------------------------------------------------

def equipe(papel: str | None, area: str | None, id_: str = "e1") -> Ator:
    return Ator("equipe", id_, papel, None, area)


def test_conferir_devolve_a_regra_quando_permitido():
    regra = conferir(equipe("financeiro", "suporte"), "decidir_reembolso")
    assert regra is ACOES["decidir_reembolso"]
    assert regra.reauth is True and regra.motivo == "obrigatorio"


def test_conferir_nega_papel_sem_permissao_com_403():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir(equipe("suporte", "suporte"), "decidir_reembolso")
    assert erro.value.status == 403
    assert erro.value.codigo == "sem_permissao"


def test_conferir_nega_admin_na_area_admin_para_decidir_reembolso():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir(equipe("admin", "admin"), "decidir_reembolso")
    assert erro.value.status == 403


def test_conferir_nega_acao_desconhecida():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir(equipe("admin", "admin"), "apagar_tudo")
    assert erro.value.status == 403 and erro.value.codigo == "sem_permissao"


@pytest.mark.parametrize(
    "ator",
    [
        Ator("cliente", "u1"),
        Ator("cliente", "u1", "admin", None, "admin"),
        Ator("sistema", "rotina"),
        Ator("sistema", "rotina", "admin", None, "admin"),
        equipe("admin", None),
        equipe(None, "admin"),
        equipe(None, None),
        equipe("admin", "api"),
        equipe("root", "admin"),
    ],
    ids=["cliente", "cliente-forjando-admin", "sistema", "sistema-forjando-admin", "equipe-sem-area",
         "equipe-sem-papel", "equipe-vazia", "area-invalida", "papel-invalido"],
)
def test_conferir_nega_ator_que_nao_e_equipe_completa(ator):
    with pytest.raises(ErroDeNegocio) as erro:
        conferir(ator, "ver_propria_sessao")
    assert erro.value.status == 403


def test_ator_area_e_opcional_e_o_codigo_antigo_continua_valendo():
    assert Ator.cliente("u1").area is None
    assert Ator("equipe", "e1", "admin", "porque").area is None
    assert Ator.sistema("rotina").area is None


# --- ninguém muda o próprio papel; não tirar nem rebaixar o último Admin ---------------------------------------------

def test_ninguem_muda_o_proprio_papel():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "a1", "suporte", "admin", admins_ativos=3)
    assert erro.value.status == 403 and erro.value.codigo == "proprio_papel"


def test_ninguem_muda_o_proprio_papel_nem_para_o_mesmo_papel_ou_para_mais():
    with pytest.raises(ErroDeNegocio):
        conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "a1", "admin", "admin", admins_ativos=2)


def test_rebaixar_o_ultimo_admin_e_recusado():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "a2", "financeiro", "admin", admins_ativos=1)
    assert erro.value.status == 409 and erro.value.codigo == "ultimo_admin"


def test_rebaixar_admin_com_outro_admin_ativo_passa():
    conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "a2", "suporte", "admin", admins_ativos=2)


def test_promover_para_admin_passa_mesmo_sem_outro_admin():
    conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "s1", "admin", "suporte", admins_ativos=1)


def test_trocar_papel_de_quem_nao_e_admin_nao_olha_a_contagem():
    conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "s1", "financeiro", "suporte", admins_ativos=1)


@pytest.mark.parametrize("novo", ["", "root", "Admin", "cliente", None])
def test_mudanca_para_papel_desconhecido_e_recusada(novo):
    with pytest.raises(ErroDeNegocio) as erro:
        conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "s1", novo, "suporte", admins_ativos=2)
    assert erro.value.status == 422 and erro.value.codigo == "papel_invalido"


def test_mudanca_de_papel_com_contagem_invalida_nega_por_padrao():
    # Contagem zero ou negativa é dado inconsistente: tratar como "último Admin" (negar), nunca liberar.
    for contagem in (0, -1):
        with pytest.raises(ErroDeNegocio):
            conferir_mudanca_de_papel(equipe("admin", "admin", "a1"), "a2", "suporte", "admin", admins_ativos=contagem)


def test_remover_o_ultimo_admin_e_recusado():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir_remocao(equipe("admin", "admin", "a1"), "a2", "admin", admins_ativos=1)
    assert erro.value.status == 409 and erro.value.codigo == "ultimo_admin"


def test_remover_admin_com_outro_ativo_passa():
    conferir_remocao(equipe("admin", "admin", "a1"), "a2", "admin", admins_ativos=2)


def test_remover_quem_nao_e_admin_passa_com_um_admin():
    conferir_remocao(equipe("admin", "admin", "a1"), "s1", "suporte", admins_ativos=1)


def test_ninguem_remove_a_si_mesmo():
    with pytest.raises(ErroDeNegocio) as erro:
        conferir_remocao(equipe("admin", "admin", "a1"), "a1", "admin", admins_ativos=3)
    assert erro.value.status == 403 and erro.value.codigo == "proprio_papel"
