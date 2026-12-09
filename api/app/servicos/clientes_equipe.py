"""Clientes vistos pela equipe (PLAN-012 C3): busca exata, ficha por papel e área, documento inteiro e encerrar sessões.

Sem FastAPI: recebe o `Ator` (da sessão, com papel e área) e levanta `ErroDeNegocio`. Regras:
- Toda resposta é montada por LISTA DE CAMPOS PERMITIDOS por papel e área (nunca um dicionário cheio com chaves removidas): o que
  o papel não vê não existe no JSON. Nada sai de `usuarios`/`assinantes`/`historico_conta` sem passar por um construtor daqui.
- Formatos: instantes ISO 8601 UTC com `Z`, datas `AAAA-MM-DD`, dinheiro em centavos inteiros. Campo que o banco não tem não é
  inventado (D-05).
- Leitura é auditada ANTES de devolver (Q-04). Na busca, a leitura e a linha da auditoria são a mesma transação. Na ficha, as
  leituras (banco e, para Financeiro/Admin e, desde o MD-2 (PLAN-014), também o Suporte, o Asaas) acontecem PRIMEIRO; depois `ver_ficha` é gravada e confirmada numa transação
  própria, antes de qualquer coisa ser devolvida. Se a gravação falha: 500 e nenhum dado sai (o custo é uma chamada ao Asaas
  desperdiçada; a ordem não foi mudada de propósito, para não segurar a trava de escrita do SQLite durante a rede).
  O texto digitado na busca nunca é gravado nem logado.
- Limites por pessoa (Q-05): o 429 também é auditado (Q-14, deduplicado por minuto).
"""
from __future__ import annotations

import json
import math
import re
import time
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.asaas.client import AsaasClient
from app.db import Banco, transacao
from app.equipe import limites
from app.servicos import acesso_plugin, negativas, permissoes, plugin
from app.servicos.assinaturas import FORMA_DE, PLANOS, proxima_cobranca
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.registro import auditar_em

TERMO_MAX = 254
MOTIVO_MIN, MOTIVO_MAX = 3, 300
DOCUMENTO_VALIDO_SEGUNDOS = 60
HISTORICO_MAX = 20
APARELHOS_MAX = 20
FATURAS_MAX = 24

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")
_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# acao do historico_conta -> (texto, categoria). Ação sem rótulo vira "Evento da conta" (nunca o código cru).
ROTULOS_HISTORICO: dict[str, tuple[str, str]] = {
    "assinou": ("Assinou um plano.", "mudanca"),
    "dados_da_nota": ("Atualizou os dados da nota fiscal.", "mudanca"),
    "trocou_plano": ("Trocou de plano.", "mudanca"),
    "trocou_forma": ("Trocou a forma de pagamento.", "mudanca"),
    "cancelou": ("Cancelou a assinatura.", "atencao"),
    "reativou": ("Reativou a assinatura.", "mudanca"),
    "pediu_reembolso": ("Pediu reembolso.", "atencao"),
    "reembolso_aprovado": ("Reembolso aprovado.", "mudanca"),
    "reembolso_recusado": ("Reembolso recusado.", "atencao"),
    "reembolso_externo": ("Reembolso feito direto no Asaas.", "alerta"),
    "situacao_da_assinatura": ("A situação da cobrança mudou.", "mudanca"),
    "suspendeu_conta": ("Conta suspensa.", "alerta"),
    "reativou_conta": ("Conta reativada.", "mudanca"),
    "encerrou_sessoes": ("Encerrou sessões da conta.", "normal"),
    "equipe_encerrou_sessoes": ("A equipe encerrou as sessões da conta.", "atencao"),
    "trocou_nome": ("Trocou o nome.", "normal"),
    "excluiu_conta": ("Excluiu a conta.", "alerta"),
    "ativou_demo": ("Ativou o plano Demo.", "mudanca"),
    "demo_encerrado": ("O plano Demo terminou.", "mudanca"),
    "conectou_aparelho": ("Conectou um aparelho ao plugin.", "normal"),
    "desconectou_aparelho": ("Desconectou um aparelho do plugin.", "normal"),
    "aparelho_liberado_por_inatividade": ("Aparelho do plugin liberado por inatividade.", "normal"),
    "revogou_aparelhos": ("Aparelhos do plugin revogados.", "atencao"),
    "limite_de_aparelhos": ("Tentou passar do limite de aparelhos do plugin.", "atencao"),
    "credencial_reutilizada": ("Credencial do plugin reutilizada: acesso bloqueado.", "alerta"),
}
GENERICO = ("Evento da conta", "normal")

# Situação da cobrança do Asaas -> código fechado. Fora desta tabela o item é descartado (não inventamos um estado).
SITUACAO_FATURA = {
    "PENDING": "pendente", "AWAITING_RISK_ANALYSIS": "pendente", "APPROVED_BY_RISK_ANALYSIS": "pendente",
    "OVERDUE": "atrasada",
    "CONFIRMED": "paga", "RECEIVED": "paga", "RECEIVED_IN_CASH": "paga", "DUNNING_RECEIVED": "paga",
    "REFUNDED": "estornada", "REFUND_REQUESTED": "estornada", "REFUND_IN_PROGRESS": "estornada",
    "CHARGEBACK_REQUESTED": "estornada", "CHARGEBACK_DISPUTE": "estornada",
}
FORMA_FATURA = {"CREDIT_CARD": "cartao", "PIX": "pix", "BOLETO": "boleto"}
# MD-2: `status_acesso` (fora "ativo", que depende de `cancelada_em`) -> situação de pagamento do Suporte. "atrasado" conta como pendente.
SITUACAO_QUITACAO = {
    "pendente": "pendente", "atrasado": "pendente", "suspenso": "suspensa", "cancelado": "cancelada",
    "reembolso_em_analise": "em_analise", "reembolsado": "reembolsada",
}

ACOES_DA_FICHA = ("encerrar_sessoes_cliente", "ver_documento_inteiro", "suspender_reativar_apagar")


# ---------------------------------------------------------------- formatos

def _iso_epoch(valor: object) -> str | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return None
    try:
        return datetime.fromtimestamp(valor, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None


def _iso_texto(valor: object) -> str | None:
    """`datetime('now')` do SQLite (UTC, `AAAA-MM-DD HH:MM:SS`) -> ISO com Z."""
    if not isinstance(valor, str):
        return None
    try:
        return datetime.strptime(valor[:19], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def _data(valor: object) -> str | None:
    if not isinstance(valor, str) or not _DATA.fullmatch(valor[:10]):
        return None
    try:
        date.fromisoformat(valor[:10])
    except ValueError:
        return None
    return valor[:10]


def _centavos(valor: object) -> int | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) or valor < 0:
        return None
    return int((Decimal(str(valor)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _digitos(doc: str) -> str:
    return re.sub(r"[.\-/\s]", "", doc).upper()


def _tipo_documento(d: str) -> str | None:
    if re.fullmatch(r"\d{11}", d):
        return "CPF"
    if re.fullmatch(r"[0-9A-Z]{12}\d{2}", d):
        return "CNPJ"
    return None


def documento_mascarado(doc: object) -> dict | None:
    """CPF `***.456.***-**`; CNPJ `**.345.***/0001-**`; tamanho inesperado: `***` inteiro. Sem documento: None."""
    if not isinstance(doc, str) or not doc.strip():
        return None
    d = _digitos(doc)
    tipo = _tipo_documento(d)
    if tipo == "CPF":
        return {"tipo": "CPF", "mascarado": f"***.{d[3:6]}.***-**"}
    if tipo == "CNPJ":
        return {"tipo": "CNPJ", "mascarado": f"**.{d[2:5]}.***/{d[8:12]}-**"}
    return {"tipo": "Documento", "mascarado": "***"}


def _documento_formatado(doc: str) -> dict:
    d = _digitos(doc)
    tipo = _tipo_documento(d)
    if tipo == "CPF":
        return {"tipo": "CPF", "documento": f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"}
    if tipo == "CNPJ":
        return {"tipo": "CNPJ", "documento": f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"}
    return {"tipo": "Documento", "documento": d}


def _motivo(motivo: object) -> str:
    m = " ".join(motivo.split()) if isinstance(motivo, str) else ""
    if len(m) < MOTIVO_MIN:
        raise ErroDeNegocio(422, "motivo_obrigatorio", f"Escreva o motivo, entre {MOTIVO_MIN} e {MOTIVO_MAX} caracteres.")
    if len(m) > MOTIVO_MAX:
        raise ErroDeNegocio(422, "motivo_invalido", f"O motivo passou de {MOTIVO_MAX} caracteres.")
    return m


# ---------------------------------------------------------------- guardas

def _equipe(ator: Ator, acao: str) -> str:
    """Defesa em profundidade: a rota já conferiu com `exige`; o serviço confere de novo (nega por padrão). Devolve o id da pessoa."""
    if ator.tipo != "equipe" or not ator.id or not permissoes.pode(ator.papel, ator.area, acao):
        raise ErroDeNegocio(403, "sem_permissao", "Você não tem permissão para esta ação.")
    return ator.id


def _limitar(banco: Banco, ator: Ator, acao: str, ip: str | None) -> None:
    try:
        limites.consumir(banco, ator.id or "", acao)
    except ErroDeNegocio as e:
        if e.status == 429:
            negativas.auditar_negativa(banco, equipe_id=ator.id, papel=ator.papel, acao="limite_excedido", motivo=acao, ip=ip)
        raise


def _nao_achado() -> ErroDeNegocio:
    return ErroDeNegocio(404, "cliente_inexistente", "Não encontramos este cliente.")


def _auditar_leitura(banco: Banco, ator: Ator, acao: str, alvo_id: str | None, ip: str | None) -> None:
    with transacao(banco) as con:
        auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao=acao, alvo_tipo="conta" if alvo_id else None, alvo_id=alvo_id,
                   motivo=None, ip=ip, aparelho=None)


# ---------------------------------------------------------------- busca

def buscar(banco: Banco, ator: Ator, termo: str, ip: str | None = None) -> dict:
    """E-mail completo (minúsculas, igualdade exata) ou id uuid4 exato. Nunca LIKE. Qualquer outra coisa: `{"cliente": None}`,
    igual a "não existe". Grava `buscar_cliente` (alvo = id achado ou vazio) na mesma transação da leitura; o termo não é gravado."""
    _equipe(ator, "buscar_cliente")
    t = termo.strip() if isinstance(termo, str) else ""
    if len(t) > TERMO_MAX:
        raise ErroDeNegocio(422, "termo_invalido", "Escreva só o e-mail inteiro ou o id da conta.")
    _limitar(banco, ator, "buscar_cliente", ip)
    with transacao(banco) as con:
        achado = None
        if _EMAIL.fullmatch(t):
            achado = con.execute("SELECT id, nome FROM usuarios WHERE email = ?", (t.lower(),)).fetchone()
        elif negativas.alvo_valido(t):
            achado = con.execute("SELECT id, nome FROM usuarios WHERE id = ?", (t.lower(),)).fetchone()
        auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao="buscar_cliente", alvo_tipo="conta" if achado else None,
                   alvo_id=achado["id"] if achado else None, motivo=None, ip=ip, aparelho=None)
    return {"cliente": {"id": achado["id"], "nome": achado["nome"]} if achado else None}


# ---------------------------------------------------------------- ficha

def _plano(plano: object) -> dict | None:
    if not isinstance(plano, str):
        return None
    return {"id": plano, "nome": PLANOS.get(plano, {}).get("nome", plano)}


def _conta(u: dict, doc: object, com_documento: bool) -> dict:
    """`com_documento` vem de `pode(…, "ver_documento_mascarado")` (MD-2): sem ele a chave `documento` não existe na resposta."""
    saida = {
        "id": u["id"], "nome": u["nome"], "email": u["email"], "criadoEm": _iso_texto(u["criado_em"]),
        "ultimoAcesso": _iso_epoch(u["ultima_atividade"]),
        "situacao": u["situacao"] if u["situacao"] in ("ativa", "suspensa") else "ativa",
        "suspensaEm": _iso_texto(u["suspensa_em"]),
    }
    if com_documento:
        saida["documento"] = documento_mascarado(doc)
    return saida


def _bloco_plugin(banco: Banco, usuario_id: str) -> dict:
    r = plugin.resumo_para_suporte(banco, usuario_id)  # nunca `resumo_de_uso` aqui: a contagem por IA é só do Admin em `admin.`
    return {"ativo": acesso_plugin.plano_efetivo(banco, usuario_id) is not None, "baixou": bool(r["baixou"]),
            "conectou": bool(r["conectou"]), "ultimaConexao": _iso_epoch(r["ultima_conexao"]), "ias": [str(i) for i in r["ias"]]}


def _bloco_plugin_uso(banco: Banco, usuario_id: str) -> dict:
    r = plugin.resumo_de_uso(banco, usuario_id)
    return {"perguntas": int(r["perguntas"]), "diasEntrePrimeiraEUltima": float(r["dias_de_uso"])}


def _aparelhos(banco: Banco, usuario_id: str) -> list[dict]:
    linhas = banco.todos("SELECT aparelho, ultimo_uso FROM sessoes WHERE usuario_id = ? AND expira > ? ORDER BY ultimo_uso DESC LIMIT ?",
                         usuario_id, time.time(), APARELHOS_MAX)
    return [{"nome": l["aparelho"] or "Aparelho", "ultimoUso": _iso_epoch(l["ultimo_uso"])} for l in linhas]


def _historico(banco: Banco, usuario_id: str) -> list[dict]:
    linhas = banco.todos("SELECT quando, acao FROM historico_conta WHERE usuario_id = ? ORDER BY id DESC LIMIT ?", usuario_id, HISTORICO_MAX)
    saida = []
    for l in linhas:
        texto, categoria = ROTULOS_HISTORICO.get(l["acao"], GENERICO)
        saida.append({"quando": _iso_texto(l["quando"]), "texto": texto, "categoria": categoria})
    return saida


def _em_dia(a: dict) -> bool:
    return a["status_acesso"] == "ativo" and not a["cancelada_em"]


def _proxima_cobranca(a: dict) -> str | None:
    """Só com a assinatura em dia e a primeira cobrança paga conhecida; a mesma conta serve ao Financeiro e ao Suporte."""
    if _em_dia(a) and _data(a["primeira_paga_em"]):
        return proxima_cobranca(a["primeira_paga_em"][:10]).isoformat()
    return None


def _bloco_assinatura(a: dict | None) -> dict | None:
    if not a:
        return None
    proxima = _proxima_cobranca(a)
    preco = PLANOS.get(a["plano"], {}).get("valor")
    return {
        "plano": _plano(a["plano"]), "valorCentavos": _centavos(preco), "periodicidade": "mensal", "forma": a["forma"],
        "finalCartao": a["final_cartao"] if a["forma"] == "cartao" else None, "statusAcesso": a["status_acesso"],
        "temAcesso": _tem_acesso(a), "criadaEm": _data(a["criada_em"]), "primeiraPagaEm": _data(a["primeira_paga_em"]),
        "proximaCobranca": proxima, "canceladaEm": _data(a["cancelada_em"]), "acessoAte": _data(a["acesso_ate"]),
        "reembolsoEm": _data(a["reembolso_em"]),
    }


def _tem_acesso(a: dict) -> bool:
    from app.servicos.assinaturas import tem_acesso

    return bool(tem_acesso(a))


def _faturas(asaas: AsaasClient, subscription_id: str) -> list[dict]:
    """Só os campos da lista permitida; sem link, QR, linha digitável nem descrição do Asaas. Item malformado é descartado."""
    saida = []
    for c in asaas.cobrancas_da_assinatura(subscription_id):
        if not isinstance(c, dict):
            continue
        situacao = SITUACAO_FATURA.get(c.get("status")) if isinstance(c.get("status"), str) else None
        vencimento, valor = _data(c.get("dueDate")), _centavos(c.get("value"))
        if not situacao or not vencimento or valor is None:
            continue
        forma = FORMA_FATURA.get(c.get("billingType"), "outra") if isinstance(c.get("billingType"), str) else "outra"
        saida.append({"vencimento": vencimento, "pagoEm": _data(c.get("paymentDate")), "valorCentavos": valor, "forma": forma,
                      "situacao": situacao})
    saida.sort(key=lambda f: f["vencimento"], reverse=True)
    return saida[:FATURAS_MAX]


def _ler_faturas(asaas: AsaasClient, a: dict | None) -> tuple[list[dict] | None, str | None]:
    """(faturas, erro). Sem assinatura ou cancelada: lista vazia, sem chamar o Asaas. Qualquer falha do Asaas (rede, erro, resposta
    torta) devolve `(None, "asaas_indisponivel")`: só a lista cai, o resto da ficha segue."""
    if not a or a["status_acesso"] == "cancelado":
        return [], None
    try:
        return _faturas(asaas, a["subscription_id"]), None
    except Exception:  # noqa: BLE001
        return None, "asaas_indisponivel"


def _situacao_quitacao(a: dict | None) -> str:
    """Situação de pagamento a partir de `status_acesso` e `cancelada_em`. Status que não conhecemos nunca vira "em_dia"."""
    if not a:
        return "sem_assinatura"
    if a["status_acesso"] == "ativo":
        return "cancelada" if a["cancelada_em"] else "em_dia"  # cancelou a pedido: o acesso corre até o fim do período pago
    return SITUACAO_QUITACAO.get(a["status_acesso"], "pendente")


def _bloco_quitacao(a: dict | None, faturas: list[dict] | None, erro: str | None) -> dict:
    """MD-2: o que o Suporte vê do pagamento. Nunca valor, forma, cartão, nota fiscal nem documento: as faturas passam pelo mesmo
    `_faturas` do Financeiro e aqui só ficam `vencimento`, `pagoEm` e `situacao`."""
    lista = None if faturas is None else [{"vencimento": f["vencimento"], "pagoEm": f["pagoEm"], "situacao": f["situacao"]} for f in faturas]
    pagos = [f["pagoEm"] for f in lista or [] if f["pagoEm"]]
    return {"situacao": _situacao_quitacao(a), "proximaCobranca": _proxima_cobranca(a) if a else None,
            "ultimoPagamentoEm": max(pagos) if pagos else None, "faturas": lista, "faturasErro": erro}


def _acoes(ator: Ator) -> list[dict]:
    return [{"id": a, "reauth": permissoes.ACOES[a].reauth, "motivo": permissoes.ACOES[a].motivo == "obrigatorio"}
            for a in ACOES_DA_FICHA if permissoes.pode(ator.papel, ator.area, a)]


def ficha(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str, ip: str | None = None) -> dict:
    _equipe(ator, "ver_ficha_resumida")
    uid = usuario_id.lower() if isinstance(usuario_id, str) else ""
    _limitar(banco, ator, "ver_ficha", ip)
    u = banco.um("SELECT id, email, nome, criado_em, situacao, suspensa_em, ultima_atividade FROM usuarios WHERE id = ?", uid)
    if not u:
        raise _nao_achado()
    comprador = banco.um("SELECT nome, cpf_cnpj FROM assinantes WHERE usuario_id = ?", uid)
    a = banco.um("SELECT * FROM assinaturas WHERE usuario_id = ?", uid)

    com_documento = permissoes.pode(ator.papel, ator.area, "ver_documento_mascarado")
    dto: dict = {"conta": _conta(u, comprador["cpf_cnpj"] if comprador else None, com_documento), "plano": _plano(a["plano"]) if a else None}
    if permissoes.pode(ator.papel, ator.area, "ver_plugin_resumo"):
        dto["plugin"] = _bloco_plugin(banco, uid)
    if permissoes.pode(ator.papel, ator.area, "ver_plugin_uso"):
        dto["pluginUso"] = _bloco_plugin_uso(banco, uid)
    if permissoes.pode(ator.papel, ator.area, "ver_assinatura_faturas"):
        dto["assinatura"] = _bloco_assinatura(a)
        dto["notaFiscal"] = ({"nome": comprador["nome"], "documento": documento_mascarado(comprador["cpf_cnpj"])} if comprador else None)
        dto["faturas"], dto["faturasErro"] = _ler_faturas(asaas, a)
    if permissoes.pode(ator.papel, ator.area, "ver_quitacao"):  # MD-2 (Q-03 a): o Suporte também lê as faturas, só com datas
        dto["quitacao"] = _bloco_quitacao(a, *_ler_faturas(asaas, a))
    dto["aparelhos"] = _aparelhos(banco, uid)
    dto["historico"] = _historico(banco, uid)
    dto["acoes"] = _acoes(ator)

    _auditar_leitura(banco, ator, "ver_ficha", uid, ip)  # se falhar, nada sai
    return dto


# ---------------------------------------------------------------- documento inteiro

def revelar_documento(banco: Banco, ator: Ator, usuario_id: str, motivo: object, ip: str | None = None) -> dict:
    """Só Admin em `admin.` (a rota confere reautenticação). A linha da auditoria é gravada e confirmada ANTES de o documento sair;
    se a gravação falhar, o erro sobe (500) e o documento nunca é devolvido."""
    _equipe(ator, "ver_documento_inteiro")
    m = _motivo(motivo)
    uid = usuario_id.lower() if isinstance(usuario_id, str) else ""
    _limitar(banco, ator, "ver_documento_inteiro", ip)
    with transacao(banco) as con:
        if not con.execute("SELECT 1 FROM usuarios WHERE id = ?", (uid,)).fetchone():
            raise _nao_achado()
        linha = con.execute("SELECT cpf_cnpj FROM assinantes WHERE usuario_id = ?", (uid,)).fetchone()
        if not linha or not str(linha["cpf_cnpj"] or "").strip():
            raise ErroDeNegocio(404, "documento_inexistente", "Esta conta não tem documento cadastrado.")
        auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao="ver_documento_inteiro", alvo_tipo="conta", alvo_id=uid, motivo=m,
                   ip=ip, aparelho=None)
        saida = _documento_formatado(linha["cpf_cnpj"])
    saida["validoAte"] = _iso_epoch(time.time() + DOCUMENTO_VALIDO_SEGUNDOS)
    return saida


# ---------------------------------------------------------------- encerrar sessões

def encerrar_sessoes(banco: Banco, ator: Ator, usuario_id: str, motivo: object, ip: str | None = None) -> dict:
    """Apaga as sessões do Portal da conta. Idempotente por natureza (sem sessões: `encerradas: 0`). A exclusão, a auditoria e o
    histórico da conta são UMA transação (falha da auditoria desfaz a exclusão). O e-mail ao cliente vai pela fila, depois do COMMIT,
    e só se alguma sessão estava de pé; o motivo interno não vai no e-mail."""
    _equipe(ator, "encerrar_sessoes_cliente")
    m = _motivo(motivo)
    uid = usuario_id.lower() if isinstance(usuario_id, str) else ""
    with transacao(banco) as con:
        u = con.execute("SELECT email FROM usuarios WHERE id = ?", (uid,)).fetchone()
        if not u:
            raise _nao_achado()
        vivas = con.execute("SELECT COUNT(*) FROM sessoes WHERE usuario_id = ? AND expira > ?", (uid, time.time())).fetchone()[0]
        con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (uid,))
        auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao="equipe_encerrou_sessoes", alvo_tipo="conta", alvo_id=uid, motivo=m,
                   ip=ip, aparelho=None)
        if vivas:
            con.execute("INSERT INTO historico_conta (usuario_id, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?)",
                        (uid, "equipe", ator.id, "equipe_encerrou_sessoes", json.dumps({"quantas": vivas})))
        email = u["email"]
    if vivas:
        _avisar_cliente(banco, email)
    return {"encerradas": vivas}


def _avisar_cliente(banco: Banco, email: str) -> None:
    from app import correio
    from app.servicos import emails

    texto = ("A equipe da Órbita encerrou as sessões abertas da sua conta, por segurança.\n\n"
             "Para continuar, entre de novo no Portal. Se você não esperava este aviso, troque a sua senha e fale com o suporte.")
    try:
        emails.enviar_agora(banco, correio.texto_simples(email, "As sessões da sua conta Órbita foram encerradas", texto), "conta")
    except Exception:  # noqa: BLE001 - a ação já foi feita e auditada; o aviso falho não a desfaz (e o endereço nunca vai ao log)
        import logging

        logging.getLogger("app.clientes_equipe").warning("Falha ao enfileirar o aviso de sessões encerradas.")
