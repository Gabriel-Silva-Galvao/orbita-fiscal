"""PLAN-015 C6 (QA-046, Q-02 b): efeito do webhook do Asaas. A rota só confere token e formato e chama `receber`.

O corpo do evento só DISPARA a leitura: quem decide o acesso é o estado lido no Asaas (`situacao_asaas`, D-D). Um corpo forjado (com o token) que
diga PAYMENT_RECEIVED para cobrança pendente no Asaas não libera nada; um replay só relê.

Ciclo do id em `eventos_webhook.situacao`:
- `pendente`: gravado antes de aplicar; fica assim se a leitura do Asaas falhou ou a assinatura ainda não existe localmente (corrida com `assinar`);
- `aplicado`: efeito gravado. Repetido -> 200 `duplicado`, sem efeito;
- `falhou`: o efeito levantou exceção (o efeito é uma transação só, então nada ficou pela metade); 500 ao Asaas, que reenvia, e a rotina reaplica;
- `ignorado`: evento sem efeito sobre o acesso. Regras: PAYMENT_PARTIALLY_REFUNDED NÃO muda o acesso (só o reembolso total muda; QA-106 segue);
  PAYMENT_DELETED e SUBSCRIPTION_INACTIVATED releem o Asaas (D-D); nomes desconhecidos ficam `ignorado`.
`pendente` e `falhou` são reaplicáveis (reenvio do mesmo id, rotina `reaplicar_eventos_webhook`, ou `assinar` logo depois de gravar a assinatura).
O corpo do evento NÃO é guardado (tem dado do pagador): só id, nome, id da assinatura e situação. Falha de leitura nunca dá acesso."""
from __future__ import annotations

import logging
import time

from app.asaas.client import AsaasClient
from app.db import Banco, transacao
from app.servicos import assinaturas, situacao_asaas
from app.servicos.base import Ator

log = logging.getLogger("orbita.webhook_asaas")

# Eventos que mandam reler o Asaas. Os de `LIBERA`/`SUSPENDE` e o reembolso/cancelamento vêm de `assinaturas`.
EVENTOS_RELEITURA = frozenset(
    assinaturas.LIBERA | assinaturas.SUSPENDE | {"PAYMENT_REFUNDED", "SUBSCRIPTION_DELETED", "PAYMENT_DELETED", "SUBSCRIPTION_INACTIVATED"}
)
TETO_TENTATIVAS = 5


class FalhaAoAplicar(Exception):
    """Erro de escrita ao aplicar o efeito: a rota responde 500 (o Asaas reenvia o mesmo id)."""


def _sistema() -> Ator:
    return Ator.sistema("webhook_asaas")


def _marcar(banco: Banco, eid: str, situacao: str) -> None:
    banco.executar("UPDATE eventos_webhook SET situacao = ?, atualizado_em = ? WHERE id = ?", situacao, time.time(), eid)


def _aplicar(banco: Banco, asaas: AsaasClient, eid: str, sid: str) -> str:
    """Aplica o efeito de um id já gravado. Devolve a situação final (`aplicado` ou `pendente`); exceção -> `falhou` e `FalhaAoAplicar`."""
    try:
        resultado = situacao_asaas.atualizar(banco, asaas, sid, _sistema())
        if resultado == situacao_asaas.APLICADO:
            _marcar(banco, eid, "aplicado")
            return "aplicado"
        return "pendente"  # sem linha local ou leitura falhou: continua `pendente`, a rotina/assinar reaplica
    except Exception as e:
        log.error("webhook: falha ao aplicar o evento %s (%s)", eid, type(e).__name__)
        try:
            _marcar(banco, eid, "falhou")
        except Exception:
            log.error("webhook: não foi possível marcar o evento %s como falhou", eid)
        raise FalhaAoAplicar(type(e).__name__) from None


def receber(banco: Banco, asaas: AsaasClient, evento: dict) -> dict:
    """`evento` já tem o formato conferido (`id` e `event` texto; `payment` e `subscription` objetos ou ausentes)."""
    eid, nome = evento["id"], evento["event"]
    pagamento, assinatura = evento.get("payment") or {}, evento.get("subscription") or {}
    sid = pagamento.get("subscription") or assinatura.get("id")
    sid = sid if isinstance(sid, str) and sid else None
    agora = time.time()
    with transacao(banco) as con:
        if con.execute(
            "INSERT OR IGNORE INTO eventos_webhook (id, evento, situacao, subscription_id, atualizado_em) VALUES (?, ?, 'pendente', ?, ?)",
            (eid, nome, sid, agora),
        ).rowcount == 0:
            atual = con.execute("SELECT situacao FROM eventos_webhook WHERE id = ?", (eid,)).fetchone()
            if atual["situacao"] in ("aplicado", "ignorado"):
                return {"ok": True, "duplicado": True}
            # `pendente`/`falhou`: aplica de novo
            con.execute("UPDATE eventos_webhook SET tentativas = tentativas + 1, atualizado_em = ?, subscription_id = COALESCE(subscription_id, ?) WHERE id = ?",
                        (agora, sid, eid))
    resposta = {"ok": True, "evento": nome}
    if nome not in EVENTOS_RELEITURA or sid is None:
        _marcar(banco, eid, "ignorado")
    elif _aplicar(banco, asaas, eid, sid) == "pendente":
        resposta["pendente"] = True
    return resposta


def reaplicar_da_assinatura(banco: Banco, asaas: AsaasClient, subscription_id: str) -> int:
    """Chamado por `assinar` logo depois de gravar a linha local (A5-6): aplica os eventos `pendente`/`falhou` daquela assinatura."""
    linhas = banco.todos("SELECT id FROM eventos_webhook WHERE subscription_id = ? AND situacao IN ('pendente', 'falhou')", subscription_id)
    feitos = 0
    for linha in linhas:
        try:
            feitos += _aplicar(banco, asaas, linha["id"], subscription_id) == "aplicado"
        except FalhaAoAplicar:
            continue  # `assinar` não falha por causa de um evento; a rotina tenta de novo
    return feitos


def reaplicar_pendentes(banco: Banco, asaas: AsaasClient, limite: int = 50) -> dict:
    """Rotina: reaplica `pendente`/`falhou` com menos de `TETO_TENTATIVAS` tentativas, os mais antigos primeiro. Ao chegar no teto sem sucesso o
    evento fica `falhou` (visível, sem novas tentativas)."""
    linhas = banco.todos(
        "SELECT id, subscription_id FROM eventos_webhook WHERE situacao IN ('pendente', 'falhou') AND tentativas < ?"
        " ORDER BY COALESCE(atualizado_em, 0), id LIMIT ?", TETO_TENTATIVAS, limite,
    )
    feito = {"aplicados": 0, "pendentes": 0, "falhas": 0}
    for linha in linhas:
        eid, sid = linha["id"], linha["subscription_id"]
        banco.executar("UPDATE eventos_webhook SET tentativas = tentativas + 1, atualizado_em = ? WHERE id = ?", time.time(), eid)
        if not sid:
            _marcar(banco, eid, "ignorado")
            continue
        try:
            situacao = _aplicar(banco, asaas, eid, sid)
        except FalhaAoAplicar:
            feito["falhas"] += 1
            continue
        if situacao == "aplicado":
            feito["aplicados"] += 1
        else:
            feito["pendentes"] += 1
            if banco.um("SELECT tentativas FROM eventos_webhook WHERE id = ?", eid)["tentativas"] >= TETO_TENTATIVAS:
                _marcar(banco, eid, "falhou")
    return feito
