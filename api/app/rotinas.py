"""Rotinas agendadas (preparação para suporte e admin, passo 5, 30/11/2026).

Rodar a cada minuto pelo agendador do servidor (cron, systemd timer ou o Agendador de Tarefas do Windows):

    python -m app.rotinas

Cada execução pega uma trava no banco (duas ao mesmo tempo nunca rodam), vê quais rotinas já passaram do intervalo e
roda só essas. Toda rotina pode rodar de novo sem repetir efeito. As que dependem de partes ainda não construídas
(chamados, resumo do suporte) entram quando essas partes existirem (preparacao, seção 6).
"""
from __future__ import annotations

import logging
import os
import time
from typing import Callable

from app.config import get_settings
from app.db import Banco
from app.equipe import limites
from app.servicos import acesso_plugin, demo, emails

log = logging.getLogger("orbita.rotinas")

ONLINE_JANELA = 5 * 60  # quem teve atividade nos últimos 5 minutos conta como online
GUARDA_DIAS = 90  # contagens de online e e-mails enviados
GUARDA_AUDITORIA_ANOS = 5
IDEMPOTENCIA_GUARDA_DIAS = 30  # PLAN-012 §4: maior que qualquer repetição (diálogo, sessão de 8 h, reconciliação)
EVENTOS_WEBHOOK_GUARDA_DIAS = 90  # PLAN-015 C6: eventos `aplicado`/`ignorado` (pendentes e falhos ficam até resolverem)
TETO_TENTATIVAS_WEBHOOK = 5  # PLAN-015 C6: o mesmo teto de `webhook_asaas`
TRAVA_SEGUNDOS = 10 * 60  # se uma execução morrer, a trava vence sozinha


def contar_online(banco: Banco, agora: float) -> dict:
    momento = int(agora // ONLINE_JANELA * ONLINE_JANELA)
    n = banco.um("SELECT COUNT(*) AS n FROM usuarios WHERE ultima_atividade >= ?", agora - ONLINE_JANELA)["n"]
    banco.executar("INSERT OR REPLACE INTO online_contagens (momento, quantos) VALUES (?, ?)", momento, n)
    return {"online": n}


def limpeza(banco: Banco, agora: float) -> dict:
    corte = agora - GUARDA_DIAS * 86400
    feito = {
        "sessoes": banco.executar("DELETE FROM sessoes WHERE expira < ?", agora),
        "desafios": banco.executar("DELETE FROM desafios WHERE expira < ?", agora),
        # ARES-SEC-051 (Q-01 a): só passadas as 8 h. A sessão ociosa (30 min) já é recusada por `_sessao_viva`/`sessao_da_area` e a linha fica
        # até lá para o "Sair" achar o `login_id` e derrubar a outra área do mesmo login.
        "sessoes_equipe": banco.executar("DELETE FROM equipe_sessoes WHERE criada_em < ?", agora - 8 * 3600),
        "online": banco.executar("DELETE FROM online_contagens WHERE momento < ?", corte),
        "emails": banco.executar("DELETE FROM emails_saida WHERE situacao <> 'pendente' AND criado_em < ?", corte),
        # Os gatilhos da auditoria só deixam apagar linhas com mais de 5 anos (registro.py).
        "auditoria": banco.executar(
            "DELETE FROM auditoria WHERE quando < datetime(?, 'unixepoch', ?)", agora, f"-{GUARDA_AUDITORIA_ANOS} years"
        ),
        # PLAN-009 §5.3: conexões liberadas e credenciais mortas há mais de 90 dias, desconexões fora da janela e marcas do Demo
        # com a guarda vencida (24 meses).
        "eventos_webhook": banco.executar(  # PLAN-015 C6
            "DELETE FROM eventos_webhook WHERE situacao IN ('aplicado', 'ignorado') AND recebido_em < datetime(?, 'unixepoch')",
            agora - EVENTOS_WEBHOOK_GUARDA_DIAS * 86400,
        ),
        "plugin": acesso_plugin.limpar(banco, agora),
        "demo_marcas": demo.limpar_marcas(banco, agora),
        "demos": demo.limpar_demos(banco, agora),  # ARES-QA-040: Demo de conta excluída, guarda de 24 meses
        "equipe_login": limpar_login_equipe(banco, agora),  # PLAN-010 (DN-12)
        "equipe_uso": limites.limpar(banco, agora),  # PLAN-012 (Q-05): guarda de 2 dias
        "equipe_trocas_area": banco.executar("DELETE FROM equipe_trocas_area WHERE criado_em < ?", agora - 86400),  # PLAN-014 C8 (D-12): bilhetes com mais de 1 dia
        "equipe_idempotencia": banco.executar("DELETE FROM equipe_idempotencia WHERE criada_em < ?", agora - IDEMPOTENCIA_GUARDA_DIAS * 86400),  # PLAN-012 C6
    }
    return feito


def limpar_login_equipe(banco: Banco, agora: float) -> dict:
    """PLAN-010 (DN-12, RNF-03): apaga as tentativas de login da equipe com mais de EQUIPE_RETENCAO_TENTATIVAS_DIAS (30) e
    os bloqueios já vencidos (um bloqueio vencido não bloqueia mais; o fato fica na auditoria, que guarda 5 anos)."""
    dias = get_settings().equipe_retencao_tentativas_dias
    return {
        "tentativas": banco.executar("DELETE FROM equipe_tentativas WHERE quando < ?", agora - dias * 86400),
        "bloqueios": banco.executar("DELETE FROM equipe_bloqueios WHERE ate < ?", agora),
    }


def demos(banco: Banco, agora: float) -> dict:
    """PLAN-009: de hora em hora. Encerra os Demos vencidos (revoga as conexões, e-mail de fim) e avisa a véspera."""
    return {"encerrar": demo.encerrar_vencidos(banco, agora), "vespera": demo.avisar_vespera(banco, agora)}


def aparelhos_parados(banco: Banco, agora: float) -> dict:
    """PLAN-009 (DN-05): diária. Libera as conexões do plugin sem uso há mais de 30 dias, com e-mail ao titular."""
    return acesso_plugin.liberar_parados(banco, agora)


def reembolsos_vencidos(banco: Banco, agora: float, asaas=None) -> dict:
    """Passo 6: aprova os pedidos de reembolso que passaram de 2 dias úteis sem decisão."""
    from datetime import date

    from app.servicos import assinaturas

    if asaas is None:
        return {"sem_asaas": True}
    return assinaturas.aprovar_vencidos(banco, asaas, date.fromtimestamp(agora))


def reconciliar_reembolsos(banco: Banco, agora: float, asaas=None) -> dict:
    """PLAN-012 C6: relê no Asaas as decisões de reembolso "não confirmadas" há mais de 2 minutos e fecha as que o Asaas já resolveu.
    Só lê: nunca estorna nem repete nada sozinha."""
    if asaas is None:
        return {"sem_asaas": True}
    from app.servicos import decisao_reembolso

    return decisao_reembolso.reconciliar_pendentes(banco, asaas, agora)


def reaplicar_eventos_webhook(banco: Banco, agora: float, asaas=None) -> dict:
    """PLAN-015 C6 (QA-046): reaplica os eventos do webhook `pendente`/`falhou` (leitura do Asaas que falhou, evento antes da assinatura, exceção
    no efeito), com teto de tentativas. Só lê o Asaas e grava a situação lida; nunca cria, cancela nem estorna."""
    if asaas is None:
        return {"sem_asaas": True}
    from app.servicos import webhook_asaas

    return webhook_asaas.reaplicar_pendentes(banco, asaas)


def reconciliar_assinaturas(banco: Banco, agora: float, asaas=None) -> dict:
    """PLAN-015 C7: consulta de reserva. Quando o webhook não chega, confere no Asaas os eventos `pendente`/`falhou`, as intenções de assinar
    `incerta`/`em_curso` velhas e as assinaturas `pendente`, com teto por rodada. Só lê o Asaas e grava a situação; nunca cria, cancela nem estorna."""
    if asaas is None:
        return {"sem_asaas": True}
    from app.servicos import situacao_asaas

    return situacao_asaas.reconciliar(banco, asaas, agora)


# nome -> (intervalo em segundos, função)
ROTINAS: dict[str, tuple[int, Callable[..., dict]]] = {
    "emails": (60, lambda b, agora, asaas=None: emails.enviar_pendentes(b, agora=agora)),
    "online": (5 * 60, lambda b, agora, asaas=None: contar_online(b, agora)),
    "reembolsos": (3600, reembolsos_vencidos),
    "reconciliar_reembolsos": (120, reconciliar_reembolsos),  # PLAN-012 C6 (> 61 s: não muda o ritmo das outras nos testes de agendamento)
    "reaplicar_eventos_webhook": (300, reaplicar_eventos_webhook),  # PLAN-015 C6 (> 61 s: não muda o ritmo das outras nos testes de agendamento)
    "reconciliar_assinaturas": (600, reconciliar_assinaturas),  # PLAN-015 C7 (> 61 s: não muda o ritmo das outras nos testes de agendamento)
    "demos": (3600, lambda b, agora, asaas=None: demos(b, agora)),
    "aparelhos_parados": (24 * 3600, lambda b, agora, asaas=None: aparelhos_parados(b, agora)),
    "limpeza": (24 * 3600, lambda b, agora, asaas=None: limpeza(b, agora)),
}


def _pegar_trava(banco: Banco, dono: str, agora: float) -> bool:
    banco.executar("INSERT OR IGNORE INTO rotinas_trava (id, dono, ate) VALUES (1, '', 0)")
    return banco.executar(
        "UPDATE rotinas_trava SET dono=?, ate=? WHERE id=1 AND ate < ?", dono, agora + TRAVA_SEGUNDOS, agora
    ) == 1


def _soltar_trava(banco: Banco, dono: str) -> None:
    banco.executar("UPDATE rotinas_trava SET ate=0 WHERE id=1 AND dono=?", dono)


def rodar(banco: Banco, agora: float | None = None, forcar: bool = False, asaas=None) -> dict:
    """Roda as rotinas vencidas. Devolve o que cada uma fez, ou {"ocupado": True} se outra execução tem a trava."""
    agora = agora or time.time()
    dono = f"{os.getpid()}-{agora}"
    if not _pegar_trava(banco, dono, agora):
        return {"ocupado": True}
    feito: dict = {}
    try:
        ultimas = {r["nome"]: r["ultima"] for r in banco.todos("SELECT nome, ultima FROM rotinas_execucao")}
        for nome, (intervalo, funcao) in ROTINAS.items():
            if not forcar and agora - ultimas.get(nome, 0) < intervalo:
                continue
            try:
                feito[nome] = funcao(banco, agora, asaas=asaas)
            except Exception as e:  # uma rotina com erro não impede as outras
                log.exception("Rotina %s falhou", nome)
                feito[nome] = {"erro": type(e).__name__}
                continue
            banco.executar("INSERT OR REPLACE INTO rotinas_execucao (nome, ultima) VALUES (?, ?)", nome, agora)
    finally:
        _soltar_trava(banco, dono)
    return feito


def cliente_das_rotinas():
    """PLAN-015 C4 (L-01): as rotinas (que estornam) criam o cliente do Asaas pela mesma fábrica das APIs; endereço fora da lista = não roda."""
    from app import config
    from app.asaas.client import criar_cliente_asaas

    return criar_cliente_asaas(config.get_settings())


if __name__ == "__main__":
    from app import migracoes
    from app.config import get_settings

    logging.basicConfig(level=logging.INFO)
    asaas_das_rotinas = cliente_das_rotinas()  # antes do banco: configuração inválida recusa subir
    b = Banco(get_settings().database_path)
    with b.trava:
        migracoes.aplicar(b.con)
    print(rodar(b, asaas=asaas_das_rotinas))
