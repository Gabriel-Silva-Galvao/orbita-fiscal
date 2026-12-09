"""PLAN-014 C3 (MD-2): a ficha do Suporte troca o CPF/CNPJ mascarado pela situação de pagamento (`quitacao`).

Suporte: sem `conta.documento`; com `quitacao` = situação, próxima cobrança (só em dia), último pagamento e a lista de faturas só com
`{vencimento, pagoEm, situacao}` (nunca valor, forma, cartão, nota fiscal, link, QR, linha digitável ou descrição do Asaas).
Financeiro e Admin: a mesma ficha de antes (documento mascarado em `conta` e em `notaFiscal`). Pela matriz: `ver_documento_mascarado`
e `ver_quitacao`, nega por padrão. Q-03 (a): a ficha do Suporte consulta o Asaas (uma vez). Dados fictícios."""
from __future__ import annotations

import json

import pytest

from app.asaas.client import AsaasError
from app.servicos import permissoes

from .helpers_plan012 import P, chaves_do_json, novo_mundo, semear_cliente

BASE = {"conta", "plano", "plugin", "aparelhos", "historico", "acoes"}
SUPORTE = BASE | {"quitacao"}
FINANCEIRO = BASE | {"assinatura", "notaFiscal", "faturas", "faturasErro"}
ADMIN_ADMIN = FINANCEIRO | {"pluginUso"}
CHAVES = {("suporte", "suporte"): SUPORTE, ("financeiro", "suporte"): FINANCEIRO, ("admin", "suporte"): FINANCEIRO,
          ("admin", "admin"): ADMIN_ADMIN}
CHAVES_CONTA = {"id", "nome", "email", "criadoEm", "ultimoAcesso", "situacao", "suspensaEm"}
CHAVES_QUITACAO = {"situacao", "proximaCobranca", "ultimoPagamentoEm", "faturas", "faturasErro"}
CHAVES_FATURA = {"vencimento", "pagoEm", "situacao"}
MASCARADO = {"tipo": "CPF", "mascarado": "***.456.***-**"}


@pytest.fixture
def m(tmp_path):
    return novo_mundo(tmp_path)


@pytest.fixture
def ana(m):
    return semear_cliente(m, "ana", email="ana@exemplo.com.br")


def ficha(http, cid):
    return http.get(f"{P}/clientes/{cid}")


def status(m, cliente, valor, cancelada_em=None):
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, cancelada_em = ? WHERE usuario_id = ?", valor, cancelada_em, cliente["id"])


# ------------------------------------------------------------------------------------------------ MD2-1: chaves por célula

@pytest.mark.parametrize("papel,area", sorted(CHAVES))
def test_md2_1_chaves_exatas_por_celula(m, ana, papel, area):
    r = ficha(m.http(papel, area), ana["id"])
    assert r.status_code == 200, r.text
    assert set(r.json()) == CHAVES[(papel, area)]


def test_md2_1_conta_do_suporte_nao_tem_documento_e_quitacao_tem_as_chaves_do_desenho(m, ana):
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert set(d["conta"]) == CHAVES_CONTA and "documento" not in d["conta"]  # ausência de chave, não valor vazio
    assert set(d["quitacao"]) == CHAVES_QUITACAO
    assert d["conta"]["email"] == "ana@exemplo.com.br" and d["plano"] == {"id": "prata", "nome": "Prata"}


@pytest.mark.parametrize("papel,area", [("financeiro", "suporte"), ("admin", "suporte"), ("admin", "admin")])
def test_md2_1_quem_nao_e_suporte_nao_recebe_quitacao(m, ana, papel, area):
    assert "quitacao" not in ficha(m.http(papel, area), ana["id"]).json()


def test_md2_1_sem_documento_cadastrado_o_suporte_continua_sem_a_chave(m):
    sem = semear_cliente(m, "sem", doc=None, nome="Sem", plano=None)
    d = ficha(m.http("suporte", "suporte"), sem["id"]).json()
    assert "documento" not in d["conta"] and d["quitacao"]["situacao"] == "sem_assinatura"


# ------------------------------------------------------------------------------------------------ MD2-1/matriz: deny-by-default

def _negar(monkeypatch, *acoes):
    real = permissoes.pode
    monkeypatch.setattr(permissoes, "pode", lambda p, a, acao: False if acao in acoes else real(p, a, acao))


def test_md2_matriz_sem_ver_quitacao_o_suporte_nao_recebe_o_bloco_nem_chama_o_asaas(m, ana, monkeypatch):
    _negar(monkeypatch, "ver_quitacao")
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert set(d) == BASE and "documento" not in d["conta"] and m.asaas.chamadas == 0


def test_md2_matriz_sem_ver_documento_mascarado_o_financeiro_perde_so_o_documento_da_conta(m, ana, monkeypatch):
    _negar(monkeypatch, "ver_documento_mascarado")
    d = ficha(m.http("financeiro", "suporte"), ana["id"]).json()
    assert "documento" not in d["conta"] and set(d) == FINANCEIRO
    assert d["notaFiscal"]["documento"] == MASCARADO  # a nota fiscal vem da família `ver_assinatura_faturas`, igual a antes


@pytest.mark.parametrize("papel,area,esperado", [("suporte", "suporte", False), ("financeiro", "suporte", True), ("admin", "suporte", True),
                                                 ("admin", "admin", True), ("suporte", "admin", False), ("financeiro", "admin", False)])
def test_md2_matriz_documento_mascarado_por_celula(papel, area, esperado):
    assert permissoes.pode(papel, area, "ver_documento_mascarado") is esperado


@pytest.mark.parametrize("papel,area,esperado", [("suporte", "suporte", True), ("financeiro", "suporte", False), ("admin", "suporte", False),
                                                 ("admin", "admin", False), ("suporte", "admin", False), ("financeiro", "admin", False)])
def test_md2_matriz_quitacao_por_celula(papel, area, esperado):
    assert permissoes.pode(papel, area, "ver_quitacao") is esperado


# ------------------------------------------------------------------------------------------------ MD2-2: nada proibido

def test_md2_2_suporte_nunca_recebe_valor_forma_cartao_nota_documento_nem_sentinelas_do_asaas(m):
    c = semear_cliente(m, "ana", email="ana@exemplo.com.br", forma="cartao")
    r = ficha(m.http("suporte", "suporte"), c["id"])
    d = r.json()
    chaves = set(chaves_do_json(d))
    for proibida in ("valorCentavos", "forma", "finalCartao", "notaFiscal", "documento", "mascarado", "assinatura", "pluginUso"):
        assert proibida not in chaves, proibida
    assert d["quitacao"]["faturas"], "o teste precisa de faturas para provar a ausência"
    for proibido in ("***", "12345678900", "123.456.789-00", "SENHA-HASH", "TEXTO-CRU-DO-ASAAS", "asaas.example", "34191.79001",
                     "PIXTX", "cus_ana", "sub_ana", "cus_1", "nossoNumero", "invoiceUrl", "bankSlipUrl", "identificationField", "m-secreto"):
        assert proibido not in r.text, proibido
    quitacao = json.dumps(d["quitacao"]).lower()  # o id da conta é um uuid: números soltos só se procuram aqui
    assert "5990" not in quitacao and "59.9" not in quitacao and "pix" not in quitacao and "4242" not in quitacao


# ------------------------------------------------------------------------------------------------ MD2-3: situação por status

TABELA = [
    ("ativo", None, "em_dia"),
    ("ativo", "2026-12-01", "cancelada"),  # cancelou, mas o acesso corre até o fim do período pago
    ("pendente", None, "pendente"),
    ("atrasado", None, "pendente"),
    ("suspenso", None, "suspensa"),
    ("cancelado", "2026-12-01", "cancelada"),
    ("cancelado", None, "cancelada"),
    ("reembolso_em_analise", None, "em_analise"),
    ("reembolsado", None, "reembolsada"),
]


@pytest.mark.parametrize("status_acesso,cancelada_em,esperada", TABELA)
def test_md2_3_situacao_derivada_do_status_e_da_data_de_cancelamento(m, ana, status_acesso, cancelada_em, esperada):
    status(m, ana, status_acesso, cancelada_em)
    q = ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]
    assert q["situacao"] == esperada
    assert q["situacao"] in {"em_dia", "pendente", "suspensa", "cancelada", "em_analise", "reembolsada", "sem_assinatura"}


def test_md2_3_proxima_cobranca_so_em_dia_e_igual_a_do_financeiro(m, ana):
    proxima_fin = ficha(m.http("financeiro", "suporte"), ana["id"]).json()["assinatura"]["proximaCobranca"]
    q = ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]
    assert q["situacao"] == "em_dia" and q["proximaCobranca"] == proxima_fin and proxima_fin is not None
    for status_acesso, cancelada_em, esperada in TABELA:
        if esperada == "em_dia":
            continue
        status(m, ana, status_acesso, cancelada_em)
        assert ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]["proximaCobranca"] is None, (status_acesso, cancelada_em)


def test_md2_3_sem_assinatura_e_sem_primeira_cobranca_paga(m):
    sem = semear_cliente(m, "sem", doc="12345678900", plano=None, nome="Sem")
    q = ficha(m.http("suporte", "suporte"), sem["id"]).json()["quitacao"]
    assert q == {"situacao": "sem_assinatura", "proximaCobranca": None, "ultimoPagamentoEm": None, "faturas": [], "faturasErro": None}
    assert m.asaas.chamadas == 0
    novo = semear_cliente(m, "novo", doc="12345678900", nome="Novo", status="ativo")
    m.banco.executar("UPDATE assinaturas SET primeira_paga_em = NULL WHERE usuario_id = ?", novo["id"])
    q = ficha(m.http("suporte", "suporte"), novo["id"]).json()["quitacao"]
    assert q["situacao"] == "em_dia" and q["proximaCobranca"] is None


def test_md2_3_status_desconhecido_nunca_vira_em_dia(m, ana):
    status(m, ana, "estado_novo_do_futuro")
    q = ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]
    assert q["situacao"] != "em_dia" and q["proximaCobranca"] is None


# ------------------------------------------------------------------------------------------------ MD2-4: faturas (Q-03 a)

def test_md2_4_suporte_chama_o_asaas_uma_vez_e_so_ve_vencimento_pago_em_e_situacao(m, ana):
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert m.asaas.chamadas == 1 and m.asaas.sids == ["sub_ana"]  # Q-03 (a): é a assinatura da própria conta
    q = d["quitacao"]
    assert q["faturasErro"] is None and len(q["faturas"]) == 4
    assert all(set(f) == CHAVES_FATURA for f in q["faturas"])
    assert [f["vencimento"] for f in q["faturas"]] == sorted((f["vencimento"] for f in q["faturas"]), reverse=True)
    por = {f["vencimento"]: f for f in q["faturas"]}
    assert por["2026-11-05"] == {"vencimento": "2026-11-05", "pagoEm": "2026-11-05", "situacao": "paga"}
    assert por["2026-12-05"] == {"vencimento": "2026-12-05", "pagoEm": None, "situacao": "pendente"}
    assert por["2026-10-05"]["situacao"] == "atrasada" and por["2026-09-05"]["situacao"] == "estornada"
    assert q["ultimoPagamentoEm"] == "2026-11-05"


def test_md2_4_as_faturas_do_suporte_saem_do_mesmo_sanitizador_do_financeiro(m, ana):
    fin = ficha(m.http("financeiro", "suporte"), ana["id"]).json()["faturas"]
    sup = ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]["faturas"]
    assert sup == [{k: f[k] for k in ("vencimento", "pagoEm", "situacao")} for f in fin]


def test_md2_4_no_maximo_24_faturas_as_mais_recentes_primeiro(m, ana):
    m.asaas.cobrancas = [{"id": f"p{i}", "status": "RECEIVED", "value": 59.9, "dueDate": f"2025-{(i % 12) + 1:02d}-{(i // 12) + 1:02d}",
                          "paymentDate": f"2025-{(i % 12) + 1:02d}-{(i // 12) + 1:02d}", "billingType": "PIX"} for i in range(30)]
    q = ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]
    venc = [f["vencimento"] for f in q["faturas"]]
    assert len(venc) == 24 and venc == sorted(venc, reverse=True)
    todas = sorted((c["dueDate"] for c in m.asaas.cobrancas), reverse=True)
    assert venc == todas[:24]
    assert q["ultimoPagamentoEm"] == max(f["pagoEm"] for f in q["faturas"])


def test_md2_4_item_torto_do_asaas_e_descartado_e_nada_cru_vaza(m, ana):
    m.asaas.cobrancas = [{"id": "p", "status": "PENDING", "value": "abc", "dueDate": "ontem", "billingType": "PIX", "extra": "X"},
                         {"id": "q", "status": "ESTRANHO", "value": 1.0, "dueDate": "2026-01-01", "billingType": "PIX"},
                         {"id": "r", "status": "RECEIVED", "value": 10.1, "dueDate": "2026-02-02", "paymentDate": "2026-02-03", "billingType": "XYZ"},
                         "nao-e-dict", None]
    r = ficha(m.http("suporte", "suporte"), ana["id"])
    assert r.json()["quitacao"]["faturas"] == [{"vencimento": "2026-02-02", "pagoEm": "2026-02-03", "situacao": "paga"}]
    bloco = json.dumps(r.json()["quitacao"])
    assert "1010" not in bloco and "XYZ" not in r.text and "outra" not in bloco


def test_md2_4_asaas_fora_so_derruba_a_lista_o_resto_da_ficha_segue(m, ana):
    m.asaas.falha = AsaasError(503, [{"code": "asaas_indisponivel", "description": "SEGREDO-DO-ASAAS"}], ambiguo=False)
    r = ficha(m.http("suporte", "suporte"), ana["id"])
    d = r.json()
    assert r.status_code == 200 and set(d) == SUPORTE and "SEGREDO" not in r.text
    q = d["quitacao"]
    assert q["faturas"] is None and q["faturasErro"] == "asaas_indisponivel"
    assert q["situacao"] == "em_dia" and q["proximaCobranca"] is not None and q["ultimoPagamentoEm"] is None
    assert d["conta"]["nome"] == "Ana Exemplo" and d["plano"] == {"id": "prata", "nome": "Prata"} and d["aparelhos"] and d["historico"]


def test_md2_4_resposta_torta_do_asaas_tambem_vira_so_a_falha_da_lista(m, ana):
    m.asaas.falha_por_sid["sub_ana"] = ValueError("corpo 200 torto")
    d = ficha(m.http("suporte", "suporte"), ana["id"]).json()
    assert d["quitacao"]["faturas"] is None and d["quitacao"]["faturasErro"] == "asaas_indisponivel" and d["conta"]["nome"] == "Ana Exemplo"


@pytest.mark.parametrize("status_acesso", ["cancelado"])
def test_md2_4_conta_cancelada_nao_consulta_o_asaas_como_na_ficha_do_financeiro(m, ana, status_acesso):
    status(m, ana, status_acesso, "2026-12-01")
    q = ficha(m.http("suporte", "suporte"), ana["id"]).json()["quitacao"]
    assert q["faturas"] == [] and q["faturasErro"] is None and q["ultimoPagamentoEm"] is None and m.asaas.chamadas == 0


# ------------------------------------------------------------------------------------------------ MD2-5: guarda (não muda)

@pytest.mark.parametrize("papel,area", [("financeiro", "suporte"), ("admin", "suporte"), ("admin", "admin")])
def test_md2_5_financeiro_e_admin_com_a_mesma_ficha_de_antes(m, ana, papel, area):
    d = ficha(m.http(papel, area), ana["id"]).json()
    assert set(d) == CHAVES[(papel, area)]
    assert d["conta"] == {"id": ana["id"], "nome": "Ana Exemplo", "email": "ana@exemplo.com.br", "criadoEm": "2026-03-12T10:05:00Z",
                          "ultimoAcesso": "2027-01-15T08:00:00Z", "situacao": "ativa", "suspensaEm": None, "documento": MASCARADO}
    assert d["notaFiscal"] == {"nome": "Ana Exemplo", "documento": MASCARADO}
    assert d["faturasErro"] is None and len(d["faturas"]) == 4
    assert all(set(f) == {"vencimento", "pagoEm", "valorCentavos", "forma", "situacao"} for f in d["faturas"])
    assert d["assinatura"]["valorCentavos"] == 5990


def test_md2_5_documento_cnpj_e_tamanho_estranho_continuam_mascarados_no_financeiro(m):
    cnpj = semear_cliente(m, "emp", doc="12345678000100", nome="Emp")
    estranho = semear_cliente(m, "est", doc="123", nome="Est")
    h = m.http("financeiro", "suporte")
    assert ficha(h, cnpj["id"]).json()["conta"]["documento"] == {"tipo": "CNPJ", "mascarado": "**.345.***/0001-**"}
    assert ficha(h, estranho["id"]).json()["conta"]["documento"]["mascarado"] == "***"
