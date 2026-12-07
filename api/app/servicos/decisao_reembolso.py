"""Decisão de reembolso pela equipe (PLAN-012 C6, `POST /equipe/v1/reembolsos/{id}/decisao`): chave de idempotência, intenção condicional antes
do Asaas, recusa na mesma transação, aprovação com estorno, os três resultados do Asaas e a reconciliação.

Sem FastAPI: recebe o `Ator` (da sessão), devolve `(status, corpo)` para 200, 202 e 502, e levanta `ErroDeNegocio` para o que acontece ANTES de
qualquer efeito (404, 409, 422, 429). Ordem (plano, seção 5.2):
 1. permissão (defesa em profundidade), corpo e chave validados, pedido lido (404) e motivo de recusa conferido (`motivo_indisponivel`);
 2. limite de decisões por pessoa (20/h);
 3. UMA transação `BEGIN IMMEDIATE`: reservar a chave (INSERT; a PRIMARY KEY `(equipe_id, chave)` é a trava, nunca SELECT e depois INSERT),
    gravar a intenção (UPDATE condicional `situacao = 'em_analise' AND decisao_pendente IS NULL`) e a auditoria `reembolso_decisao_iniciada`.
    Se qualquer passo falha, a transação inteira desfaz (a chave não fica presa e o Asaas nunca foi chamado). Na recusa, a MESMA transação
    termina o trabalho (nenhum Asaas);
 4. aprovar, FORA da transação: `assinaturas.executar_estorno` e depois uma de três saídas, cada uma numa transação com a sua auditoria:
    200 (aprovado), 502 `asaas_recusou` (certo que nada mudou: volta para "Para decidir", chave `sem_efeito`) ou 202 `nao_confirmado`
    (ambíguo ou parcial: a decisão fica na aba "Em análise"). Nada é repetido sozinho: quem repete é a pessoa (mesma chave) ou a rotina,
    e a repetição só RELÊ as cobranças (`reconciliar`), nunca estorna.

A `resposta` guardada na chave é só ids e situação (ou o envelope de erro/202, que já é texto fixo): nenhum dado pessoal. Logs: só ids e o tipo
do erro; nunca e-mail, documento, motivo, texto do cliente nem a mensagem do Asaas.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import time

from app.asaas.client import AsaasClient
from app.db import Banco, transacao
from app.servicos import assinaturas
from app.servicos.assinaturas import MOTIVOS_RECUSA, STATUS_A_ESTORNAR, STATUS_ESTORNADOS, Vinculo
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.clientes_equipe import _equipe, _limitar, _motivo
from app.servicos.reembolsos_equipe import _SELECT, _dia_n, _plano_e_primeiro_pagamento, fora_do_prazo_disponivel
from app.servicos.registro import auditar_em

log = logging.getLogger("app.decisao_reembolso")

ROTA = "POST /reembolsos/{id}/decisao"
ACOES = ("aprovar", "recusar")
CAMPOS_DO_CORPO = frozenset({"acao", "motivo", "motivoRecusa"})
CHAVE_UUID_V4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
CONFERIR_APOS_SEGUNDOS = 120  # a rotina só reconcilia o que está "não confirmado" há mais que isto
LOTE_DA_ROTINA = 50
MSG_SEM_EFEITO = "O Asaas não fez o estorno. Nada foi estornado e o pedido voltou para «Para decidir»."
CORPO_502 = {"detail": {"codigo": "asaas_recusou", "mensagem": MSG_SEM_EFEITO}}
CORPO_202 = {"codigo": "nao_confirmado"}
_PAPEL_DO_SISTEMA = "sistema"


# ---------------------------------------------------------------- entrada

def normalizar_chave(valor: object) -> str:
    """UUID v4 (qualquer caixa) -> minúsculas. Ausente ou fora do formato: 422 `chave_idempotencia`."""
    v = valor.lower() if isinstance(valor, str) and len(valor) <= 64 else None
    if v is None or not CHAVE_UUID_V4.fullmatch(v):
        raise ErroDeNegocio(422, "chave_idempotencia", "Falta a chave de idempotência da decisão (um UUID v4 no cabeçalho Idempotency-Key).")
    return v


def _validar_corpo(corpo: object) -> dict:
    """`{acao, motivo normalizado, motivoRecusa}`. `motivoRecusa` obrigatório e da lista só na recusa; proibido na aprovação."""
    if not isinstance(corpo, dict) or not set(corpo) <= CAMPOS_DO_CORPO or corpo.get("acao") not in ACOES:
        raise ErroDeNegocio(422, "entrada_invalida", "Confira os dados enviados.")
    motivo = _motivo(corpo.get("motivo"))
    recusa = corpo.get("motivoRecusa")
    if corpo["acao"] == "aprovar":
        if recusa is not None:
            raise ErroDeNegocio(422, "motivo_recusa", "Aprovar não leva motivo de recusa.")
    elif not isinstance(recusa, str) or recusa not in MOTIVOS_RECUSA:
        raise ErroDeNegocio(422, "motivo_recusa", "Escolha um motivo de recusa da lista.")
    return {"acao": corpo["acao"], "motivo": motivo, "motivoRecusa": recusa}


def hash_do_pedido(pedido_id: int, corpo: dict) -> str:
    """SHA-256 de rota + id do pedido + corpo normalizado: a mesma chave com outro pedido ou outro corpo não passa por repetição."""
    normal = json.dumps({k: corpo.get(k) for k in sorted(CAMPOS_DO_CORPO)}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(f"{ROTA}\x1f{pedido_id}\x1f{normal}".encode("utf-8")).hexdigest()


def _resposta_200(pedido_id: int, situacao: str) -> dict:
    return {"pedido": {"id": pedido_id, "situacao": situacao}}


# ---------------------------------------------------------------- a chave

def _fechar_chave(con: sqlite3.Connection, equipe_id: str | None, chave: str | None, estado: str, status: int, resposta: dict) -> None:
    if equipe_id and chave:  # pedido aberto pela rotina (sem pessoa nem chave) não tem linha a atualizar
        con.execute("UPDATE equipe_idempotencia SET estado = ?, status_http = ?, resposta = ?, atualizada_em = ? WHERE equipe_id = ? AND chave = ?",
                    (estado, status, json.dumps(resposta, ensure_ascii=False, separators=(",", ":")), time.time(), equipe_id, chave))


def _historico(con: sqlite3.Connection, usuario_id: str, tipo: str, ator_id: str | None, acao: str, detalhe: dict) -> None:
    con.execute("INSERT INTO historico_conta (usuario_id, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?)",
                (usuario_id, tipo, ator_id, acao, json.dumps(detalhe, ensure_ascii=False)))


def _auditar(con: sqlite3.Connection, ator: Ator | None, acao: str, usuario_id: str, motivo: str, ip: str | None) -> None:
    """Uma linha da auditoria na transação de quem chama. Sem `ator` (rotina ou conferência): papel `sistema`, sem pessoa."""
    auditar_em(con, equipe_id=ator.id if ator else None, papel=ator.papel if ator else _PAPEL_DO_SISTEMA, acao=acao, alvo_tipo="conta",
               alvo_id=usuario_id, motivo=motivo, ip=ip if ator else None, aparelho=None)


# ---------------------------------------------------------------- decidir

def _ler_pedido(banco: Banco, pedido_id: object) -> dict:
    ok = type(pedido_id) is int and 1 <= pedido_id <= 10 ** 12
    r = banco.um(_SELECT + " WHERE p.id = ?", pedido_id) if ok else None
    if not r:
        raise ErroDeNegocio(404, "pedido_inexistente", "Não encontramos este pedido.")
    return r


def decidir(banco: Banco, asaas: AsaasClient, ator: Ator, pedido_id: int, corpo: dict, chave: object, ip: str | None = None) -> tuple[int, dict]:
    """Aprova ou recusa o pedido. Devolve `(status, corpo)` para 200/202/502; levanta `ErroDeNegocio` para 404/409/422/429."""
    equipe_id = _equipe(ator, "decidir_reembolso")
    k = normalizar_chave(chave)
    c = _validar_corpo(corpo)
    r = _ler_pedido(banco, pedido_id)
    if c["acao"] == "recusar" and c["motivoRecusa"] == "fora_do_prazo":
        _, pago_em = _plano_e_primeiro_pagamento(r)
        if not fora_do_prazo_disponivel(_dia_n(r["pedido_em"], pago_em)):
            raise ErroDeNegocio(422, "motivo_indisponivel", "Este motivo não vale para este pedido: ele foi feito dentro dos 7 dias.")
    _limitar(banco, ator, "decidir_reembolso", ip)
    h = hash_do_pedido(pedido_id, c)

    iniciada = _iniciar(banco, ator, equipe_id, pedido_id, c, k, h, ip)
    if iniciada["tipo"] == "repeticao":
        return _repeticao(banco, asaas, equipe_id, pedido_id, k, h, iniciada["linha"])
    if iniciada["tipo"] == "recusado":
        _avisar_sem_quebrar(banco, iniciada["usuario_id"], False, c["motivoRecusa"])
        return 200, iniciada["resposta"]
    return _aprovar(banco, asaas, ator, equipe_id, pedido_id, c, k, iniciada, ip)


def _iniciar(banco: Banco, ator: Ator, equipe_id: str, pedido_id: int, c: dict, k: str, h: str, ip: str | None) -> dict:
    """Passos 3 e 4 numa transação só. `tipo`: `repeticao` (a chave já existia: nada foi escrito), `recusado` (concluído aqui) ou `aprovar`."""
    agora = time.time()
    with transacao(banco) as con:
        try:
            con.execute("INSERT INTO equipe_idempotencia (equipe_id, chave, rota, hash_pedido, estado, criada_em, atualizada_em)"
                        " VALUES (?, ?, ?, ?, 'em_curso', ?, ?)", (equipe_id, k, ROTA, h, agora, agora))
        except sqlite3.IntegrityError:
            return {"tipo": "repeticao", "linha": dict(con.execute("SELECT * FROM equipe_idempotencia WHERE equipe_id = ? AND chave = ?",
                                                                 (equipe_id, k)).fetchone())}
        iniciada = assinaturas.reservar_intencao(con, pedido_id, c["acao"], k, equipe_id)
        if iniciada is None:
            raise assinaturas.porque_nao_reservou(con, pedido_id)  # a transação desfaz: nem a chave fica
        p = con.execute("SELECT usuario_id, status_anterior, subscription_id FROM pedidos_reembolso WHERE id = ?", (pedido_id,)).fetchone()
        usuario_id = p["usuario_id"]
        _auditar(con, ator, "reembolso_decisao_iniciada", usuario_id, c["motivo"], ip)  # antes de qualquer estorno
        if c["acao"] == "aprovar":
            return {"tipo": "aprovar", "usuario_id": usuario_id, "subscription_id": p["subscription_id"], "iniciada_em": iniciada}
        assinaturas.concluir_recusa(con, pedido_id, usuario_id, "equipe", equipe_id, c["motivoRecusa"], p["status_anterior"], com_intencao=True)
        _auditar(con, ator, "reembolso_recusado", usuario_id, c["motivo"], ip)
        _historico(con, usuario_id, "equipe", equipe_id, "reembolso_recusado", {"pedido": pedido_id, "motivo": c["motivoRecusa"]})
        resposta = _resposta_200(pedido_id, "recusado")
        _fechar_chave(con, equipe_id, k, "concluido", 200, resposta)
        return {"tipo": "recusado", "usuario_id": usuario_id, "resposta": resposta}


def _repeticao(banco: Banco, asaas: AsaasClient, equipe_id: str, pedido_id: int, k: str, h: str, linha: dict) -> tuple[int, dict]:
    """A chave já existe. Outro pedido/corpo: 422. Concluída ou sem efeito: a mesma resposta. Em curso: 409. Não confirmada: reconcilia."""
    if linha["hash_pedido"] != h:
        raise ErroDeNegocio(422, "chave_reutilizada", "Esta chave já foi usada em outro pedido de decisão. Abra a decisão de novo.")
    if linha["estado"] == "nao_confirmado":
        reconciliar(banco, asaas, pedido_id)
        linha = banco.um("SELECT * FROM equipe_idempotencia WHERE equipe_id = ? AND chave = ?", equipe_id, k) or linha
    if linha["estado"] in ("concluido", "sem_efeito") and linha["status_http"] and linha["resposta"]:
        return linha["status_http"], json.loads(linha["resposta"])
    if linha["estado"] == "nao_confirmado":
        return 202, CORPO_202
    raise ErroDeNegocio(409, "em_andamento", "Esta decisão ainda está em andamento. Confira a situação antes de repetir.")


def _aprovar(banco: Banco, asaas: AsaasClient, ator: Ator, equipe_id: str, pedido_id: int, c: dict, k: str, ini: dict, ip: str | None) -> tuple[int, dict]:
    usuario_id = ini["usuario_id"]
    sid = ini["subscription_id"] or (banco.um("SELECT subscription_id FROM assinaturas WHERE usuario_id = ?", usuario_id) or {}).get("subscription_id")
    v = Vinculo("em_curso", ini["iniciada_em"], k)  # este dono só fecha ESTA decisão (C6-1)
    r = assinaturas.executar_estorno(asaas, sid)
    if r.erro is None:
        try:
            with transacao(banco) as con:
                assinaturas.concluir_aprovacao(con, pedido_id, usuario_id, "equipe", equipe_id, v)
                _auditar(con, ator, "reembolso_aprovado", usuario_id, c["motivo"], ip)
                _historico(con, usuario_id, "equipe", equipe_id, "reembolso_aprovado", {"pedido": pedido_id, "cobrancas": r.estornadas})
                resposta = _resposta_200(pedido_id, "aprovado")
                _fechar_chave(con, equipe_id, k, "concluido", 200, resposta)
        except Exception as e:  # noqa: BLE001 - o dinheiro já saiu: nunca vira "nada aconteceu" nem 500 sem rastro
            log.error("Estorno do pedido %s feito, mas a conclusão falhou (%s); ficou não confirmado.", pedido_id, type(e).__name__)
            return _nao_confirmar(banco, ator, equipe_id, pedido_id, usuario_id, k, c["motivo"], ip, v)
        _avisar_sem_quebrar(banco, usuario_id, True, None)
        return 200, resposta
    log.warning("Estorno do pedido %s: %s (%s, %d aceito(s)).", pedido_id, "falha certa" if r.certo else "ambíguo ou parcial",
                type(r.erro).__name__, len(r.estornadas))
    if r.certo:
        try:
            with transacao(banco) as con:
                if not assinaturas.liberar_intencao(con, pedido_id, v):
                    raise assinaturas.DecisaoFechada()  # a decisão já não é desta chamada: nada é gravado (cai no "não confirmado" abaixo)
                _auditar(con, ator, "reembolso_estorno_falhou", usuario_id, c["motivo"], ip)
                _fechar_chave(con, equipe_id, k, "sem_efeito", 502, CORPO_502)
            return 502, CORPO_502
        except Exception as e:  # noqa: BLE001 - não consegui registrar o "sem efeito": o mais seguro é manter o pedido em "não confirmado"
            log.error("Não consegui registrar a falha certa do pedido %s (%s).", pedido_id, type(e).__name__)
    return _nao_confirmar(banco, ator, equipe_id, pedido_id, usuario_id, k, c["motivo"], ip, v)


def _nao_confirmar(banco: Banco, ator: Ator | None, equipe_id: str | None, pedido_id: int, usuario_id: str, k: str | None, motivo: str,
                   ip: str | None, v: Vinculo) -> tuple[int, dict]:
    """Ambíguo ou parcial: a decisão `v` fica na aba "Em análise" com `decisao_estado = 'nao_confirmado'`. Se a auditoria falhar, o estado ainda é gravado
    (segurança do dinheiro vale mais que a linha); se nem isso der, o pedido segue `em_curso` e fica para a conferência manual.

    Se a decisão `v` já não é a do pedido (um fechador atrasado a limpou, C6-1), NADA é marcado: não há decisão desta chamada para marcar, e marcar
    a de outra pessoa seria pior. Registra um erro (ids e códigos) e deixa a chave em `em_curso`: a repetição dela responde 409 `em_andamento`
    (honesto: a situação é desconhecida), nunca um 202 eterno que a reconciliação não consegue resolver. A resposta DESTA chamada continua 202:
    o dinheiro pode ter saído e a pessoa precisa conferir à mão."""
    for com_auditoria in (True, False):
        try:
            with transacao(banco) as con:
                if not assinaturas.marcar_nao_confirmado(con, pedido_id, v):
                    raise assinaturas.DecisaoFechada()
                if com_auditoria:
                    _auditar(con, ator, "reembolso_nao_confirmado", usuario_id, motivo, ip)
                _fechar_chave(con, equipe_id, k, "nao_confirmado", 202, CORPO_202)
            break
        except assinaturas.DecisaoFechada:
            log.error("A decisão em curso do pedido %s não é mais a que esta chamada abriu (estorno possivelmente feito); chave deixada em andamento."
                      " Conferir à mão.", pedido_id)
            break
        except Exception as e:  # noqa: BLE001
            log.error("Não consegui gravar o 'não confirmado' do pedido %s (%s, auditoria=%s).", pedido_id, type(e).__name__, com_auditoria)
    return 202, CORPO_202


def _avisar_sem_quebrar(banco: Banco, usuario_id: str, aprovado: bool, motivo_recusa: str | None) -> None:
    try:
        assinaturas.avisar_decisao(banco, usuario_id, aprovado, motivo_recusa)
    except Exception as e:  # noqa: BLE001 - a decisão já foi tomada e registrada; o aviso falho não a desfaz (e o endereço nunca vai ao log)
        log.warning("Falha ao enfileirar o aviso da decisão do pedido (%s).", type(e).__name__)


# ---------------------------------------------------------------- reconciliação

def _classificar(brutas: object) -> tuple[int, int]:
    """`(ainda pagas, já estornadas)` entre as cobranças. Resposta fora do formato: ValueError (a conferência não conclui nada)."""
    if not isinstance(brutas, list):
        raise ValueError("resposta do Asaas fora do formato")
    abertas = sum(1 for c in brutas if isinstance(c, dict) and c.get("status") in STATUS_A_ESTORNAR)
    estornadas = sum(1 for c in brutas if isinstance(c, dict) and c.get("status") in STATUS_ESTORNADOS)
    return abertas, estornadas


def reconciliar(banco: Banco, asaas: AsaasClient, pedido_id: int) -> str:
    """Relê as cobranças de um pedido `nao_confirmado` (nunca estorna). Todas as pagas estornadas -> conclui como aprovado (e termina o cancelamento);
    nenhuma estornada e o Asaas respondeu -> volta para "Para decidir" (`sem_efeito`); senão continua `nao_confirmado`. Devolve `concluido`,
    `sem_efeito`, `pendente` (ou `nada`: o pedido não está mais não confirmado). Roda pela repetição com a mesma chave e pela rotina.

    Limite conhecido: uma cobrança já estornada ANTES da decisão (histórico) conta como "estornada"; com outra ainda paga, o resultado é
    `pendente` (conservador: nunca decide dinheiro sozinho na dúvida)."""
    p = banco.um("SELECT id, usuario_id, subscription_id, decisao_pendente, decisao_chave, decisao_por_equipe, decisao_estado,"
                 " decisao_iniciada_em FROM pedidos_reembolso"
                 " WHERE id = ? AND situacao = 'em_analise'", pedido_id)
    if not p or p["decisao_estado"] != "nao_confirmado" or p["decisao_pendente"] != "aprovar":
        return "nada"
    sid = p["subscription_id"] or (banco.um("SELECT subscription_id FROM assinaturas WHERE usuario_id = ?", p["usuario_id"]) or {}).get("subscription_id")
    try:
        abertas, estornadas = _classificar(asaas.cobrancas_da_assinatura(sid))
    except Exception as e:  # noqa: BLE001 - o Asaas não respondeu direito: continua não confirmado
        log.warning("Conferência do pedido %s sem resposta do Asaas (%s).", pedido_id, type(e).__name__)
        return "pendente"
    if abertas and estornadas:
        return "pendente"  # parcial
    try:
        if abertas or not estornadas:  # nenhuma estornada (ainda pagas, ou nem havia o que estornar)
            return _fechar_sem_efeito(banco, p)
        assinaturas.cancelar_assinatura_no_asaas(asaas, sid)  # todas estornadas: falta só terminar o cancelamento (cancelar já cancelada é sucesso)
    except assinaturas.DecisaoFechada:
        return "nada"
    except Exception as e:  # noqa: BLE001
        log.warning("Conferência do pedido %s não terminou (%s).", pedido_id, type(e).__name__)
        return "pendente"
    return _fechar_concluido(banco, p)


def _vinculo_lido(p: dict) -> Vinculo:
    """A decisão que `reconciliar` leu no início: os fechadores só agem se o pedido ainda tem exatamente esta (C6-1)."""
    return Vinculo("nao_confirmado", p["decisao_iniciada_em"], p["decisao_chave"])


def _fechar_sem_efeito(banco: Banco, p: dict) -> str:
    with transacao(banco) as con:
        if not assinaturas.liberar_intencao(con, p["id"], _vinculo_lido(p)):
            raise assinaturas.DecisaoFechada()
        _auditar(con, None, "reembolso_estorno_falhou", p["usuario_id"], "Conferência: nenhum estorno foi feito", None)
        _fechar_chave(con, p["decisao_por_equipe"], p["decisao_chave"], "sem_efeito", 502, CORPO_502)
    return "sem_efeito"


def _fechar_concluido(banco: Banco, p: dict) -> str:
    equipe_id = p["decisao_por_equipe"]
    tipo, quem = ("equipe", equipe_id) if equipe_id else ("sistema", "aprovado por prazo")
    try:
        with transacao(banco) as con:
            assinaturas.concluir_aprovacao(con, p["id"], p["usuario_id"], tipo, quem, _vinculo_lido(p))
            _auditar(con, None, "reembolso_aprovado", p["usuario_id"], "Conferência do estorno no Asaas", None)
            _historico(con, p["usuario_id"], tipo, quem, "reembolso_aprovado", {"pedido": p["id"], "conferido": True})
            _fechar_chave(con, equipe_id, p["decisao_chave"], "concluido", 200, _resposta_200(p["id"], "aprovado"))
    except assinaturas.DecisaoFechada:
        return "nada"
    _avisar_sem_quebrar(banco, p["usuario_id"], True, None)
    return "concluido"


def reconciliar_pendentes(banco: Banco, asaas: AsaasClient, agora: float) -> dict:
    """Rotina `reconciliar_reembolsos`: os `nao_confirmado` há mais de 2 minutos (no máximo `LOTE_DA_ROTINA` por rodada). Repetir não faz nada."""
    ids = [r["id"] for r in banco.todos(
        "SELECT id FROM pedidos_reembolso WHERE situacao = 'em_analise' AND decisao_estado = 'nao_confirmado' AND decisao_iniciada_em < ?"
        " ORDER BY id LIMIT ?", agora - CONFERIR_APOS_SEGUNDOS, LOTE_DA_ROTINA)]
    feito = {"conferidos": 0, "concluidos": 0, "sem_efeito": 0, "pendentes": 0}
    erros = 0
    for i in ids:
        try:
            resultado = reconciliar(banco, asaas, i)
        except Exception as e:  # noqa: BLE001 - um pedido com problema não impede os outros
            log.error("Conferência do pedido %s falhou (%s).", i, type(e).__name__)
            erros += 1
            continue
        if resultado == "nada":
            continue
        feito["conferidos"] += 1
        feito[{"concluido": "concluidos", "sem_efeito": "sem_efeito", "pendente": "pendentes"}[resultado]] += 1
    if erros:
        feito["erros"] = erros
    return feito
