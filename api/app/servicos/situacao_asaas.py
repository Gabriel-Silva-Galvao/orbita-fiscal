"""PLAN-015 C6 (D-D): UM lugar deriva a situação do acesso a partir do que o Asaas diz AGORA (assinatura e cobranças), em vez de confiar no nome
do evento do webhook (que chega fora de ordem, repetido ou forjado por quem tem o token).

Regra (falha NUNCA dá acesso; L-06 e L-14 são decisões do dono, vale a regra mais conservadora):
- assinatura apagada (404), `deleted` ou `INACTIVE` -> `cancelado`;
- alguma cobrança `REFUNDED` (reembolso TOTAL; o parcial não muda o acesso, QA-106) -> `reembolsado`;
- alguma cobrança em disputa (chargeback) -> `suspenso`, e o pagamento de OUTRA cobrança não reativa (L-06);
- cobrança paga (CONFIRMED, RECEIVED, RECEIVED_IN_CASH) -> `ativo`, exceto se há cobrança `OVERDUE` com vencimento DEPOIS do último vencimento pago
  (a vencida velha não suspende quem pagou a seguinte, A6-5; a vencida atual suspende sem carência, L-14);
- nenhuma paga e alguma `OVERDUE` -> `suspenso`; senão `pendente` (= não decide, nada muda: nunca rebaixa um `ativo` nem libera um `pendente`).
`cancelado`, `reembolsado` e `reembolso_em_analise` (TRAVADOS) nunca são mexidos. Leitura falhou -> `LEITURA_FALHOU`, nada muda."""
from __future__ import annotations

import logging
from datetime import date

from app.asaas.client import AsaasClient, AsaasError
from app.db import Banco
from app.servicos import assinaturas
from app.servicos import intencoes_cobranca as ic
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.registro import registrar

log = logging.getLogger("orbita.situacao_asaas")

PAGAS = frozenset({"CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH"})
DISPUTA = frozenset({"CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE", "AWAITING_CHARGEBACK_REVERSAL"})

# Resultados de `atualizar`
APLICADO = "aplicado"
DESCONHECIDA = "desconhecida"  # não há linha local para a assinatura (corrida com `assinar`)
LEITURA_FALHOU = "leitura_falhou"


def _data(texto: object) -> str | None:
    try:
        return date.fromisoformat(texto).isoformat() if isinstance(texto, str) else None
    except ValueError:
        return None


def derivar(assinatura: dict | None, cobrancas: list[dict]) -> tuple[str, str | None]:
    """(situação, data do primeiro pagamento). `assinatura` None = a assinatura não existe mais no Asaas. Função pura."""
    if assinatura is None or assinatura.get("deleted") is True or assinatura.get("status") == "INACTIVE":
        return "cancelado", None
    status = [(c.get("status"), _data(c.get("dueDate")) or "", _data(c.get("paymentDate"))) for c in cobrancas if c.get("deleted") is not True]
    pagas = [s for s in status if s[0] in PAGAS]
    primeiro = min((s[2] for s in pagas if s[2]), default=None)
    if any(s[0] == "REFUNDED" for s in status):
        return "reembolsado", primeiro
    if any(s[0] in DISPUTA for s in status):
        return "suspenso", primeiro
    ultimo_pago = max((s[1] for s in pagas), default=None)
    vencidas = [s[1] for s in status if s[0] == "OVERDUE"]
    if pagas:
        if any(v > (ultimo_pago or "") for v in vencidas):
            return "suspenso", primeiro
        return "ativo", primeiro or date.today().isoformat()
    return ("suspenso" if vencidas else "pendente"), None


def ler(asaas: AsaasClient, subscription_id: str) -> tuple[dict | None, list[dict]]:
    """Lê a assinatura e as cobranças no Asaas. 404 na assinatura = apagada. Qualquer outra falha levanta AsaasError."""
    try:
        sub: dict | None = asaas.obter_assinatura(subscription_id)
    except AsaasError as e:
        if e.status != 404:
            raise
        return None, []
    if sub.get("deleted") is True or sub.get("status") == "INACTIVE":
        return sub, []
    return sub, asaas.cobrancas_da_assinatura(subscription_id)


def atualizar(banco: Banco, asaas: AsaasClient, subscription_id: str, ator: Ator | None = None) -> str:
    """Lê no Asaas, deriva e grava com `mudar_status` (uma transação: situação, marca do e-mail e histórico). Devolve APLICADO, DESCONHECIDA
    (sem linha local: o chamador deixa o evento `pendente`) ou LEITURA_FALHOU (nada mudou). Exceção de escrita sobe (o webhook marca `falhou`)."""
    local = banco.um("SELECT status_acesso FROM assinaturas WHERE subscription_id = ?", subscription_id)
    if local is None:
        return DESCONHECIDA
    try:
        sub, cobrancas = ler(asaas, subscription_id)
        novo, pago_em = derivar(sub, cobrancas)
    except AsaasError:
        log.warning("situacao_asaas: leitura da assinatura falhou; nada muda")
        return LEITURA_FALHOU
    ator = ator or Ator.sistema("asaas")
    if novo == "reembolsado":
        assinaturas._registrar_reembolso_externo(banco, subscription_id, ator)  # antes do status mudar: precisa ver o estado de antes
    if novo != "pendente" and local["status_acesso"] not in assinaturas.TRAVADOS:
        assinaturas.mudar_status(banco, subscription_id, novo, pago_em, ator=ator)
    return APLICADO


# ---------- PLAN-015 C7: rotina de reserva ----------
LIMITE_POR_RODADA = 50  # por etapa (eventos, intenções, assinaturas pendentes), das mais antigas para as mais novas
INTENCAO_VELHA_SEGUNDOS = 120  # intenção `incerta`/`em_curso` só é fechada depois de 2 minutos


def _fechar_intencoes_da_conta(banco: Banco, asaas: AsaasClient, usuario_id: str, ator: Ator) -> int:
    """Fecha as intenções da conta com a função do C5 (`_reconciliar_intencoes`): achou ativa pela `externalReference` -> adota como o `assinar`;
    não achou -> `sem_efeito`. Sob a reserva da conta (nunca no meio de um `assinar`). Só lê o Asaas. Devolve quantas fechou."""
    antes = len(ic.pendentes_da_pessoa(banco, usuario_id))
    with assinaturas.uma_operacao_por_vez(banco, usuario_id):
        adotada = assinaturas._reconciliar_intencoes(banco, asaas, usuario_id)
        if adotada:
            sub = {"id": adotada["subscription_id"]}
            assinaturas._gravar_nova(banco, usuario_id, adotada["id"], sub, adotada["plano"], adotada["forma"], None)
            registrar(banco, ator, usuario_id, "assinou", {"plano": adotada["plano"], "forma": adotada["forma"]})
            atualizar(banco, asaas, sub["id"], ator)
            from app.servicos import webhook_asaas

            webhook_asaas.reaplicar_da_assinatura(banco, asaas, sub["id"])
    return antes - len(ic.pendentes_da_pessoa(banco, usuario_id))


def reconciliar(banco: Banco, asaas: AsaasClient, agora: float, limite: int | None = None) -> dict:
    """Rotina `reconciliar_assinaturas` (a cada 10 min). Só LÊ o Asaas e grava a situação lida: nunca cria, cancela nem estorna.
    1) eventos do webhook `pendente`/`falhou` (`reaplicar_pendentes`, com o teto de tentativas); 2) intenções `incerta`/`em_curso` com mais de 2 min;
    3) assinaturas `pendente` (D-D). Cada etapa pega no máximo `limite` itens, os mais antigos primeiro. Falha de uma conta não impede as outras.
    Retorno: `aplicados`, `pendentes` (nada decidido ainda) e `falhas`, mais `intencoes_fechadas`. Log: só nome do evento, ids e tipo do erro."""
    from app.servicos import webhook_asaas

    limite = LIMITE_POR_RODADA if limite is None else limite
    ator = Ator.sistema("reconciliacao")
    feito = {"aplicados": 0, "pendentes": 0, "falhas": 0, "intencoes_fechadas": 0}
    for chave, valor in webhook_asaas.reaplicar_pendentes(banco, asaas, limite).items():
        feito[chave] += valor
    contas = banco.todos(
        "SELECT usuario_id FROM cobranca_intencoes WHERE estado IN ('incerta', 'em_curso') AND atualizada_em < ?"
        " GROUP BY usuario_id ORDER BY MIN(criada_em), usuario_id LIMIT ?", agora - INTENCAO_VELHA_SEGUNDOS, limite,
    )
    for c in contas:
        try:
            feito["intencoes_fechadas"] += _fechar_intencoes_da_conta(banco, asaas, c["usuario_id"], ator)
        except ErroDeNegocio as e:
            feito["pendentes" if e.codigo == "em_andamento" else "falhas"] += 1
            log.warning("reconciliar: intenção da conta %s não fechada (%s)", c["usuario_id"], e.codigo)
        except Exception as e:
            feito["falhas"] += 1
            log.warning("reconciliar: intenção da conta %s não fechada (%s)", c["usuario_id"], type(e).__name__)
    for a in banco.todos(
        "SELECT subscription_id FROM assinaturas WHERE status_acesso = 'pendente' ORDER BY criada_em, usuario_id LIMIT ?", limite,
    ):
        sid = a["subscription_id"]
        try:
            resultado = atualizar(banco, asaas, sid, ator)
        except Exception as e:
            feito["falhas"] += 1
            log.warning("reconciliar: assinatura %s não gravada (%s)", sid, type(e).__name__)
            continue
        if resultado == LEITURA_FALHOU:
            feito["falhas"] += 1
        elif banco.um("SELECT status_acesso FROM assinaturas WHERE subscription_id = ?", sid)["status_acesso"] != "pendente":
            feito["aplicados"] += 1
        else:
            feito["pendentes"] += 1
    return feito
