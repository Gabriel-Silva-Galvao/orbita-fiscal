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
from app.servicos.base import Ator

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
