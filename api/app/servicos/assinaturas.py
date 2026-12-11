"""Regras da cobrança: assinar, trocar plano e forma, cancelar, reativar, reembolsar e o efeito do webhook.

Movido de app/billing.py no passo 2 da preparação (27/11/2026), sem mudar o comportamento: as rotas do cliente
continuam com o mesmo caminho e a mesma resposta. Cada função que muda algo recebe o `Ator`; o cliente só age sobre a
própria conta. O histórico e a auditoria entram no passo 4.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterator, NamedTuple

from app.asaas.client import AsaasClient, AsaasError
from app.db import Banco, transacao
from app.documentos import normalizar_documento
from app.servicos import intencoes_cobranca as ic
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.registro import registrar

# Item 25 da rodada de testes (25/11/2026): três planos. As especificações de cada um serão definidas depois.
PLANOS = {
    "bronze": {"nome": "Bronze", "valor": 19.90},
    "prata": {"nome": "Prata", "valor": 59.90},
    "ouro": {"nome": "Ouro", "valor": 119.90},
}
# Ordem dos planos, do menor ao maior (item 33): o cliente só troca para cima.
ORDEM = ["bronze", "prata", "ouro"]
FORMAS = {"cartao": "CREDIT_CARD", "pix": "PIX", "boleto": "BOLETO"}
FORMA_DE = {v: k for k, v in FORMAS.items()}
PRAZO_REEMBOLSO_DIAS = 7  # CDC, art. 49
STATUS_FINAIS = {"cancelado", "reembolsado"}
EM_ANALISE = "reembolso_em_analise"  # passo 6: acesso suspenso enquanto a equipe analisa o pedido
TRAVADOS = STATUS_FINAIS | {EM_ANALISE}  # eventos do Asaas não mexem nestes
PRAZO_ANALISE_DIAS_UTEIS = 2
# Recusa só com motivo desta lista (suporte-e-admin.md, seção 8); o texto vai para o cliente.
MOTIVOS_RECUSA = {
    "fora_do_prazo": "O pedido foi feito depois dos 7 dias da primeira cobrança paga.",
    "pagamento_nao_identificado": "Não encontramos pagamento confirmado para devolver.",
    "pedido_repetido": "Já existe outro pedido de reembolso para esta assinatura.",
    "indicio_de_fraude": "O pagamento tem indício de fraude e está sendo apurado com o meio de pagamento.",
}
# PLAN-012 C5: rótulo curto de cada motivo para a tela da equipe (o cliente só vê o texto acima). Mesmas chaves, mesma ordem.
ROTULOS_MOTIVO_RECUSA = {
    "fora_do_prazo": "Fora do prazo de 7 dias",
    "pagamento_nao_identificado": "Pagamento não identificado",
    "pedido_repetido": "Pedido repetido",
    "indicio_de_fraude": "Indício de fraude",
}
LIBERA = {"PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"}
SUSPENDE = {"PAYMENT_OVERDUE", "PAYMENT_CHARGEBACK_REQUESTED", "PAYMENT_REPROVED_BY_RISK_ANALYSIS"}
OPERACAO_MAX_SEGUNDOS = 120  # reserva esquecida (processo caiu no meio) deixa de valer depois disso
STATUS_A_ESTORNAR = frozenset({"CONFIRMED", "RECEIVED"})  # cobrança paga que ainda não foi devolvida
STATUS_ESTORNADOS = frozenset({"REFUNDED", "REFUND_REQUESTED", "REFUND_IN_PROGRESS"})  # a devolução já saiu (ou está saindo)
# PLAN-012 C6: o que a decisão de reembolso grava e o que ela limpa. Texto fixo (nome de coluna), nunca entrada de usuário.
_LIMPA_DECISAO = ("decisao_pendente = NULL, decisao_chave = NULL, decisao_iniciada_em = NULL, decisao_por_equipe = NULL, "
                  "decisao_estado = NULL")

log = logging.getLogger("app.assinaturas")


def proxima_cobranca(primeira: str, hoje: date | None = None) -> date:
    """Mesmo dia do mês da primeira cobrança paga, no primeiro mês que ainda está por vir."""
    hoje = hoje or date.today()
    base = date.fromisoformat(primeira)
    n = 1
    while True:
        ano, mes = divmod(base.month - 1 + n, 12)
        ano, mes = base.year + ano, mes + 1
        dia = min(base.day, [31, 29 if ano % 4 == 0 and (ano % 100 or ano % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mes - 1])
        d = date(ano, mes, dia)
        if d > hoje:
            return d
        n += 1


def tem_acesso(a: dict, hoje: date | None = None) -> bool:
    """Ativo libera; cancelado a pedido libera até acesso_ate (fim do período pago)."""
    if a["status_acesso"] != "ativo":
        return False
    return not a.get("acesso_ate") or (hoje or date.today()) <= date.fromisoformat(a["acesso_ate"])


def _sem_pedido_aberto(a: dict) -> None:
    if a["status_acesso"] == EM_ANALISE:
        raise ErroDeNegocio(409, "reembolso_em_analise", "Há um pedido de reembolso em análise. Aguarde a resposta da equipe.")


def dias_uteis_depois(inicio: date, n: int) -> date:
    """n dias úteis depois de `inicio` (sábado e domingo não contam; feriados ainda não)."""
    d = inicio
    while n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def erro_asaas(e: AsaasError) -> ErroDeNegocio:
    return ErroDeNegocio(400 if e.status < 500 else 502, e.codigo, e.descricao)


@contextmanager
def uma_operacao_por_vez(banco: Banco, usuario_id: str) -> Iterator[None]:
    """ARES-QA-003: conferir e depois agir deixava dois pedidos ao mesmo tempo (clique duplo, duas abas) passarem os
    dois pela conferência e criarem duas assinaturas cobradas no Asaas. A reserva é um INSERT na chave do usuário,
    atômico no SQLite: o segundo pedido falha na hora com 409, antes de qualquer chamada ao Asaas. Vale para qualquer
    ator: cliente e equipe mexendo na mesma conta ao mesmo tempo também recebem 409."""
    agora = time.time()
    banco.executar("DELETE FROM operacoes_cobranca WHERE usuario_id = ? AND iniciada < ?", usuario_id, agora - OPERACAO_MAX_SEGUNDOS)
    try:
        banco.executar("INSERT INTO operacoes_cobranca (usuario_id, iniciada) VALUES (?, ?)", usuario_id, agora)
    except sqlite3.IntegrityError:
        raise ErroDeNegocio(
            409, "em_andamento", "Já estamos processando um pedido desta conta. Aguarde alguns segundos e confira em Plano e pagamento."
        ) from None
    try:
        yield
    finally:
        banco.executar("DELETE FROM operacoes_cobranca WHERE usuario_id = ?", usuario_id)


def _assinatura(banco: Banco, usuario_id: str) -> dict | None:
    return banco.um("SELECT * FROM assinaturas WHERE usuario_id = ?", usuario_id)


# ---------- Leitura ----------
def _resumo_cobranca(asaas: AsaasClient, cob: dict) -> dict:
    out = {
        "id": cob["id"],
        "status": cob["status"],
        "valor": cob["value"],
        "vencimento": cob["dueDate"],
        "pago_em": cob.get("paymentDate"),
        "forma": FORMA_DE.get(cob["billingType"], cob["billingType"]),
        "fatura_url": cob.get("invoiceUrl"),
    }
    if cob["status"] in ("PENDING", "OVERDUE"):
        if cob["billingType"] == "PIX":
            qr = asaas.pix_qrcode(cob["id"])
            out["pix"] = {"copia_e_cola": qr["payload"], "imagem_base64": qr["encodedImage"], "expira_em": qr["expirationDate"]}
        elif cob["billingType"] == "BOLETO":
            linha = asaas.linha_digitavel(cob["id"])
            out["boleto"] = {"linha_digitavel": linha["identificationField"], "codigo_barras": linha["barCode"], "pdf_url": cob.get("bankSlipUrl")}
    return out


# PLAN-015 C7: no máximo uma consulta de reserva (D-D) ao Asaas por conta a cada 30 s. A marca fica na memória do processo (sem migração);
# com mais de um processo o limite vale por processo, o que ainda protege o Asaas de um Portal aberto em laço.
INTERVALO_CONSULTA_RESERVA = 30.0
SITUACOES_CONSULTAVEIS = frozenset({"pendente", "ativo", "suspenso"})  # TRAVADOS nunca são consultados
_consultas_reserva: dict[str, float] = {}
_MAX_MARCAS = 10_000


def _relogio() -> float:
    return time.monotonic()


def _pode_consultar(usuario_id: str) -> bool:
    """Reserva a vez da conta: True no máximo uma vez a cada `INTERVALO_CONSULTA_RESERVA` (conta também a leitura que falhar)."""
    agora = _relogio()
    ultima = _consultas_reserva.get(usuario_id)
    if ultima is not None and 0 <= agora - ultima < INTERVALO_CONSULTA_RESERVA:
        return False
    if len(_consultas_reserva) >= _MAX_MARCAS:
        for k in [k for k, v in _consultas_reserva.items() if agora - v >= INTERVALO_CONSULTA_RESERVA]:
            _consultas_reserva.pop(k, None)
    _consultas_reserva[usuario_id] = agora
    return True


def _conferir_situacao(banco: Banco, asaas: AsaasClient, a: dict) -> dict:
    """Consulta de reserva (C7): quando o webhook não chega, deriva a situação pelo que o Asaas diz AGORA (D-D) e grava. Falha de leitura ou de
    escrita: não muda nada e o Portal mostra o que tem."""
    from app.servicos import situacao_asaas  # import local: `situacao_asaas` importa este módulo

    try:
        situacao_asaas.atualizar(banco, asaas, a["subscription_id"], Ator.sistema("consulta_reserva"))
    except Exception as e:
        log.warning("consulta de reserva: não foi possível gravar a situação (%s)", type(e).__name__)
    return _assinatura(banco, a["usuario_id"]) or a


def resumo(banco: Banco, asaas: AsaasClient, usuario_id: str, *, consultar: bool = False) -> dict:
    """`consultar=True` (só o `GET /billing/assinatura`): depois de ler as cobranças, aplica a D-D se o Asaas diz outra coisa que o banco local."""
    a = _assinatura(banco, usuario_id)
    if not a:
        raise ErroDeNegocio(404, "sem_assinatura", "Esta conta ainda não tem assinatura.")
    try:
        cobrancas = asaas.cobrancas_da_assinatura(a["subscription_id"]) if a["status_acesso"] != "cancelado" else []
        cobrancas_out = [_resumo_cobranca(asaas, c) for c in cobrancas]
    except AsaasError as e:
        if e.status != 404:
            raise erro_asaas(e)
        cobrancas_out = []
    if consultar and a["status_acesso"] in SITUACOES_CONSULTAVEIS and _pode_consultar(usuario_id):
        a = _conferir_situacao(banco, asaas, a)
    titular = banco.um("SELECT nome FROM assinantes WHERE usuario_id = ?", usuario_id) or {}
    em_dia = a["status_acesso"] == "ativo" and not a["cancelada_em"]
    return {
        "usuario_id": usuario_id,
        "assinatura_id": a["subscription_id"],
        "plano": a["plano"],
        "valor": PLANOS[a["plano"]]["valor"],
        "forma": a["forma"],
        "final_cartao": a["final_cartao"],
        "nome_nota": titular.get("nome"),
        "status_acesso": a["status_acesso"],
        "tem_acesso": tem_acesso(a),
        "criada_em": a["criada_em"],
        "primeira_paga_em": a["primeira_paga_em"],
        "proxima_cobranca": proxima_cobranca(a["primeira_paga_em"]).isoformat() if em_dia and a["primeira_paga_em"] else None,
        "cancelada_em": a["cancelada_em"],
        "acesso_ate": a["acesso_ate"],
        "reembolso_em": a["reembolso_em"],
        "reembolso_pedido": pedido_de_reembolso(banco, usuario_id),
        "cobrancas": cobrancas_out,
    }


def plano_atual(banco: Banco, usuario_id: str) -> dict:
    """Leve, para o header (item 24): só o plano e se dá acesso, sem consultar o Asaas."""
    a = _assinatura(banco, usuario_id)
    if not a:
        return {"plano": None, "status_acesso": None, "tem_acesso": False}
    return {"plano": a["plano"], "status_acesso": a["status_acesso"], "tem_acesso": tem_acesso(a)}


def nota(banco: Banco, usuario_id: str) -> dict | None:
    return banco.um("SELECT nome, cpf_cnpj, endereco FROM assinantes WHERE usuario_id = ?", usuario_id)


# ---------- Mudanças ----------
def mudar_status(banco: Banco, subscription_id: str, novo: str, pago_em: str | None = None, ator: Ator | None = None) -> None:
    """Efeito de um evento do Asaas (ator = sistema). Cancelado e reembolsado não voltam por evento atrasado.
    PLAN-015 C6: leitura, mudança, marca do e-mail (SEC-045) e histórico numa transação só: ou tudo, ou nada (o webhook reaplica)."""
    with transacao(banco) as con:
        a = con.execute("SELECT usuario_id, status_acesso, primeira_paga_em FROM assinaturas WHERE subscription_id = ?", (subscription_id,)).fetchone()
        if not a or a["status_acesso"] in TRAVADOS:
            return
        con.execute(
            "UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = COALESCE(primeira_paga_em, ?), atualizado_em = datetime('now') WHERE subscription_id = ?",
            (novo, pago_em, subscription_id),
        )
        if pago_em and not a["primeira_paga_em"]:
            # ARES-SEC-045: a primeira cobrança paga marca o e-mail ATUAL da conta (pagou com A, trocou para B, excluiu, recriou
            # com A). Import local: demo importa assinaturas. Sem chave antiabuso forte não grava e não falha.
            from app.servicos import demo

            u = con.execute("SELECT email FROM usuarios WHERE id = ?", (a["usuario_id"],)).fetchone()
            if u:
                demo.marcar_email(banco, u["email"], con=con)
        if a["status_acesso"] != novo:
            ator = ator or Ator.sistema("asaas")
            con.execute(
                "INSERT INTO historico_conta (usuario_id, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?)",
                (a["usuario_id"], ator.tipo, ator.id, "situacao_da_assinatura",
                 json.dumps({"de": a["status_acesso"], "para": novo}, ensure_ascii=False)),
            )


def _cancelar_anterior_ainda_ativa(banco: Banco, asaas: AsaasClient, usuario_id: str) -> None:
    """PLAN-015 C5 (d): a linha anterior (cancelada/reembolsada) pode apontar para uma assinatura que no Asaas ainda cobra. Cancela antes de criar a
    nova (404 = já cancelada = sucesso). Falha: 502 e nada novo é criado."""
    a = _assinatura(banco, usuario_id)
    if not a or a["status_acesso"] not in STATUS_FINAIS:
        return
    try:
        try:
            atual = asaas.obter_assinatura(a["subscription_id"])
        except AsaasError as e:
            if e.status == 404:
                return
            raise
        if atual.get("deleted") is True or atual.get("status") == "INACTIVE":
            return
        cancelar_assinatura_no_asaas(asaas, a["subscription_id"])
    except AsaasError:
        log.warning("assinar: não foi possível encerrar a assinatura anterior no Asaas (conta %s)", usuario_id)
        raise ErroDeNegocio(502, "anterior_nao_encerrada", "Não foi possível encerrar a assinatura anterior agora. Tente de novo em instantes.") from None


def _reconciliar_intencoes(banco: Banco, asaas: AsaasClient, usuario_id: str) -> dict | None:
    """PLAN-015 C5 (a): intenção `incerta` ou `em_curso` velha da pessoa: lê no Asaas pela `externalReference`. Achou ativa: devolve a intenção
    (com `subscription_id`) para adotar; não achou: `sem_efeito`."""
    adotada = None
    for i in ic.pendentes_da_pessoa(banco, usuario_id):
        try:
            achadas = asaas.listar_assinaturas(external_reference=ic.referencia(usuario_id, i["id"]))
        except AsaasError as e:
            raise erro_asaas(e)
        viva = next((s for s in achadas if s.get("status") == "ACTIVE" and not s.get("deleted")), None)
        if viva and adotada is None:
            adotada = {**i, "subscription_id": viva["id"]}
        elif not viva:
            ic.marcar_sem_efeito(banco, i["id"])
    return adotada


def _rede_de_seguranca(banco: Banco, asaas: AsaasClient, usuario_id: str, plano: str, forma: str, customer_id: str) -> None:
    """PLAN-015 C5 (b): assinatura ativa do cliente no Asaas que não é a local nem uma das anteriores: NÃO cria outra e nunca adota (não nasceu de
    uma intenção nossa). Fica uma intenção `incerta` para a equipe ver."""
    try:
        ativas = asaas.listar_assinaturas(customer=customer_id, status="ACTIVE")
    except AsaasError as e:
        raise erro_asaas(e)
    conhecidas = {r["subscription_id"] for r in banco.todos("SELECT subscription_id FROM assinaturas_anteriores WHERE usuario_id = ?", usuario_id)}
    local = _assinatura(banco, usuario_id)
    if local:
        conhecidas.add(local["subscription_id"])
    if any(s["id"] not in conhecidas for s in ativas):
        ic.marcar_incerta(banco, ic.criar(banco, usuario_id, plano, forma))
        raise ErroDeNegocio(409, "conferir_assinatura", "Já existe uma assinatura em processamento. Confira em Plano e pagamento.")


def _gravar_nova(banco: Banco, usuario_id: str, intencao_id: str, sub: dict, plano: str, forma: str, final_cartao: str | None) -> None:
    """Numa transação: copia a anterior para `assinaturas_anteriores` (ARES-SEC-021), `UPDATE` explícito se a linha existe (só se o estado for
    final; senão 409 sem substituir) ou `INSERT` se não existe, e a intenção `concluida`. Sem `INSERT OR REPLACE`."""
    hoje = date.today().isoformat()
    with banco.trava, banco.con:
        atual = banco.con.execute("SELECT status_acesso FROM assinaturas WHERE usuario_id = ?", (usuario_id,)).fetchone()
        if atual is None:
            banco.con.execute(
                "INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, final_cartao) VALUES (?, ?, ?, ?, 'pendente', ?, ?)",
                (usuario_id, sub["id"], plano, forma, hoje, final_cartao),
            )
        else:
            if atual["status_acesso"] not in STATUS_FINAIS:
                raise ErroDeNegocio(409, "ja_assinante", "Esta conta já tem uma assinatura. Troque o plano ou a forma de pagamento no Portal.")
            banco.con.execute(
                "INSERT INTO assinaturas_anteriores (usuario_id, subscription_id, plano, forma, status_acesso, criada_em,"
                " primeira_paga_em, cancelada_em, acesso_ate, reembolso_em, final_cartao)"
                " SELECT usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em,"
                " cancelada_em, acesso_ate, reembolso_em, final_cartao FROM assinaturas WHERE usuario_id = ?",
                (usuario_id,),
            )
            banco.con.execute(
                "UPDATE assinaturas SET subscription_id = ?, plano = ?, forma = ?, status_acesso = 'pendente', primeira_paga_em = NULL, criada_em = ?,"
                " final_cartao = ?, cancelada_em = NULL, acesso_ate = NULL, reembolso_em = NULL, atualizado_em = datetime('now')"
                " WHERE usuario_id = ? AND status_acesso IN ('cancelado', 'reembolsado')",
                (sub["id"], plano, forma, hoje, final_cartao, usuario_id),
            )
        banco.con.execute(
            "UPDATE cobranca_intencoes SET estado = 'concluida', subscription_id = ?, atualizada_em = ? WHERE id = ?",
            (sub["id"], time.time(), intencao_id),
        )


def assinar(
    banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str, email: str, *,
    nome: str, cpf_cnpj: str, plano: str, forma: str, cartao: dict | None = None, ip: str = "127.0.0.1",
) -> dict:
    ator.pode_agir_sobre(usuario_id)
    with uma_operacao_por_vez(banco, usuario_id):
        doc = normalizar_documento(cpf_cnpj)  # ARES-QA-009: dígito verificador conferido na API
        if not doc or len(nome.strip()) < 2:
            raise ErroDeNegocio(422, "dados_invalidos", "Informe o nome ou a razão social e um CPF ou CNPJ válido.")
        atual = banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = ?", usuario_id)
        if atual and atual["status_acesso"] not in STATUS_FINAIS:
            raise ErroDeNegocio(409, "ja_assinante", "Esta conta já tem uma assinatura. Troque o plano ou a forma de pagamento no Portal.")
        if forma == "cartao" and not cartao:
            raise ErroDeNegocio(422, "cartao_obrigatorio", "Informe os dados do cartão.")

        p = PLANOS[plano]
        hoje = date.today()
        vencimento = hoje + timedelta(days=3) if forma == "boleto" else hoje
        try:
            cliente = banco.um("SELECT customer_id FROM assinantes WHERE usuario_id = ?", usuario_id)
            if not cliente:
                novo = asaas.criar_cliente(name=nome, email=email, cpfCnpj=doc, externalReference=usuario_id)
                banco.executar(
                    "INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?, ?, ?, ?, ?)",
                    usuario_id, email, nome, novo["cpfCnpj"], novo["id"],
                )
                cliente = {"customer_id": novo["id"]}
        except AsaasError as e:
            raise erro_asaas(e)

        # PLAN-015 C5 (item 37). Ordem: (d) cancela a anterior que ainda cobra, (a) reconcilia intenção sem resposta, (b) rede de segurança,
        # (c) grava a intenção e só então chama o Asaas.
        _cancelar_anterior_ainda_ativa(banco, asaas, usuario_id)
        adotada = _reconciliar_intencoes(banco, asaas, usuario_id)
        if adotada:
            sub, plano, forma, final_cartao = {"id": adotada["subscription_id"]}, adotada["plano"], adotada["forma"], None
        else:
            _rede_de_seguranca(banco, asaas, usuario_id, plano, forma, cliente["customer_id"])
            iid = ic.criar(banco, usuario_id, plano, forma)
            corpo = {
                "customer": cliente["customer_id"],
                "billingType": FORMAS[forma],
                "value": p["valor"],
                "nextDueDate": vencimento.isoformat(),
                "cycle": "MONTHLY",
                "description": f"Assinatura Órbita {p['nome']}",
                "externalReference": ic.referencia(usuario_id, iid),
            }
            if cartao:
                c = cartao
                corpo["creditCard"] = {"holderName": c["titular"], "number": c["numero"], "expiryMonth": c["mes"], "expiryYear": c["ano"], "ccv": c["cvv"]}
                corpo["creditCardHolderInfo"] = {
                    "name": nome, "email": email, "cpfCnpj": doc, "postalCode": c["cep"], "addressNumber": c["numero_endereco"], "phone": c["telefone"],
                }
                corpo["remoteIp"] = ip
            try:
                sub = asaas.criar_assinatura(**corpo)
            except AsaasError as e:
                # Erro certo: nada foi criado, a reserva é liberada e o próximo pedido passa. Ambíguo: pode ter criado; fica `incerta`.
                (ic.marcar_incerta if e.ambiguo else ic.marcar_sem_efeito)(banco, iid)
                raise erro_asaas(e)
            final_cartao = cartao["numero"][-4:] if cartao else None
            _gravar_nova(banco, usuario_id, iid, sub, plano, forma, final_cartao)
        if adotada:
            _gravar_nova(banco, usuario_id, adotada["id"], sub, plano, forma, final_cartao)
        registrar(banco, ator, usuario_id, "assinou", {"plano": plano, "forma": forma})
        # O webhook é quem libera. Se o pagamento já veio confirmado (cartão), aplica a mesma regra na hora (D-D, `situacao_asaas`), de forma
        # idempotente: o evento que chegar depois não muda nada. Depois, aplica os eventos que chegaram ANTES de a linha local existir (A5-6).
        from app.servicos import situacao_asaas, webhook_asaas

        situacao_asaas.atualizar(banco, asaas, sub["id"])
        webhook_asaas.reaplicar_da_assinatura(banco, asaas, sub["id"])
        return resumo(banco, asaas, usuario_id)


def salvar_nota(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str, *, nome: str, cpf_cnpj: str, endereco: str | None) -> dict:
    ator.pode_agir_sobre(usuario_id)
    a = banco.um("SELECT customer_id FROM assinantes WHERE usuario_id = ?", usuario_id)
    if not a:
        raise ErroDeNegocio(409, "sem_cadastro", "Os dados da nota são informados na primeira compra.")
    nome = nome.strip()
    doc = normalizar_documento(cpf_cnpj)  # ARES-QA-009: antes só contava 11 ou 14 dígitos
    if len(nome) < 2 or not doc:
        raise ErroDeNegocio(422, "dados_invalidos", "Informe o nome ou a razão social e um CPF ou CNPJ válido.")
    endereco = (endereco or "").strip() or None
    try:
        extra = {"address": endereco} if endereco else {}
        asaas.atualizar_cliente(a["customer_id"], name=nome, cpfCnpj=doc, **extra)
    except AsaasError as e:
        raise erro_asaas(e)
    banco.executar("UPDATE assinantes SET nome = ?, cpf_cnpj = ?, endereco = ? WHERE usuario_id = ?", nome, doc, endereco, usuario_id)
    registrar(banco, ator, usuario_id, "dados_da_nota")  # sem o CPF/CNPJ no histórico
    return {"nome": nome, "cpf_cnpj": doc, "endereco": endereco}


def trocar_plano(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str, plano: str) -> dict:
    """Item 33: o cliente só sobe de plano, com a assinatura ativa. O novo valor vale nas próximas cobranças (como fica
    a cobrança proporcional no meio do mês: a definir, ARES-QA-008). Plano igual ou menor: 409."""
    ator.pode_agir_sobre(usuario_id)
    with uma_operacao_por_vez(banco, usuario_id):
        a = _assinatura(banco, usuario_id)
        if not a or not tem_acesso(a) or a["cancelada_em"]:
            raise ErroDeNegocio(409, "sem_assinatura_ativa", "O upgrade precisa de uma assinatura ativa.")
        if ORDEM.index(plano) <= ORDEM.index(a["plano"]):
            raise ErroDeNegocio(409, "nao_e_upgrade", "Por aqui só dá para subir de plano. Para um plano menor, fale com a equipe.")
        novo = PLANOS[plano]
        try:
            asaas.atualizar_assinatura(a["subscription_id"], value=novo["valor"], description=f"Assinatura Órbita {novo['nome']}", updatePendingPayments=True)
        except AsaasError as e:
            raise erro_asaas(e)
        banco.executar("UPDATE assinaturas SET plano = ?, atualizado_em = datetime('now') WHERE usuario_id = ?", plano, usuario_id)
        registrar(banco, ator, usuario_id, "trocou_plano", {"de": a["plano"], "para": plano})
        return resumo(banco, asaas, usuario_id)


def trocar_forma(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str, forma: str) -> dict:
    ator.pode_agir_sobre(usuario_id)
    with uma_operacao_por_vez(banco, usuario_id):
        # Para o cartão, a decisão entre a página segura do Asaas e o formulário próprio ainda está em aberto (S3).
        a = _assinatura(banco, usuario_id)
        if not a or a["status_acesso"] in STATUS_FINAIS:
            raise ErroDeNegocio(404, "sem_assinatura", "Não há assinatura ativa para trocar a forma de pagamento.")
        _sem_pedido_aberto(a)
        try:
            asaas.atualizar_assinatura(a["subscription_id"], billingType=FORMAS[forma], updatePendingPayments=True)
        except AsaasError as e:
            raise erro_asaas(e)
        banco.executar("UPDATE assinaturas SET forma = ?, atualizado_em = datetime('now') WHERE usuario_id = ?", forma, usuario_id)
        registrar(banco, ator, usuario_id, "trocou_forma", {"de": a["forma"], "para": forma})
        return resumo(banco, asaas, usuario_id)


def cancelar(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str) -> dict:
    ator.pode_agir_sobre(usuario_id)
    with uma_operacao_por_vez(banco, usuario_id):
        a = _assinatura(banco, usuario_id)
        if not a or a["status_acesso"] in STATUS_FINAIS:
            raise ErroDeNegocio(404, "sem_assinatura", "Não há assinatura para cancelar.")
        _sem_pedido_aberto(a)
        if a["cancelada_em"]:
            raise ErroDeNegocio(409, "ja_cancelada", "O cancelamento já foi pedido.")
        try:
            if a["status_acesso"] == "ativo" and a["primeira_paga_em"]:
                # Termos de uso: o acesso segue até o fim do período pago. No Asaas, endDate encerra a assinatura
                # nessa data, sem novas cobranças; reativar é só apagar o endDate.
                fim = proxima_cobranca(a["primeira_paga_em"])
                asaas.atualizar_assinatura(a["subscription_id"], endDate=(fim - timedelta(days=1)).isoformat())
                banco.executar(
                    "UPDATE assinaturas SET cancelada_em = ?, acesso_ate = ?, atualizado_em = datetime('now') WHERE usuario_id = ?",
                    date.today().isoformat(), fim.isoformat(), usuario_id,
                )
            else:
                # Nunca pago (ou suspenso): não há período a respeitar; encerra na hora.
                asaas.cancelar_assinatura(a["subscription_id"])
                banco.executar(
                    "UPDATE assinaturas SET status_acesso = 'cancelado', cancelada_em = ?, atualizado_em = datetime('now') WHERE usuario_id = ?",
                    date.today().isoformat(), usuario_id,
                )
        except AsaasError as e:
            raise erro_asaas(e)
        registrar(banco, ator, usuario_id, "cancelou")
        return resumo(banco, asaas, usuario_id)


def reativar(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str) -> dict:
    ator.pode_agir_sobre(usuario_id)
    with uma_operacao_por_vez(banco, usuario_id):
        a = _assinatura(banco, usuario_id)
        if not a or not a["cancelada_em"] or not tem_acesso(a):
            raise ErroDeNegocio(409, "nao_reativavel", "Não há cancelamento em andamento para desfazer. Assine de novo pelo site.")
        try:
            asaas.atualizar_assinatura(a["subscription_id"], endDate=None)
        except AsaasError as e:
            raise erro_asaas(e)
        banco.executar("UPDATE assinaturas SET cancelada_em = NULL, acesso_ate = NULL, atualizado_em = datetime('now') WHERE usuario_id = ?", usuario_id)
        registrar(banco, ator, usuario_id, "reativou")
        return resumo(banco, asaas, usuario_id)


def pedido_de_reembolso(banco: Banco, usuario_id: str) -> dict | None:
    """O pedido mais recente da conta, para a trilha do Portal (sem a foto de uso nem quem decidiu)."""
    p = banco.um(
        "SELECT id, situacao, pedido_em, prazo, decidido_em, motivo_recusa FROM pedidos_reembolso"
        " WHERE usuario_id = ? ORDER BY id DESC LIMIT 1",
        usuario_id,
    )
    if p and p["motivo_recusa"]:
        p["motivo_recusa_texto"] = MOTIVOS_RECUSA.get(p["motivo_recusa"], "")
    return p


def _avisar(banco: Banco, usuario_id: str, assunto: str, texto: str) -> None:
    from app import correio
    from app.servicos import emails

    t = banco.um("SELECT email FROM assinantes WHERE usuario_id = ?", usuario_id)
    if t:
        emails.enviar_agora(banco, correio.texto_simples(t["email"], assunto, texto), "reembolso")


def _so_digitos(coluna: str) -> str:
    """Expressão SQL (só com nome de coluna fixo, nunca entrada do usuário) que tira a pontuação do CPF/CNPJ."""
    return f"REPLACE(REPLACE(REPLACE({coluna}, '.', ''), '-', ''), '/', '')"


# ARES-SEC-050 (observação da FINAL-REVIEW do PLAN-013, item 6): o fragmento "mesma conta ou mesmo documento" fica num lugar só. Texto fixo (só
# `_so_digitos` de colunas fixas, nunca entrada do usuário) e o único parâmetro é `:conta`, sempre ligado pelo chamador; nenhuma cópia do
# CPF/CNPJ é gravada. É a lista das OUTRAS contas (e da própria, se tiver comprador) cujo documento sem pontuação, não vazio, é o de `:conta`.
_CONTAS_DO_MESMO_DOCUMENTO = f"""
    SELECT outra.usuario_id FROM assinantes outra
    JOIN assinantes esta ON {_so_digitos('outra.cpf_cnpj')} = {_so_digitos('esta.cpf_cnpj')}
    WHERE esta.usuario_id = :conta AND {_so_digitos('esta.cpf_cnpj')} <> ''
"""

# ARES-SEC-021 (decisão do dono, 01/12/2026: "segundo pedido de reembolso vai para a equipe"): há um pedido APROVADO da
# mesma conta, ou de outra conta com o mesmo CPF/CNPJ em `assinantes`? Compara por JOIN, na hora: nenhuma cópia nova do
# CPF é gravada. Conta o pedido aprovado de qualquer origem (inclui o reembolso `externo` feito direto no Asaas).
#
# ARES-SEC-050: também conta o pedido cujo estorno pode já ter saído do Asaas sem estar concluído: `em_analise` com decisão de APROVAR em
# curso (`em_curso`: o processo pode ter caído depois de estornar) ou `nao_confirmado` (estorno ambíguo ou parcial, à espera da conferência).
# Decisão de recusar, decisão liberada por falha certa (`decisao_pendente` nulo) e pedido recusado não contam.
_JA_TEVE_REEMBOLSO_APROVADO = f"""
    SELECT 1 FROM pedidos_reembolso p
    WHERE (p.situacao = 'aprovado'
           OR (p.situacao = 'em_analise' AND p.decisao_pendente = 'aprovar'
               AND p.decisao_estado IN ('em_curso', 'nao_confirmado')))
      AND (:ignorar IS NULL OR p.id <> :ignorar)
      AND (p.usuario_id = :conta
           OR p.usuario_id IN ({_CONTAS_DO_MESMO_DOCUMENTO}))
    LIMIT 1
"""


def _tem_reembolso_aprovado(con: sqlite3.Connection, conta: str, ignorar_pedido: int | None = None) -> bool:
    """Reincidência (SEC-021): a conta, ou outra com o mesmo CPF/CNPJ, tem um pedido aprovado (fora `ignorar_pedido`)?
    Usada por `reembolsar` (quando o pedido nasce) e por `decidir_reembolso` na aprovação por prazo (SEC-038).
    ARES-SEC-050: o pedido com a aprovação em curso ou "não confirmada" (o dinheiro pode já ter saído) conta como aprovado."""
    return con.execute(_JA_TEVE_REEMBOLSO_APROVADO, {"conta": conta, "ignorar": ignorar_pedido}).fetchone() is not None


# ARES-SEC-049 (e SEC-050, quando o estorno de um pedido fica "não confirmado"): todo OUTRO pedido ainda em análise da mesma conta ou de
# conta com o mesmo CPF/CNPJ (só dígitos, não vazio) passa a `revisao_manual = 1`. Texto fixo, parâmetros nomeados; a mesma comparação por JOIN de `_JA_TEVE_REEMBOLSO_APROVADO`, sem gravar
# nenhuma cópia do documento. Não olha `decisao_*`: o marcador é só sinal e nenhum fechador de decisão o lê.
_MARCA_IRMAOS_EM_REVISAO = f"""
    UPDATE pedidos_reembolso SET revisao_manual = 1
    WHERE situacao = 'em_analise' AND revisao_manual = 0 AND id <> :aprovado
      AND (usuario_id = :conta
           OR usuario_id IN ({_CONTAS_DO_MESMO_DOCUMENTO}))
"""


def marcar_irmaos_em_revisao(con: sqlite3.Connection, pedido_id: int, usuario_id: str) -> int:
    """ARES-SEC-049: `pedido_id` (de `usuario_id`) acabou de ser aprovado (ou, SEC-050, o estorno dele ficou "não confirmado"); marca
    `revisao_manual = 1` nos outros pedidos em análise da mesma conta ou do mesmo CPF/CNPJ, para a fila, o filtro "Revisão manual" e o detalhe mostrarem a reincidência (SEC-021 só marcava no nascimento
    do pedido e a SEC-038 só na rotina por prazo). Roda na transação de quem chama, depois do UPDATE que aprovou. Não bloqueia nada: a equipe
    ainda aprova ou recusa o pedido marcado (Q-06) e o cliente não percebe (nenhum e-mail, Portal igual). Devolve quantos marcou."""
    marcados = con.execute(_MARCA_IRMAOS_EM_REVISAO, {"aprovado": pedido_id, "conta": usuario_id}).rowcount
    if marcados:
        log.info("Aprovado o pedido %s: %s pedido(s) do mesmo documento foi(ram) para a revisão manual.", pedido_id, marcados)
    return marcados


def _enviar_para_revisao_se_reincidente(banco: Banco, pedido_id: int, usuario_id: str) -> bool:
    """ARES-SEC-038: a conferência de `reembolsar` só vê pedidos já aprovados quando o pedido nasce; dois pedidos do mesmo
    CPF/CNPJ abertos ao mesmo tempo nascem os dois limpos. Refeita na hora de aprovar por prazo: se agora há outro pedido
    aprovado, marca `revisao_manual = 1` na mesma transação da conferência e devolve True (o pedido fica em análise)."""
    with banco.trava, banco.con:
        if not _tem_reembolso_aprovado(banco.con, usuario_id, ignorar_pedido=pedido_id):
            return False
        banco.con.execute("UPDATE pedidos_reembolso SET revisao_manual = 1 WHERE id = ? AND situacao = 'em_analise'", (pedido_id,))
        return True


def reembolsar(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str, *, motivo: str | None = None, melhorar: str | None = None) -> dict:
    """Passo 6 (30/11/2026): cria o pedido em análise, guarda o questionário e a foto de uso e suspende o acesso.
    Nada é estornado aqui: quem estorna é `decidir_reembolso` (equipe) ou a rotina, quando o prazo de análise vence.

    ARES-SEC-021: se a conta (ou outra com o mesmo CPF/CNPJ) já teve um pedido aprovado, o pedido nasce com
    `revisao_manual = 1`: fica em análise e com o acesso suspenso como qualquer outro, mas `aprovar_vencidos` o ignora e
    só a equipe decide. Nada é recusado, e a resposta (e o e-mail) é a mesma do pedido comum, para não virar um oráculo
    de "este CPF já teve reembolso"."""
    ator.pode_agir_sobre(usuario_id)
    with uma_operacao_por_vez(banco, usuario_id):
        a = _assinatura(banco, usuario_id)
        if not a or not a["primeira_paga_em"]:
            raise ErroDeNegocio(400, "nada_pago", "Ainda não há pagamento confirmado para reembolsar.")
        if a["status_acesso"] == "reembolsado":
            raise ErroDeNegocio(409, "ja_reembolsado", "O reembolso desta assinatura já foi pedido.")
        if a["status_acesso"] == EM_ANALISE:
            raise ErroDeNegocio(409, "reembolso_em_analise", "Seu pedido de reembolso já está em análise.")
        pago_em = date.fromisoformat(a["primeira_paga_em"])
        if (date.today() - pago_em).days > PRAZO_REEMBOLSO_DIAS:
            fim = (pago_em + timedelta(days=PRAZO_REEMBOLSO_DIAS)).strftime("%d/%m/%Y")
            raise ErroDeNegocio(400, "fora_do_prazo", f"O prazo de 7 dias para reembolso terminou em {fim}. Você ainda pode cancelar, sem multa.")
        from app.servicos.plugin import resumo_de_uso  # import local: evita ciclo na importação

        melhorar = " ".join((melhorar or "").split())
        uso = json.dumps(resumo_de_uso(banco, usuario_id), ensure_ascii=False)
        prazo = dias_uteis_depois(date.today(), PRAZO_ANALISE_DIAS_UTEIS)
        with banco.trava, banco.con:
            revisao_manual = 1 if _tem_reembolso_aprovado(banco.con, usuario_id) else 0
            cur = banco.con.execute(
                "INSERT INTO reembolso_feedback (usuario_id, motivo, melhorar, uso_plugin) VALUES (?, ?, ?, ?)",
                (usuario_id, motivo, melhorar or None, uso),
            )
            banco.con.execute(
                "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, feedback_id, subscription_id, revisao_manual)"
                " VALUES (?, 'em_analise', ?, ?, ?, ?, ?)",
                (usuario_id, a["status_acesso"], prazo.isoformat(), cur.lastrowid, a["subscription_id"], revisao_manual),
            )
            banco.con.execute(
                "UPDATE assinaturas SET status_acesso = ?, atualizado_em = datetime('now') WHERE usuario_id = ?",
                (EM_ANALISE, usuario_id),
            )
        registrar(banco, ator, usuario_id, "pediu_reembolso", {"motivo": motivo, "prazo": prazo.isoformat()})
    # Um texto só, para todo pedido: o aviso de aprovação automática valia só para o fluxo comum e seria falso nos
    # pedidos em revisão manual; usá-lo apenas num caso, ou omiti-lo apenas no outro, denunciaria a reincidência.
    _avisar(banco, usuario_id, "Recebemos seu pedido de reembolso · Órbita",
            "Olá,\n\nRecebemos seu pedido de reembolso. A equipe analisa e responde por e-mail; a previsão é até "
            f"{prazo.strftime('%d/%m/%Y')}.\n"
            "Enquanto o pedido está em análise, o acesso ao plugin fica suspenso.\n\nEquipe Órbita\n")
    return {"usuario_id": usuario_id, "status_acesso": EM_ANALISE, "pedido": pedido_de_reembolso(banco, usuario_id)}


def decidir_reembolso(banco: Banco, asaas: AsaasClient, ator: Ator, pedido_id: int, *, aprovar: bool,
                      motivo_recusa: str | None = None, por_prazo: bool = False) -> dict:
    """Equipe (ou a rotina, por prazo) aprova ou recusa. Aprovar estorna as cobranças pagas e encerra a assinatura;
    recusar exige um motivo da lista fechada e devolve o acesso como estava.

    `por_prazo` (só `aprovar_vencidos`, SEC-038): antes de estornar, refaz a conferência de reincidência sob a reserva
    da conta. Se o pedido passou a ter reincidência, vira `revisao_manual = 1`, NADA é estornado nem decidido e a resposta
    traz `enviado_para_equipe: True` (uso interno da rotina; nenhuma rota do cliente recebe isso)."""
    if ator.tipo == "cliente":
        raise ErroDeNegocio(403, "so_equipe", "Só a equipe decide pedidos de reembolso.")
    p = banco.um("SELECT usuario_id FROM pedidos_reembolso WHERE id = ?", pedido_id)
    if not p:
        raise ErroDeNegocio(404, "pedido_inexistente", "Pedido de reembolso não encontrado.")
    usuario_id = p["usuario_id"]
    ator.pode_agir_sobre(usuario_id)
    if not aprovar and motivo_recusa not in MOTIVOS_RECUSA:
        raise ErroDeNegocio(422, "motivo_recusa", "Escolha um motivo de recusa da lista.")
    with uma_operacao_por_vez(banco, usuario_id):
        p = banco.um("SELECT * FROM pedidos_reembolso WHERE id = ?", pedido_id)
        if p["situacao"] != "em_analise":
            raise ErroDeNegocio(409, "ja_decidido", "Este pedido já foi decidido.")
        if aprovar and por_prazo and (p["revisao_manual"] or _enviar_para_revisao_se_reincidente(banco, pedido_id, usuario_id)):
            return {"pedido": pedido_de_reembolso(banco, usuario_id), "cobrancas_estornadas": [], "enviado_para_equipe": True}
        a = _assinatura(banco, usuario_id)
        quem = ator.id if ator.tipo == "equipe" else None
        pagas: list[str] = []
        if aprovar:
            # PLAN-012 C6: a garantia contra estorno em dobro é este UPDATE condicional (a trava acima é defesa extra): antes de falar
            # com o Asaas o pedido passa a ter uma decisão em curso, e a equipe, a rotina e uma segunda chamada só entram se ele não tiver.
            with transacao(banco) as con:
                iniciada = reservar_intencao(con, pedido_id, "aprovar", None, quem)
                if iniciada is None:
                    raise porque_nao_reservou(con, pedido_id)
            vinculo = Vinculo("em_curso", iniciada, None)  # só ESTA decisão é fechada por quem a abriu (ver `Vinculo`)
            r = executar_estorno(asaas, a["subscription_id"])
            if r.erro is not None:
                encerrar_falha_do_estorno(banco, pedido_id, r, vinculo)  # certa: volta para "Para decidir"; ambígua ou parcial: "não confirmado"
                if isinstance(r.erro, AsaasError):
                    raise erro_asaas(r.erro)  # a resposta do cliente é a de sempre; a rotina não repete sozinha o que ficou em dúvida
                raise r.erro
            pagas = r.estornadas
        try:
            with transacao(banco) as con:
                if aprovar:
                    concluir_aprovacao(con, pedido_id, usuario_id, ator.tipo, ator.id, vinculo)
                else:
                    concluir_recusa(con, pedido_id, usuario_id, ator.tipo, ator.id, motivo_recusa, p["status_anterior"], com_intencao=False)
        except BaseException:
            if aprovar:  # o dinheiro já saiu: o pedido não pode ficar "em curso" para sempre nem voltar a "Para decidir"
                encerrar_falha_do_estorno(banco, pedido_id, ResultadoEstorno(pagas, RuntimeError("conclusão falhou"), certo=False), vinculo)
            raise
        if aprovar:
            registrar(banco, ator, usuario_id, "reembolso_aprovado", {"pedido": pedido_id, "cobrancas": pagas})
        else:
            registrar(banco, ator, usuario_id, "reembolso_recusado", {"pedido": pedido_id, "motivo": motivo_recusa})
    avisar_decisao(banco, usuario_id, aprovar, motivo_recusa)
    return {"pedido": pedido_de_reembolso(banco, usuario_id), "cobrancas_estornadas": pagas}


# ---------- Núcleo da decisão de reembolso (PLAN-012 C6): usado pela equipe (`decisao_reembolso`), pela rotina e por `decidir_reembolso` ----------

class DecisaoFechada(Exception):
    """A decisão em curso já foi fechada por outra conexão (a conclusão não achou mais a intenção que ela mesma gravou)."""


@dataclass
class ResultadoEstorno:
    """O que `executar_estorno` conseguiu. `estornadas`: ids que o Asaas ACEITOU estornar. `erro`: o que interrompeu (ou None).
    `certo` (só com `erro`): é certo que nada mudou no Asaas (a falha foi de um tipo "certo" e nenhum estorno foi aceito); se for
    False, o resultado é ambíguo ou parcial e quem chama NÃO pode tratar como "não aconteceu" nem repetir sozinho."""
    estornadas: list[str] = field(default_factory=list)
    erro: BaseException | None = None
    certo: bool = False


def _pagas_a_estornar(brutas: object) -> list[str]:
    """Ids das cobranças pagas que ainda não foram devolvidas. Resposta fora do formato: ValueError (ainda é leitura: não houve efeito)."""
    if not isinstance(brutas, list):
        raise ValueError("resposta do Asaas fora do formato")
    ids: list[str] = []
    for c in brutas:
        if isinstance(c, dict) and c.get("status") in STATUS_A_ESTORNAR:
            if not isinstance(c.get("id"), str) or not c["id"]:
                raise ValueError("cobrança paga sem id")
            ids.append(c["id"])
    return ids


def cancelar_assinatura_no_asaas(asaas: AsaasClient, subscription_id: str) -> None:
    """Cancelar uma assinatura que já foi cancelada é sucesso (o Asaas responde 404): a decisão pode ser repetida e reconciliada."""
    try:
        asaas.cancelar_assinatura(subscription_id)
    except AsaasError as e:
        if e.status != 404:
            raise


def executar_estorno(asaas: AsaasClient, subscription_id: object) -> ResultadoEstorno:
    """Lê as cobranças da assinatura, estorna SÓ as que ainda estão pagas (`CONFIRMED`/`RECEIVED`: o que já foi estornado fica de fora, então
    repetir não estorna em dobro) e depois cancela a assinatura. Nunca levanta: devolve o que aconteceu.

    Falha certa (`certo=True`): nenhum estorno foi aceito E (o Asaas respondeu que recusou, ou não conectou: `AsaasError.ambiguo` False;
    ou o erro foi na leitura/validação, antes de qualquer escrita). O resto (tempo esgotado depois de enviar, 5xx, 409/429..., qualquer falha
    depois de algum estorno aceito, resposta ilegível numa escrita) é ambíguo ou parcial."""
    aceitos: list[str] = []
    escreveu = False  # já mandou alguma escrita (estorno ou cancelamento) ao Asaas?
    try:
        if not isinstance(subscription_id, str) or not subscription_id:
            raise ValueError("pedido sem assinatura")
        for cobranca_id in _pagas_a_estornar(asaas.cobrancas_da_assinatura(subscription_id)):
            escreveu = True
            asaas.estornar(cobranca_id, descricao="Reembolso em até 7 dias (CDC, art. 49)")
            aceitos.append(cobranca_id)
        escreveu = True
        cancelar_assinatura_no_asaas(asaas, subscription_id)
    except Exception as e:  # noqa: BLE001 - qualquer coisa vira "o que aconteceu", nunca um 500 no meio do dinheiro
        if isinstance(e, AsaasError):
            certo = not aceitos and not e.ambiguo
        else:
            certo = not aceitos and not escreveu
        return ResultadoEstorno(aceitos, e, certo)
    return ResultadoEstorno(aceitos)


class Vinculo(NamedTuple):
    """A decisão EXATA que um fechador viu: estado (`em_curso` para quem a abriu, `nao_confirmado` para a conferência), o instante em que
    ela foi aberta (`decisao_iniciada_em`, único por decisão) e a chave (None na rotina). Todo fechador só vale se o pedido ainda traz
    exatamente isto: um fechador atrasado (outra conferência, outra aba) nunca limpa, conclui nem marca uma decisão MAIS NOVA."""
    estado: str
    iniciada_em: float
    chave: str | None


# Texto fixo (nunca entrada de usuário); os valores entram como parâmetros `?`. `IS ?` casa também a chave NULL da rotina.
_SO_ESTA_DECISAO = " AND decisao_estado = ? AND decisao_iniciada_em = ? AND decisao_chave IS ?"


def reservar_intencao(con: sqlite3.Connection, pedido_id: int, acao: str, chave: str | None, equipe_id: str | None) -> float | None:
    """A garantia: UPDATE condicional dentro de uma transação aberta. Só um chamador de cada vez consegue marcar o pedido (`em_analise`
    sem decisão pendente); os outros (outra pessoa, outra aba, a rotina, outro processo) recebem None ANTES de qualquer chamada ao Asaas.
    Devolve o `decisao_iniciada_em` gravado (a identidade desta decisão, para o `Vinculo` de quem a abriu)."""
    iniciada = time.time()
    cur = con.execute(
        "UPDATE pedidos_reembolso SET decisao_pendente = ?, decisao_chave = ?, decisao_iniciada_em = ?, decisao_por_equipe = ?,"
        " decisao_estado = 'em_curso' WHERE id = ? AND situacao = 'em_analise' AND decisao_pendente IS NULL",
        (acao, chave, iniciada, equipe_id, pedido_id),
    )
    return iniciada if cur.rowcount == 1 else None


def porque_nao_reservou(con: sqlite3.Connection, pedido_id: int) -> ErroDeNegocio:
    """O erro certo para `reservar_intencao` False: 404 (não existe), 409 `ja_decidido` ou 409 `em_andamento` (outra decisão em curso)."""
    linha = con.execute("SELECT situacao FROM pedidos_reembolso WHERE id = ?", (pedido_id,)).fetchone()
    if linha is None:
        return ErroDeNegocio(404, "pedido_inexistente", "Pedido de reembolso não encontrado.")
    if linha["situacao"] != "em_analise":
        return ErroDeNegocio(409, "ja_decidido", "Este pedido já foi decidido.")
    return ErroDeNegocio(409, "em_andamento", "Já há uma decisão em andamento para este pedido. Confira a situação antes de repetir.")


def liberar_intencao(con: sqlite3.Connection, pedido_id: int, v: Vinculo) -> bool:
    """Volta o pedido para "Para decidir" (falha certa, sem nenhum efeito no Asaas), SÓ se ainda for a decisão `v`."""
    cur = con.execute(f"UPDATE pedidos_reembolso SET {_LIMPA_DECISAO} WHERE id = ? AND situacao = 'em_analise' AND decisao_pendente IS NOT NULL"
                      + _SO_ESTA_DECISAO, (pedido_id, *v))
    return cur.rowcount == 1


def marcar_nao_confirmado(con: sqlite3.Connection, pedido_id: int, v: Vinculo) -> bool:
    """O Asaas pode ter feito (parte do) estorno: o pedido fica na aba "Em análise", como "não confirmado", até a reconciliação. Só se
    ainda for a decisão `v`.

    ARES-SEC-050: quando marca (rowcount 1), na MESMA transação os outros pedidos em análise da mesma conta ou do mesmo CPF/CNPJ vão para
    `revisao_manual = 1` (`marcar_irmaos_em_revisao`): com o dinheiro possivelmente fora, a rotina por prazo não pode estornar nem aprovar o irmão
    sem a equipe ver. Cobre a equipe (`decisao_reembolso._nao_confirmar`) e a rotina (`encerrar_falha_do_estorno`). Se a decisão `v` já não é a do
    pedido, nada é marcado (nem o irmão)."""
    cur = con.execute("UPDATE pedidos_reembolso SET decisao_estado = 'nao_confirmado' WHERE id = ? AND situacao = 'em_analise'"
                      " AND decisao_pendente IS NOT NULL" + _SO_ESTA_DECISAO, (pedido_id, *v))
    if cur.rowcount != 1:
        return False
    dono = con.execute("SELECT usuario_id FROM pedidos_reembolso WHERE id = ?", (pedido_id,)).fetchone()
    if dono is not None:
        marcar_irmaos_em_revisao(con, pedido_id, dono["usuario_id"])
    return True


def encerrar_falha_do_estorno(banco: Banco, pedido_id: int, r: ResultadoEstorno, v: Vinculo) -> None:
    """Caminho da rotina e do cliente (sem chave nem auditoria própria): certa -> libera; ambígua ou parcial -> não confirmado. Nunca levanta
    (quem chama ainda vai levantar o erro do Asaas). Se a decisão `v` já não é a do pedido, nada é tocado e o erro vai para o log."""
    try:
        with transacao(banco) as con:
            if not (liberar_intencao if r.certo else marcar_nao_confirmado)(con, pedido_id, v):
                log.error("A decisão em curso do pedido %s não é mais a que esta chamada abriu; nada foi alterado. Conferir à mão.", pedido_id)
    except Exception as e:  # noqa: BLE001
        log.error("Não consegui encerrar a decisão em curso do pedido %s (%s); conferir à mão.", pedido_id, type(e).__name__)


def concluir_aprovacao(con: sqlite3.Connection, pedido_id: int, usuario_id: str, ator_tipo: str, ator_id: str | None, v: Vinculo) -> None:
    """Aprovado: pedido, acesso `reembolsado` e a decisão em curso limpa, na transação de quem chama. `DecisaoFechada` se a decisão `v` sumiu
    ou já é outra (mais nova).

    ARES-SEC-049: na mesma transação, depois do UPDATE que aprovou, os outros pedidos em análise do mesmo CPF/CNPJ vão para `revisao_manual = 1`
    (`marcar_irmaos_em_revisao`). É o único ponto de aprovação da equipe, da rotina por prazo e da reconciliação."""
    cur = con.execute(
        f"UPDATE pedidos_reembolso SET situacao = 'aprovado', decidido_em = datetime('now'), decidido_por_tipo = ?, decidido_por_id = ?,"
        f" motivo_recusa = NULL, {_LIMPA_DECISAO} WHERE id = ? AND situacao = 'em_analise' AND decisao_pendente IS NOT NULL" + _SO_ESTA_DECISAO,
        (ator_tipo, ator_id, pedido_id, *v),
    )
    if cur.rowcount != 1:
        raise DecisaoFechada()
    marcar_irmaos_em_revisao(con, pedido_id, usuario_id)
    con.execute(
        "UPDATE assinaturas SET status_acesso = 'reembolsado', reembolso_em = ?, acesso_ate = NULL, atualizado_em = datetime('now')"
        " WHERE usuario_id = ?",
        (date.today().isoformat(), usuario_id),
    )


def concluir_recusa(con: sqlite3.Connection, pedido_id: int, usuario_id: str, ator_tipo: str, ator_id: str | None, motivo_recusa: str | None,
                    status_anterior: str, *, com_intencao: bool) -> None:
    """Recusado: pedido e o acesso de volta como estava, na transação de quem chama. `com_intencao`: a decisão em curso já foi gravada nesta
    mesma transação (equipe); sem ela (rotina), o UPDATE só vale se não houver decisão pendente, e senão o erro é o de `porque_nao_reservou`."""
    condicao = "decisao_pendente IS NOT NULL" if com_intencao else "decisao_pendente IS NULL"
    cur = con.execute(
        f"UPDATE pedidos_reembolso SET situacao = 'recusado', decidido_em = datetime('now'), decidido_por_tipo = ?, decidido_por_id = ?,"
        f" motivo_recusa = ?, {_LIMPA_DECISAO} WHERE id = ? AND situacao = 'em_analise' AND {condicao}",
        (ator_tipo, ator_id, motivo_recusa, pedido_id),
    )
    if cur.rowcount != 1:
        if com_intencao:
            raise DecisaoFechada()
        raise porque_nao_reservou(con, pedido_id)
    con.execute("UPDATE assinaturas SET status_acesso = ?, atualizado_em = datetime('now') WHERE usuario_id = ?", (status_anterior, usuario_id))


def avisar_decisao(banco: Banco, usuario_id: str, aprovado: bool, motivo_recusa: str | None = None) -> None:
    """E-mail da decisão pela fila (depois do COMMIT). Texto único para a equipe e para a rotina."""
    if aprovado:
        _avisar(banco, usuario_id, "Seu reembolso foi aprovado · Órbita",
                "Olá,\n\nSeu pedido de reembolso foi aprovado. O valor integral volta pela mesma forma de pagamento, "
                "no prazo do seu banco ou cartão. A assinatura foi encerrada.\n\nEquipe Órbita\n")
    else:
        _avisar(banco, usuario_id, "Sobre seu pedido de reembolso · Órbita",
                f"Olá,\n\nNão foi possível aprovar seu pedido de reembolso. {MOTIVOS_RECUSA[motivo_recusa]}\n"
                "Seu acesso voltou como estava. Se quiser conversar, responda a este e-mail.\n\nEquipe Órbita\n")


def aprovar_vencidos(banco: Banco, asaas: AsaasClient, hoje: date | None = None) -> dict:
    """Rotina: aprova os pedidos que passaram do prazo de análise sem decisão (ator sistema, "aprovado por prazo").
    Pedido em revisão manual (SEC-021, `revisao_manual = 1`) nunca é aprovado por aqui: espera a decisão da equipe.
    SEC-038: a reincidência é conferida de novo imediatamente antes de aprovar cada pedido (um aprovado nesta mesma rodada
    já conta para o seguinte); quem passou a ter reincidência vira `revisao_manual = 1`, não é aprovado e não conta como falha."""
    hoje = hoje or date.today()
    ids = [r["id"] for r in banco.todos(
        "SELECT id FROM pedidos_reembolso WHERE situacao = 'em_analise' AND revisao_manual = 0 AND decisao_pendente IS NULL AND prazo < ? ORDER BY id",
        hoje.isoformat())]
    feitos = falhas = 0
    for i in ids:
        try:
            r = decidir_reembolso(banco, asaas, Ator.sistema("aprovado por prazo"), i, aprovar=True, por_prazo=True)
            if not r.get("enviado_para_equipe"):
                feitos += 1
        except ErroDeNegocio:
            falhas += 1
        except Exception as e:  # noqa: BLE001 - C6-4: um erro de outra natureza (corpo torto do Asaas) num pedido não para os seguintes
            log.error("Aprovação por prazo do pedido %s falhou (%s); segue para o próximo.", i, type(e).__name__)
            falhas += 1
    return {"aprovados": feitos, "falhas": falhas}


def simular_pagamento(banco: Banco, asaas: AsaasClient, ator: Ator, usuario_id: str) -> dict:
    """Só na simulação: confirma as cobranças pendentes, como o banco faria com o Pix ou o boleto."""
    ator.pode_agir_sobre(usuario_id)
    a = _assinatura(banco, usuario_id)
    if not a:
        raise ErroDeNegocio(404, "sem_assinatura", "Esta conta ainda não tem assinatura.")
    try:
        for cob in asaas.cobrancas_da_assinatura(a["subscription_id"]):
            if cob["status"] == "PENDING":
                asaas.confirmar_no_sandbox(cob["id"])
    except AsaasError as e:
        raise erro_asaas(e)
    _consultas_reserva.pop(usuario_id, None)  # o clique que acabou de pagar não gasta nem espera o limite de 30 s (só existe na simulação)
    return resumo(banco, asaas, usuario_id, consultar=True)


def _registrar_reembolso_externo(banco: Banco, subscription_id: str, sistema: Ator) -> None:
    """ARES-QA-022: reembolso feito direto no Asaas (sem pedido nosso) entra no histórico como pedido `externo` aprovado.
    Não grava quando o reembolso é nosso (acesso já `reembolsado` ou pedido em análise: o estorno que a decisão
    pediu volta como PAYMENT_REFUNDED) nem repete para a mesma assinatura (um evento por cobrança estornada)."""
    a = banco.um("SELECT usuario_id, status_acesso FROM assinaturas WHERE subscription_id = ?", subscription_id)
    if not a or a["status_acesso"] in ("reembolsado", EM_ANALISE):
        return
    with banco.trava, banco.con:
        if banco.con.execute(
            "SELECT 1 FROM pedidos_reembolso WHERE subscription_id = ? AND origem = 'externo'", (subscription_id,)
        ).fetchone():
            return
        cur = banco.con.execute(
            "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, prazo, decidido_em, decidido_por_tipo,"
            " decidido_por_id, subscription_id, origem) VALUES (?, 'aprovado', ?, ?, datetime('now'), ?, ?, ?, 'externo')",
            (a["usuario_id"], a["status_acesso"], date.today().isoformat(), sistema.tipo, sistema.id, subscription_id),
        )
        # ARES-SEC-049 (variante, Q-01): este pedido aprovado não passa por `concluir_aprovacao`; o irmão aberto do mesmo CPF/CNPJ também vai
        # para a revisão manual, na mesma transação do INSERT.
        marcar_irmaos_em_revisao(banco.con, cur.lastrowid, a["usuario_id"])
    registrar(banco, sistema, a["usuario_id"], "reembolso_externo", {"assinatura": subscription_id})


def aplicar_evento(banco: Banco, nome: str, pagamento: dict, assinatura: dict) -> None:
    """Efeito de um evento do webhook do Asaas (ator = sistema)."""
    sid = pagamento.get("subscription") or assinatura.get("id")
    if not sid or not isinstance(sid, str):  # ARES-QA-020: defesa em profundidade; a rota já recusa com 400
        return
    sistema = Ator.sistema("webhook_asaas")
    if nome in LIBERA:
        mudar_status(banco, sid, "ativo", pagamento.get("paymentDate") or date.today().isoformat(), ator=sistema)
    elif nome in SUSPENDE:
        mudar_status(banco, sid, "suspenso", ator=sistema)
    elif nome == "PAYMENT_REFUNDED":
        _registrar_reembolso_externo(banco, sid, sistema)  # antes do status mudar: precisa ver o estado de antes
        mudar_status(banco, sid, "reembolsado", ator=sistema)
    elif nome == "SUBSCRIPTION_DELETED":
        mudar_status(banco, sid, "cancelado", ator=sistema)
