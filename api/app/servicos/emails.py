"""Fila de e-mail de saída (preparação para suporte e admin, passo 5, 30/11/2026).

Todo e-mail passa por `emails_saida`:
- `enviar_agora` grava a mensagem e tenta enviar na hora. Se o envio falhar (ou não houver SMTP), ela fica
  `pendente` e a rotina `enviar_pendentes` tenta de novo, até 5 vezes, com espera crescente.
- `registrar_codigo` só anota que um código de verificação (2FA) saiu: o código nunca é gravado e não há nova
  tentativa (ele vence em 10 minutos; a pessoa pede outro).

A mensagem fica guardada inteira (para reenviar igual) só até ser enviada ou desistida; a limpeza diária apaga as
linhas com mais de 90 dias.
"""
from __future__ import annotations

import logging
import time
from email import message_from_bytes, policy
from email.message import EmailMessage
from typing import Callable

from app.config import get_settings
from app.db import Banco

MAX_TENTATIVAS = 5
ESPERAS = [60, 5 * 60, 15 * 60, 60 * 60]  # segundos até a próxima tentativa, depois da 1ª, 2ª, 3ª e 4ª falha

Enviar = Callable[[EmailMessage], bool]

log = logging.getLogger("orbita.email")


def _logar_falha(id_: int, tipo: str, tentativa: int) -> None:
    """ARES-QA-041: a falha de envio se identifica pelo id da fila e pelo tipo, nunca pelo endereço."""
    log.warning("Envio de e-mail falhou (id=%s, tipo=%s, tentativa=%s)", id_, tipo, tentativa)


def _enviar_padrao(msg: EmailMessage) -> bool:
    from app import correio  # tardio: os testes trocam correio.enviar

    return correio.enviar(msg)


def _anotar_resultado(banco: Banco, id_: int, ok: bool, tentativas: int, agora: float) -> None:
    if ok:
        banco.executar(
            "UPDATE emails_saida SET situacao='enviado', tentativas=?, enviado_em=?, mensagem=NULL, ultimo_erro=NULL WHERE id=?",
            tentativas, agora, id_,
        )
    elif tentativas >= MAX_TENTATIVAS:
        banco.executar(
            "UPDATE emails_saida SET situacao='falhou', tentativas=?, ultimo_erro='envio falhou', mensagem=NULL WHERE id=?",
            tentativas, id_,
        )
    else:
        banco.executar(
            "UPDATE emails_saida SET tentativas=?, proxima_tentativa=?, ultimo_erro='envio falhou' WHERE id=?",
            tentativas, agora + ESPERAS[tentativas - 1], id_,
        )


def enviar_agora(banco: Banco, msg: EmailMessage, tipo: str, enviar: Enviar | None = None) -> bool:
    """Grava na fila e tenta enviar já. Devolve se saiu agora; se não, a rotina repete."""
    agora = time.time()
    with banco.trava, banco.con:
        cur = banco.con.execute(
            "INSERT INTO emails_saida (tipo, destino, assunto, mensagem, situacao, tentativas, proxima_tentativa, criado_em)"
            " VALUES (?,?,?,?, 'pendente', 0, ?, ?)",
            (tipo, str(msg["To"]), str(msg["Subject"] or ""), msg.as_bytes(), agora, agora),
        )
        id_ = cur.lastrowid
    if not get_settings().smtp_host and enviar is None:
        return False  # desenvolvimento sem SMTP: fica pendente, sem gastar tentativa
    ok = (enviar or _enviar_padrao)(msg)
    if not ok:
        _logar_falha(id_, tipo, 1)
    _anotar_resultado(banco, id_, ok, 1, time.time())
    return ok


def registrar_codigo(banco: Banco, destino: str, finalidade: str) -> None:
    """Anota que um código saiu, sem o código."""
    agora = time.time()
    banco.executar(
        "INSERT INTO emails_saida (tipo, destino, assunto, situacao, tentativas, criado_em, enviado_em)"
        " VALUES (?, ?, 'Código de verificação', 'direto', 1, ?, ?)",
        f"codigo:{finalidade}", destino, agora, agora,
    )


def enviar_pendentes(banco: Banco, enviar: Enviar | None = None, agora: float | None = None, limite: int = 50) -> dict:
    """Rotina: tenta de novo os pendentes cuja hora chegou. Sem SMTP (e sem `enviar` de teste), não faz nada."""
    if not get_settings().smtp_host and enviar is None:
        return {"enviados": 0, "falhas": 0, "sem_smtp": True}
    agora = agora or time.time()
    linhas = banco.todos(
        "SELECT id, tipo, mensagem, tentativas FROM emails_saida WHERE situacao='pendente' AND proxima_tentativa <= ?"
        " ORDER BY id LIMIT ?",
        agora, limite,
    )
    enviados = falhas = 0
    for l in linhas:
        msg = message_from_bytes(l["mensagem"], policy=policy.default)
        ok = (enviar or _enviar_padrao)(msg)
        if not ok:
            _logar_falha(l["id"], l["tipo"], l["tentativas"] + 1)
        _anotar_resultado(banco, l["id"], ok, l["tentativas"] + 1, agora)
        enviados += ok
        falhas += not ok
    return {"enviados": enviados, "falhas": falhas}


def resumo(banco: Banco) -> dict:
    """Quantos e-mails em cada situação (para a área da equipe)."""
    return {r["situacao"]: r["n"] for r in banco.todos("SELECT situacao, COUNT(*) AS n FROM emails_saida GROUP BY situacao")}
