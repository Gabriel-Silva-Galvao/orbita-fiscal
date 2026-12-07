"""Reembolsos vistos pela equipe, só leitura (PLAN-012 C5): a fila por aba com cursor e o detalhe de um pedido.

Sem FastAPI: recebe o `Ator` (da sessão) e levanta `ErroDeNegocio`. Não decide nada, não estorna e não guarda chave de idempotência (isso é
do C6). Regras:
- Toda resposta é montada por LISTA DE CAMPOS PERMITIDOS (nunca a linha do banco): documento, telefone, IP, `detalhe` do histórico,
  `decisao_chave`, `decisao_por_equipe`, o JSON cru do uso do plugin, ids ou e-mails da equipe e objetos crus do Asaas não existem aqui.
- Formatos como em `clientes_equipe`: instantes ISO 8601 UTC com `Z`, datas `AAAA-MM-DD`, dinheiro em centavos inteiros. Os helpers de
  formato e o mapa de códigos das cobranças vêm de lá (um lugar só).
- "Hoje" é a data em São Paulo (UTC-3 fixo, `FUSO_BRASILIA`: esta máquina não tem banco de fusos e `tzdata` não entra). `_hoje()` é o
  ponto de troca dos testes.
- Leitura é auditada ANTES de devolver: 1 linha `ver_fila_reembolsos` por página (sem alvo, sem motivo) e 1 linha `ver_reembolso` por
  detalhe (alvo = a CONTA do pedido, como `ver_ficha`; o id do pedido não vai para a linha). As leituras (banco e, no detalhe, o Asaas)
  acontecem PRIMEIRO; depois a linha é gravada e confirmada numa transação própria. Se a gravação falha: 500 e nenhum dado sai.
- A fila não chama o Asaas. O detalhe chama só para pedido ABERTO (`em_analise`) com assinatura conhecida; a falha do Asaas derruba só
  `pagamentos`/`valorEstornavelCentavos` (`pagamentosErro: "asaas_indisponivel"`), o resto do detalhe sai.
- Logs: só ids e códigos; nunca e-mail, texto do cliente ou motivo.

Cursor (keyset, sem OFFSET): `base64url(JSON compacto {a, r, v, k, i})` + `.` + `base64url(HMAC-SHA256)`. Só leva a POSIÇÃO (`k` = chave de ordem
do último item, `i` = id) e os filtros com que nasceu; permissão e filtros são aplicados de novo no servidor a cada página. A chave do HMAC
é aleatória por PROCESSO (`secrets.token_bytes(32)`, sem variável de ambiente): reiniciar a API (ou outro processo atender a página
seguinte) invalida os cursores antigos, que viram 422 `cursor_invalido`; a tela recarrega do começo.

Contagens (`contagens`): totais das abas e dos vencidos, SEM os filtros `revisao`/`vencido` (são os totais do painel, não da página).
`vencidos` = pedidos abertos (`em_analise`, qualquer estado de decisão) com `prazo` anterior a hoje.

Origem da decisão (`decisao.origem`), a partir do que o código grava hoje: pedido `origem = 'externo'` (reembolso feito direto no
Asaas, avisado pelo webhook, `decidido_por_tipo = 'sistema'`) -> `externo`; `decidido_por_tipo = 'equipe'` (`decidir_reembolso` com
`Ator` da equipe, `decidido_por_id` = `equipe.id`) -> `equipe`; qualquer outro caso (`'sistema'` com `aprovado por prazo`, da rotina
`aprovar_vencidos`) -> `prazo`. Quem decidiu: `equipe` -> `{tipo, nome}` com o nome por JOIN em `equipe` (nunca o id nem o e-mail;
`nome` nulo se a pessoa não existe mais); `sistema` -> `{tipo: "sistema", nome: null}`; sem tipo -> `null`.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import re
import secrets
from datetime import date, datetime, timezone

from app.asaas.client import AsaasClient
from app.db import Banco, transacao
from app.servicos import permissoes
from app.servicos.acesso_plugin import FUSO_BRASILIA
from app.servicos.assinaturas import MOTIVOS_RECUSA, PRAZO_REEMBOLSO_DIAS, ROTULOS_MOTIVO_RECUSA, _so_digitos
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.clientes_equipe import (FATURAS_MAX, FORMA_FATURA, SITUACAO_FATURA, _centavos, _data, _equipe, _iso_epoch,
                                          _iso_texto, _plano)
from app.servicos.registro import auditar_em

log = logging.getLogger("app.reembolsos_equipe")

ABAS = ("para_decidir", "em_analise", "decididos")
LIMITE_PADRAO, LIMITE_MAX = 25, 50
CURSOR_MAX = 512
TEXTO_MAX = 1000  # igual ao limite de gravação de `melhorar` (billing.PedidoReembolso)
FOTO_MAX = 100_000  # blob de uso maior que isto não é lido
IAS_MAX, IA_NOME_MAX = 20, 40
ESTORNAVEIS = frozenset({"CONFIRMED", "RECEIVED"})  # as mesmas cobranças que `decidir_reembolso` estorna
ESTADOS_DECISAO = frozenset({"em_curso", "nao_confirmado"})

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+")
_B64 = re.compile(r"[A-Za-z0-9_-]+")
_CHAVE_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
_CHAVE_INSTANTE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_CHAVE_DA_ABA = {"para_decidir": _CHAVE_DATA, "em_analise": _CHAVE_DATA, "decididos": _CHAVE_INSTANTE}

# Chave do HMAC do cursor: uma por processo (ver o topo do módulo).
_CHAVE_CURSOR = secrets.token_bytes(32)

# SQL fixo: o texto vem só destas constantes (a aba escolhe o pedaço; filtros e posição entram como parâmetros `?`).
_SELECT = (
    "SELECT p.id, p.usuario_id, p.situacao, p.pedido_em, p.prazo, p.revisao_manual, p.origem, p.subscription_id, p.feedback_id,"
    " p.decisao_pendente, p.decisao_estado, p.decidido_em, p.decidido_por_tipo, p.motivo_recusa,"
    " u.nome AS cliente_nome, u.email AS cliente_email, e.nome AS decidido_nome,"
    " a.subscription_id AS atual_sub, a.plano AS atual_plano, a.primeira_paga_em AS atual_paga,"
    # `x.usuario_id = p.usuario_id` usa o índice `assinaturas_anteriores_usuario` (só `subscription_id` varreria a tabela por linha) e
    # impede que a assinatura anterior de OUTRA conta com o mesmo id apareça.
    " (SELECT x.plano FROM assinaturas_anteriores x WHERE x.usuario_id = p.usuario_id AND x.subscription_id = p.subscription_id"
    " ORDER BY x.id DESC LIMIT 1) AS ant_plano,"
    " (SELECT x.primeira_paga_em FROM assinaturas_anteriores x WHERE x.usuario_id = p.usuario_id AND x.subscription_id = p.subscription_id"
    " ORDER BY x.id DESC LIMIT 1) AS ant_paga"
    " FROM pedidos_reembolso p"
    " LEFT JOIN usuarios u ON u.id = p.usuario_id"
    " LEFT JOIN assinaturas a ON a.usuario_id = p.usuario_id"
    " LEFT JOIN equipe e ON e.id = p.decidido_por_id AND p.decidido_por_tipo = 'equipe'"
)
_ONDE = {
    "para_decidir": " WHERE p.situacao = 'em_analise' AND p.decisao_pendente IS NULL",
    "em_analise": " WHERE p.situacao = 'em_analise' AND p.decisao_pendente IS NOT NULL",
    "decididos": " WHERE p.situacao IN ('aprovado', 'recusado')",
}
_ORDEM = {
    "para_decidir": " ORDER BY p.prazo, p.id", "em_analise": " ORDER BY p.prazo, p.id",
    "decididos": " ORDER BY p.decidido_em DESC, p.id DESC",
}
_DEPOIS = {
    "para_decidir": " AND (p.prazo > ? OR (p.prazo = ? AND p.id > ?))", "em_analise": " AND (p.prazo > ? OR (p.prazo = ? AND p.id > ?))",
    "decididos": " AND (p.decidido_em < ? OR (p.decidido_em = ? AND p.id < ?))",
}
_FILTRO_REVISAO = " AND p.revisao_manual = ?"
_FILTRO_VENCIDO = {1: " AND p.situacao = 'em_analise' AND p.prazo < ?", 0: " AND NOT (p.situacao = 'em_analise' AND p.prazo < ?)"}
_CONTAGENS = (
    "SELECT (SELECT COUNT(*) FROM pedidos_reembolso WHERE situacao = 'em_analise' AND decisao_pendente IS NULL) AS para_decidir,"
    " (SELECT COUNT(*) FROM pedidos_reembolso WHERE situacao = 'em_analise' AND decisao_pendente IS NOT NULL) AS em_analise,"
    " (SELECT COUNT(*) FROM pedidos_reembolso WHERE situacao IN ('aprovado', 'recusado')) AS decididos,"
    " (SELECT COUNT(*) FROM pedidos_reembolso WHERE situacao = 'em_analise' AND prazo < ?) AS vencidos"
)
_SQL_MESMA_CONTA = "SELECT 1 FROM pedidos_reembolso p WHERE p.situacao = 'aprovado' AND p.id <> ? AND p.usuario_id = ? LIMIT 1"
# Mesma comparação de `assinaturas._JA_TEVE_REEMBOLSO_APROVADO` (documento sem pontuação, por JOIN, nada copiado), mas devolvendo a conta.
_SQL_MESMO_DOCUMENTO = (
    "SELECT p.usuario_id FROM pedidos_reembolso p WHERE p.situacao = 'aprovado' AND p.id <> ? AND p.usuario_id IN ("
    " SELECT outra.usuario_id FROM assinantes outra JOIN assinantes esta ON " + _so_digitos("outra.cpf_cnpj") + " = "
    + _so_digitos("esta.cpf_cnpj") + " WHERE esta.usuario_id = ? AND outra.usuario_id <> esta.usuario_id AND "
    + _so_digitos("esta.cpf_cnpj") + " <> '') ORDER BY p.id LIMIT 1"
)


# ---------------------------------------------------------------- hoje, máscara

def hoje_em_sao_paulo(agora: datetime) -> date:
    """Data de São Paulo (UTC-3 fixo) de um instante com fuso."""
    return agora.astimezone(FUSO_BRASILIA).date()


def _hoje() -> date:
    return hoje_em_sao_paulo(datetime.now(timezone.utc))


def mascarar_email(email: object) -> str:
    """Parte local com 1 letra: `***@domínio`; com 2: a primeira letra; com 3 ou mais: as duas primeiras (nunca a parte local inteira).
    Malformado: `***`."""
    if not isinstance(email, str) or len(email) > 254 or not _EMAIL.fullmatch(email):
        return "***"
    local, _, dominio = email.partition("@")
    return f"{local[:max(0, min(2, len(local) - 1))]}***@{dominio}"


# ---------------------------------------------------------------- cursor

def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def _assinar(carga_b64: str) -> str:
    return _b64(hmac.new(_CHAVE_CURSOR, carga_b64.encode("ascii"), hashlib.sha256).digest())


def _codificar_cursor(carga: dict) -> str:
    carga_b64 = _b64(json.dumps(carga, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{carga_b64}.{_assinar(carga_b64)}"


def _cursor_invalido() -> ErroDeNegocio:
    # Mensagem única, sem eco do cursor: não diz se foi assinatura, formato, aba ou filtro.
    return ErroDeNegocio(422, "cursor_invalido", "Esta página não vale mais. Recarregue a lista desde o começo.")


def _decodificar_cursor(token: object, aba: str, revisao: int | None, vencido: int | None) -> tuple[str, int]:
    """Posição `(chave de ordem, id)` do último item da página anterior. Qualquer defeito, assinatura errada ou cursor de outra
    aba/combinação de filtros: 422 `cursor_invalido`. A assinatura é conferida ANTES de ler o conteúdo."""
    if not isinstance(token, str) or not token or len(token) > CURSOR_MAX:
        raise _cursor_invalido()
    partes = token.split(".")
    if len(partes) != 2 or not all(_B64.fullmatch(p) for p in partes):
        raise _cursor_invalido()
    carga_b64, assinatura = partes
    if not hmac.compare_digest(assinatura.encode("ascii"), _assinar(carga_b64).encode("ascii")):
        raise _cursor_invalido()
    try:
        carga = json.loads(base64.urlsafe_b64decode(carga_b64 + "=" * (-len(carga_b64) % 4)))
    except (ValueError, TypeError):
        raise _cursor_invalido() from None
    if not isinstance(carga, dict) or set(carga) != {"a", "r", "v", "k", "i"} or carga["a"] != aba:
        raise _cursor_invalido()
    for chave, atual in (("r", revisao), ("v", vencido)):
        if type(carga[chave]) is not type(atual) or carga[chave] != atual:  # `True` não vale por `1`; `None` só com `None`
            raise _cursor_invalido()
    k, i = carga["k"], carga["i"]
    if not isinstance(k, str) or not _CHAVE_DA_ABA[aba].fullmatch(k) or type(i) is not int or not 1 <= i <= 10 ** 12:
        raise _cursor_invalido()
    return k, i


# ---------------------------------------------------------------- montagem do item

def _dia_local(instante: object) -> date | None:
    """`datetime('now')` do SQLite (UTC) -> a data em São Paulo."""
    if not isinstance(instante, str):
        return None
    try:
        return datetime.strptime(instante[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone(FUSO_BRASILIA).date()
    except ValueError:
        return None


def _plano_e_primeiro_pagamento(r: dict) -> tuple[str | None, str | None]:
    """Plano e data da primeira cobrança paga da assinatura DO PEDIDO: a atual se o `subscription_id` bate, senão a anterior. Sem
    `subscription_id` no pedido (ou assinatura desconhecida): `(None, None)` (não inventa)."""
    sid = r["subscription_id"]
    if not isinstance(sid, str) or not sid:
        return None, None
    if r["atual_sub"] == sid:
        return r["atual_plano"], r["atual_paga"]
    return r["ant_plano"], r["ant_paga"]


def _dia_n(pedido_em: object, pago_em: str | None) -> int | None:
    """(data do pedido em São Paulo - data da primeira cobrança paga) + 1. Desconhecido, ou pedido antes do pagamento (dado torto): None."""
    pedido, pago = _dia_local(pedido_em), _data(pago_em)
    if pedido is None or pago is None:
        return None
    n = (pedido - date.fromisoformat(pago)).days + 1
    return n if n >= 1 else None


def _aba_da_linha(r: dict) -> str:
    if r["situacao"] != "em_analise":
        return "decididos"
    return "para_decidir" if r["decisao_pendente"] is None else "em_analise"


def _decisao(r: dict) -> dict:
    tipo = r["decidido_por_tipo"]
    if r["origem"] == "externo":
        origem = "externo"
    elif tipo == "equipe":
        origem = "equipe"
    else:
        origem = "prazo"
    if tipo == "equipe":
        por = {"tipo": "equipe", "nome": r["decidido_nome"] if isinstance(r["decidido_nome"], str) else None}
    elif tipo == "sistema":
        por = {"tipo": "sistema", "nome": None}
    else:
        por = None
    return {"resultado": r["situacao"], "origem": origem, "motivoRecusa": r["motivo_recusa"] if r["motivo_recusa"] in MOTIVOS_RECUSA else None,
            "decididoEm": _iso_texto(r["decidido_em"]), "decididoPor": por}


def _item(r: dict, hoje: date) -> dict:
    aba = _aba_da_linha(r)
    aberto = r["situacao"] == "em_analise"
    plano, pago_em = _plano_e_primeiro_pagamento(r)
    prazo = _data(r["prazo"])
    item = {
        "id": r["id"], "situacao": r["situacao"], "aba": aba,
        "cliente": {"id": r["usuario_id"], "nome": r["cliente_nome"] if isinstance(r["cliente_nome"], str) else None,
                    "emailMascarado": mascarar_email(r["cliente_email"])},
        "plano": _plano(plano), "pedidoEm": _iso_texto(r["pedido_em"]), "prazo": prazo,
        "vencido": bool(aberto and prazo is not None and prazo < hoje.isoformat()),
        "diaN": _dia_n(r["pedido_em"], pago_em), "pagoEm": _data(pago_em), "revisaoManual": bool(r["revisao_manual"]),
        "origem": "externo" if r["origem"] == "externo" else "cliente",
        "decisaoEstado": r["decisao_estado"] if aberto and r["decisao_estado"] in ESTADOS_DECISAO else None,
    }
    if aba == "decididos":
        item["decisao"] = _decisao(r)
    return item


def _auditar_leitura(banco: Banco, ator: Ator, acao: str, alvo_tipo: str | None, alvo_id: str | None, ip: str | None) -> None:
    with transacao(banco) as con:
        auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao=acao, alvo_tipo=alvo_tipo, alvo_id=alvo_id, motivo=None, ip=ip, aparelho=None)


def _entrada_invalida() -> ErroDeNegocio:
    return ErroDeNegocio(422, "parametro_invalido", "Parâmetro de consulta inválido.")


# ---------------------------------------------------------------- fila

def fila(banco: Banco, ator: Ator, *, aba: str = "para_decidir", revisao: int | None = None, vencido: int | None = None,
         limite: int = LIMITE_PADRAO, cursor: str | None = None, ip: str | None = None, hoje: date | None = None) -> dict:
    """Uma página da aba, `contagens` e `proximoCursor` (None na última página). Grava `ver_fila_reembolsos` antes de devolver."""
    _equipe(ator, "ver_reembolsos")
    if aba not in ABAS or any(v is not None and (type(v) is not int or v not in (0, 1)) for v in (revisao, vencido)):
        raise _entrada_invalida()
    if type(limite) is not int or not 1 <= limite <= LIMITE_MAX:
        raise _entrada_invalida()
    depois = _decodificar_cursor(cursor, aba, revisao, vencido) if cursor is not None else None
    hoje = hoje or _hoje()
    hoje_txt = hoje.isoformat()

    sql, args = _SELECT + _ONDE[aba], []
    if revisao is not None:
        sql, args = sql + _FILTRO_REVISAO, args + [revisao]
    if vencido is not None:
        sql, args = sql + _FILTRO_VENCIDO[vencido], args + [hoje_txt]
    if depois is not None:
        sql, args = sql + _DEPOIS[aba], args + [depois[0], depois[0], depois[1]]
    linhas = banco.todos(sql + _ORDEM[aba] + " LIMIT ?", *args, limite + 1)  # uma a mais só para saber se há próxima página
    c = banco.um(_CONTAGENS, hoje_txt)

    pagina = linhas[:limite]
    proximo = None
    if len(linhas) > limite:
        ultimo = pagina[-1]
        chave = ultimo["decidido_em"] if aba == "decididos" else ultimo["prazo"]
        if isinstance(chave, str) and _CHAVE_DA_ABA[aba].fullmatch(chave):
            proximo = _codificar_cursor({"a": aba, "r": revisao, "v": vencido, "k": chave, "i": ultimo["id"]})
    dto = {"itens": [_item(r, hoje) for r in pagina],
           "contagens": {"paraDecidir": c["para_decidir"], "emAnalise": c["em_analise"], "decididos": c["decididos"], "vencidos": c["vencidos"]},
           "proximoCursor": proximo}
    _auditar_leitura(banco, ator, "ver_fila_reembolsos", None, None, ip)  # se falhar, nada sai
    return dto


# ---------------------------------------------------------------- detalhe

def _texto(valor: object) -> str:
    return valor[:TEXTO_MAX] if isinstance(valor, str) else ""


def _inteiro(v: object) -> bool:
    return type(v) is int and v >= 0


def _numero(v: object) -> bool:
    return type(v) in (int, float) and math.isfinite(v) and v >= 0


def _foto_de_uso(bruto: object) -> dict | None:
    """Foto de uso do plugin no momento do pedido, só os campos da lista. Blob ausente, ilegível, grande demais ou com QUALQUER campo
    de tipo errado: `None` (não mostra meia foto). Nunca levanta."""
    if not isinstance(bruto, str) or not bruto.strip() or len(bruto) > FOTO_MAX:
        return None
    try:
        b = json.loads(bruto)
    except (ValueError, RecursionError):
        return None
    chaves = ("baixou", "downloads", "primeira_conexao", "ultima_conexao", "dias_de_uso", "perguntas", "ias")
    if not isinstance(b, dict) or any(k not in b for k in chaves):
        return None
    if (not isinstance(b["baixou"], bool) or not _inteiro(b["downloads"]) or not _inteiro(b["perguntas"]) or not _numero(b["dias_de_uso"])
            or any(b[k] is not None and not _numero(b[k]) for k in ("primeira_conexao", "ultima_conexao"))
            or not isinstance(b["ias"], list) or len(b["ias"]) > IAS_MAX):
        return None
    ias = []
    for i in b["ias"]:
        if not isinstance(i, dict) or not isinstance(i.get("ia"), str) or not 0 < len(i["ia"]) <= IA_NOME_MAX or not _inteiro(i.get("perguntas")):
            return None
        ias.append({"ia": i["ia"], "perguntas": i["perguntas"]})
    return {"baixou": b["baixou"], "downloads": b["downloads"], "primeiraConexao": _iso_epoch(b["primeira_conexao"]),
            "ultimaConexao": _iso_epoch(b["ultima_conexao"]), "diasEntrePrimeiraEUltima": float(b["dias_de_uso"]), "perguntas": b["perguntas"],
            "ias": ias}


def _revisao(banco: Banco, r: dict) -> dict:
    """Por que o pedido está em revisão manual (SEC-021): a própria conta já teve pedido aprovado (`mesma_conta`) ou outra conta com o
    mesmo CPF/CNPJ teve (`mesmo_documento`, com o id dessa conta). Nunca devolve o documento. Se nenhum aprovado é achado (a conta ou
    o comprador da outra foi apagado depois), diz `mesmo_documento` sem conta: o marcador existe, a origem sumiu."""
    if banco.um(_SQL_MESMA_CONTA, r["id"], r["usuario_id"]):
        return {"tipo": "mesma_conta", "outraContaId": None}
    outra = banco.um(_SQL_MESMO_DOCUMENTO, r["id"], r["usuario_id"])
    return {"tipo": "mesmo_documento", "outraContaId": outra["usuario_id"] if outra else None}


def _pagamentos(asaas: AsaasClient, subscription_id: str) -> tuple[list[dict], int]:
    """Cobranças da assinatura do pedido: só `{data, valorCentavos, forma, situacao}` por código fechado (sem link, QR, linha digitável nem
    descrição); item malformado é descartado. O valor estornável soma (em centavos) tudo o que está `CONFIRMED`/`RECEIVED` com valor
    válido, mesmo que a data torta tire o item da lista: é o que a decisão estornaria."""
    brutas = asaas.cobrancas_da_assinatura(subscription_id)
    if not isinstance(brutas, list):
        raise ValueError("resposta do Asaas fora do formato")
    lista, estornavel = [], 0
    for c in brutas:
        if not isinstance(c, dict):
            continue
        status = c.get("status") if isinstance(c.get("status"), str) else None
        valor = _centavos(c.get("value"))
        if status in ESTORNAVEIS and valor is not None:
            estornavel += valor
        situacao, vencimento = SITUACAO_FATURA.get(status) if status else None, _data(c.get("dueDate"))
        if not situacao or not vencimento or valor is None:
            continue
        forma = FORMA_FATURA.get(c.get("billingType"), "outra") if isinstance(c.get("billingType"), str) else "outra"
        lista.append({"data": _data(c.get("paymentDate")) or vencimento, "valorCentavos": valor, "forma": forma, "situacao": situacao})
    lista.sort(key=lambda p: p["data"], reverse=True)
    return lista[:FATURAS_MAX], estornavel


def fora_do_prazo_disponivel(dia_n: int | None) -> bool:
    """`fora_do_prazo` só pode ser dado a um pedido que o prazo de 7 dias realmente excluiria. Espelha `assinaturas.reembolsar`, que
    ACEITA o pedido enquanto `(data do pedido - primeira cobrança paga).days <= PRAZO_REEMBOLSO_DIAS`. `dia_n` é essa diferença + 1,
    então fora do prazo é `dia_n - 1 > PRAZO_REEMBOLSO_DIAS` (pago + 7 ainda é dentro do prazo). Dia desconhecido: indisponível."""
    return dia_n is not None and dia_n - 1 > PRAZO_REEMBOLSO_DIAS


def _motivos_de_recusa(dia_n: int | None) -> list[dict]:
    """Os 4 motivos da API, em ordem fixa; `fora_do_prazo` conforme `fora_do_prazo_disponivel`. Nunca existe um motivo "uso"."""
    return [{"id": i, "rotulo": ROTULOS_MOTIVO_RECUSA[i], "textoCliente": texto,
             "disponivel": fora_do_prazo_disponivel(dia_n) if i == "fora_do_prazo" else True}
            for i, texto in MOTIVOS_RECUSA.items()]


def detalhe(banco: Banco, asaas: AsaasClient, ator: Ator, pedido_id: int, ip: str | None = None, hoje: date | None = None) -> dict:
    """O item mais `revisao`, `questionario`, `fotoUso` (só com `ver_plugin_uso_no_reembolso`), `pagamentos`, `pagamentosErro`,
    `valorEstornavelCentavos` e `motivosRecusa`. Grava `ver_reembolso` antes de devolver."""
    _equipe(ator, "ver_reembolsos")
    r = banco.um(_SELECT + " WHERE p.id = ?", pedido_id) if type(pedido_id) is int and 1 <= pedido_id <= 10 ** 12 else None
    if not r:
        raise ErroDeNegocio(404, "pedido_inexistente", "Não encontramos este pedido.")
    dto = _item(r, hoje or _hoje())
    dto["revisao"] = _revisao(banco, r) if r["revisao_manual"] else None

    feedback = None
    if r["origem"] != "externo" and r["feedback_id"] is not None:
        feedback = banco.um("SELECT motivo, melhorar, uso_plugin FROM reembolso_feedback WHERE id = ? AND usuario_id = ?",
                            r["feedback_id"], r["usuario_id"])
    dto["questionario"] = {"motivo": _texto(feedback["motivo"]), "melhorar": _texto(feedback["melhorar"])} if feedback else None
    if permissoes.pode(ator.papel, ator.area, "ver_plugin_uso_no_reembolso"):
        dto["fotoUso"] = _foto_de_uso(feedback["uso_plugin"]) if feedback else None

    dto["pagamentos"], dto["pagamentosErro"], dto["valorEstornavelCentavos"] = None, None, None
    if r["situacao"] == "em_analise" and isinstance(r["subscription_id"], str) and r["subscription_id"]:
        try:
            dto["pagamentos"], dto["valorEstornavelCentavos"] = _pagamentos(asaas, r["subscription_id"])
        except Exception as e:  # noqa: BLE001 - rede, erro do Asaas ou resposta torta só derrubam este bloco
            log.warning("Falha ao ler as cobranças do pedido %s no Asaas (%s).", r["id"], type(e).__name__)
            dto["pagamentos"], dto["pagamentosErro"], dto["valorEstornavelCentavos"] = None, "asaas_indisponivel", None
    dto["motivosRecusa"] = _motivos_de_recusa(dto["diaN"])

    _auditar_leitura(banco, ator, "ver_reembolso", "conta", r["usuario_id"], ip)  # se falhar, nada sai
    return dto
