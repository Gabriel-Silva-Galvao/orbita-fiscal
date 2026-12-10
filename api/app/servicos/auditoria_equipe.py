"""Auditoria vista pela equipe (PLAN-014 C4, D-16): lista com filtros, opções dos filtros e conferência da cadeia de hashes.

Sem FastAPI: recebe o `Ator` (da sessão, com papel e área) e levanta `ErroDeNegocio`. Regras:
- Só Admin no `admin.` (ações `ver_auditoria` e `conferir_cadeia_auditoria`, D-H): o serviço confere de novo a matriz (defesa em profundidade).
- Resposta por LISTA DE CAMPOS PERMITIDOS (id, quando, pessoa, ação e rótulo, alvo, motivo): nunca `ip`, `aparelho`, `hash` nem `hash_anterior`
  (Q-07, RNF-05). O único pedaço de hash que sai é o `carimbo` da conferência (id da última linha mais 16 caracteres do hash dela, Q-08).
- SQL de texto fixo: cada filtro é um fragmento constante de `_FILTROS` e o valor vai sempre por `?`; nenhum texto digitado entra no SQL.
  Os valores são validados por formato ANTES (id de pessoa, uuid4, dígitos, `AAAA-MM-DD`, ação da lista fechada); fora disso, 422.
- Ler é auditado: `ver_auditoria` é gravada NA transação da leitura (se falhar, a lista não sai: 500 sem dado); `conferiu_cadeia` é gravada
  depois da conferência, antes de devolver o resultado.
- Cadeia: uma conferência por vez no processo (trava não bloqueante, 409), em lotes de `LOTE` por `id`, numa leitura com instantâneo do WAL
  (outra conexão, sem segurar a trava de escrita nem a conexão da API), com orçamento de `ORCAMENTO_SEGUNDOS`; acabou o tempo com linhas
  por ler: `incompleta`, com a última linha conferida. Limite honesto: detecta linha mudada ou apagada no meio; não detecta o fim cortado nem
  todos os hashes refeitos por quem tem o arquivo (o carimbo anotado fora do sistema reduz isso).
"""
from __future__ import annotations

import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, time as hora, timedelta, timezone
from typing import Callable, Iterator

from app.db import Banco, transacao
from app.servicos import negativas, registro
from app.servicos.acesso_plugin import FUSO_BRASILIA
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.clientes_equipe import _equipe, _iso_texto, _limitar
from app.servicos.registro import auditar_em

LIMITE_PADRAO, LIMITE_MAX = 50, 100
PERIODO_MAX_DIAS = 400
LOTE = registro.LOTE_DA_CADEIA  # linhas por lote da conferência (os testes trocam)
ORCAMENTO_SEGUNDOS = 20.0  # tempo máximo de uma conferência (os testes trocam)
PESSOAS_MAX = 500

# Ação gravada na `auditoria` -> rótulo em português. É a lista fechada do filtro `acao` e das opções; ação gravada que não esteja aqui
# (de um código mais novo) aparece com o rótulo genérico, nunca com o código cru.
ROTULOS_AUDITORIA: dict[str, str] = {
    "entrou": "Entrou na área da equipe",
    "saiu": "Saiu da área da equipe",
    "trocou_area": "Abriu a outra área da equipe",
    "reautenticou": "Confirmou a senha e o código de novo",
    "usou_recuperacao": "Entrou com um código de recuperação",
    "bloqueou_conta": "Conta da equipe bloqueada por tentativas",
    "bloqueou_conta_fator": "Conta da equipe bloqueada por erros do código",
    "alertou_tentativas": "Alerta de muitas tentativas de entrada",
    "criou_primeiro_admin": "Primeiro Admin criado no servidor",
    "resetou_fator": "Segundo fator refeito no servidor",
    "desbloqueou_conta": "Conta da equipe desbloqueada no servidor",
    "buscar_cliente": "Buscou um cliente",
    "ver_ficha": "Abriu a ficha de um cliente",
    "ver_documento_inteiro": "Viu o documento inteiro de um cliente",
    "equipe_encerrou_sessoes": "Encerrou as sessões de um cliente",
    "ver_fila_reembolsos": "Abriu a fila de reembolsos",
    "ver_reembolso": "Abriu um pedido de reembolso",
    "reembolso_decisao_iniciada": "Começou a decidir um reembolso",
    "reembolso_aprovado": "Aprovou um reembolso",
    "reembolso_recusado": "Recusou um reembolso",
    "reembolso_estorno_falhou": "O estorno de um reembolso não saiu",
    "reembolso_nao_confirmado": "Estorno de um reembolso sem confirmação",
    "acesso_negado": "Tentou algo que o papel não permite",
    "limite_excedido": "Passou do limite de uso",
    "ver_auditoria": "Abriu a auditoria",
    "conferiu_cadeia": "Conferiu a cadeia da auditoria",
    "suspendeu_conta": "Suspendeu uma conta",
    "reativou_conta": "Reativou uma conta",
    "encerrou_sessoes": "Encerrou sessões de uma conta",
    "trocou_nome": "Trocou o nome de uma conta",
    "excluiu_conta": "Excluiu uma conta",
    "assinou": "Assinou um plano em nome de uma conta",
    "dados_da_nota": "Atualizou os dados da nota fiscal de uma conta",
    "trocou_plano": "Trocou o plano de uma conta",
    "trocou_forma": "Trocou a forma de pagamento de uma conta",
    "cancelou": "Cancelou a assinatura de uma conta",
    "reativou": "Reativou a assinatura de uma conta",
    "pediu_reembolso": "Pediu reembolso em nome de uma conta",
    "ativou_demo": "Ativou o plano Demo de uma conta",
    "desconectou_aparelho": "Desconectou um aparelho do plugin",
    "revogou_aparelhos": "Revogou aparelhos do plugin de uma conta",
}
ROTULO_GENERICO = "Ação registrada"
# O filtro `pedido`: `decisao_reembolso._auditar` e `reembolsos_equipe` gravam `alvo_tipo='conta'` e `alvo_id=<usuario_id>` (o id do pedido NÃO
# vai para a auditoria). O filtro acha a conta dona do pedido e mostra as linhas de reembolso dela.
ACOES_DE_REEMBOLSO = ("reembolso_decisao_iniciada", "reembolso_aprovado", "reembolso_recusado", "reembolso_estorno_falhou",
                      "reembolso_nao_confirmado", "ver_reembolso")

_PARAMETROS = frozenset({"pessoa", "acao", "cliente", "pedido", "de", "ate"})
_PESSOA = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PEDIDO = re.compile(r"[0-9]{1,12}")
_DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

_SELECT = ("SELECT a.id, a.quando, a.equipe_id, a.papel, a.acao, a.alvo_tipo, a.alvo_id, a.motivo, e.nome AS pessoa_nome"
           " FROM auditoria a LEFT JOIN equipe e ON e.id = a.equipe_id")
_FILTROS = {  # fragmentos constantes: o que o usuário escolhe é só QUAL fragmento entra, nunca o texto dele
    "antes": "a.id < ?",
    "pessoa": "a.equipe_id = ?",
    "acao": "a.acao = ?",
    "cliente": "a.alvo_tipo = 'conta' AND a.alvo_id = ?",
    "pedido": "a.alvo_tipo = 'conta' AND a.alvo_id = ? AND a.acao IN ('" + "', '".join(ACOES_DE_REEMBOLSO) + "')",
    "de": "a.quando >= ?",
    "ate": "a.quando < ?",
}
_ORDEM = " ORDER BY a.id DESC LIMIT ?"
_USUARIO_DO_PEDIDO = "SELECT usuario_id FROM pedidos_reembolso WHERE id = ?"
_PESSOAS = ("SELECT id, nome, papel, removido_em FROM equipe ORDER BY lower(nome), id LIMIT " + str(PESSOAS_MAX))

_trava_da_conferencia = threading.Lock()  # uma conferência por vez neste processo


def _invalido() -> ErroDeNegocio:
    return ErroDeNegocio(422, "parametro_invalido", "Parâmetro de consulta inválido.")


def _dia(texto: str) -> date:
    if not _DATA.fullmatch(texto):
        raise _invalido()
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise _invalido() from None


def _utc(dia: date) -> str:
    """Meia-noite de `dia` em America/Sao_Paulo (MD-17), convertida para UTC no formato do `datetime('now')` do SQLite."""
    return datetime.combine(dia, hora.min, tzinfo=FUSO_BRASILIA).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _valores(filtros: dict, limite: object, antes: object) -> dict:
    """Valida tudo por formato e devolve os valores prontos para o SQL (só os filtros dados, na ordem de `_FILTROS`)."""
    if not isinstance(filtros, dict) or set(filtros) - _PARAMETROS:
        raise _invalido()
    if type(limite) is not int or not 1 <= limite <= LIMITE_MAX:
        raise _invalido()
    if antes is not None and (type(antes) is not int or not 1 <= antes <= 2 ** 62):
        raise _invalido()
    v: dict = {}
    if antes is not None:
        v["antes"] = antes
    for nome, valor in filtros.items():
        if valor is None:
            continue
        if not isinstance(valor, str):
            raise _invalido()
        if nome == "pessoa":
            if not _PESSOA.fullmatch(valor):
                raise _invalido()
            v["pessoa"] = valor
        elif nome == "acao":
            if valor not in ROTULOS_AUDITORIA:
                raise _invalido()
            v["acao"] = valor
        elif nome == "cliente":
            alvo = negativas.alvo_valido(valor)
            if alvo is None:
                raise _invalido()
            v["cliente"] = alvo
        elif nome == "pedido":
            if not _PEDIDO.fullmatch(valor):
                raise _invalido()
            v["pedido"] = int(valor)
        else:  # de, ate
            v[nome] = _dia(valor)
    if "de" in v and "ate" in v and (v["ate"] < v["de"] or (v["ate"] - v["de"]).days + 1 > PERIODO_MAX_DIAS):
        raise _invalido()
    return v


def _item(l: sqlite3.Row) -> dict:
    return {
        "id": l["id"], "quando": _iso_texto(l["quando"]),
        "pessoa": {"id": l["equipe_id"], "nome": l["pessoa_nome"], "papel": l["papel"]} if l["equipe_id"] else None,  # sistema e servidor: nula
        "acao": l["acao"], "acaoRotulo": ROTULOS_AUDITORIA.get(l["acao"], ROTULO_GENERICO),
        "alvo": {"tipo": l["alvo_tipo"], "id": l["alvo_id"]} if (l["alvo_tipo"] or l["alvo_id"]) else None,
        "motivo": l["motivo"],
    }


def listar(banco: Banco, ator: Ator, filtros: dict, limite: int, antes: int | None, ip: str | None = None) -> dict:
    """Uma página (do mais novo para o mais antigo, keyset por `id`): `{"itens": [...], "proximo": id | None}`. Grava `ver_auditoria` na
    mesma transação da leitura (sem alvo nem motivo); o 429 também é auditado (Q-14)."""
    _equipe(ator, "ver_auditoria")
    v = _valores(filtros, limite, antes)
    _limitar(banco, ator, "ver_auditoria", ip)
    with transacao(banco) as con:
        args: list = []
        onde: list[str] = []
        vazio = False
        for nome, fragmento in _FILTROS.items():
            if nome not in v:
                continue
            valor = v[nome]
            if nome == "pedido":
                dono = con.execute(_USUARIO_DO_PEDIDO, (valor,)).fetchone()
                if dono is None:
                    vazio = True  # pedido que não existe: lista vazia (não é erro)
                    break
                valor = dono["usuario_id"]
            elif nome in ("de", "ate"):
                valor = _utc(valor if nome == "de" else valor + timedelta(days=1))  # `ate` é inclusivo: o fim é a meia-noite seguinte
            onde.append(fragmento)
            args.append(valor)
        linhas = []
        if not vazio:
            sql = _SELECT + (" WHERE " + " AND ".join(onde) if onde else "") + _ORDEM
            linhas = con.execute(sql, (*args, limite + 1)).fetchall()
        pagina = linhas[:limite]
        resposta = {"itens": [_item(l) for l in pagina], "proximo": pagina[-1]["id"] if len(linhas) > limite else None}
        auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao="ver_auditoria", alvo_tipo=None, alvo_id=None, motivo=None, ip=ip, aparelho=None)
    return resposta


def opcoes(banco: Banco, ator: Ator) -> dict:
    """As pessoas da equipe (id, nome, papel; removidas marcadas) e a lista fechada de ações com rótulo. Sem e-mail nem dado sensível."""
    _equipe(ator, "ver_auditoria")
    pessoas = [{"id": p["id"], "nome": p["nome"], "papel": p["papel"], "removida": p["removido_em"] is not None} for p in banco.todos(_PESSOAS)]
    acoes = [{"id": a, "rotulo": r} for a, r in sorted(ROTULOS_AUDITORIA.items(), key=lambda x: (x[1].lower(), x[0]))]
    return {"pessoas": pessoas, "acoes": acoes}


# ---------------------------------------------------------------- conferência da cadeia

def _caminho_do_arquivo(banco: Banco) -> str:
    with banco.trava:
        linha = banco.con.execute("PRAGMA database_list").fetchone()
    return linha[2] if linha and linha[2] else ""  # banco em memória: sem arquivo


@contextmanager
def _leitor(banco: Banco) -> Iterator[Callable[[int, int], list]]:
    """Leitor em lotes. Com arquivo: outra conexão, só leitura, numa transação (instantâneo do WAL: lê um estado coerente sem segurar a
    trava de escrita nem a conexão da API). Em memória (só testes): a conexão da API, com a trava só durante cada lote."""
    arquivo = _caminho_do_arquivo(banco)
    if not arquivo:
        def com_trava(depois: int, tamanho: int) -> list:
            with banco.trava:
                return registro._ler_lote(banco.con, depois, tamanho)

        yield com_trava
        return
    con = sqlite3.connect(arquivo, timeout=5)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")  # o instantâneo começa na primeira leitura e vale até o fim
        yield lambda depois, tamanho: registro._ler_lote(con, depois, tamanho)
    finally:
        con.close()


def conferir_cadeia(banco: Banco, ator: Ator, ip: str | None = None) -> dict:
    """Confere a cadeia de hashes. `{situacao: "integra" | "quebrada" | "incompleta", linhasConferidas, primeiraLinha, ultimaLinha, ...}`;
    `quebradaNaLinha` quando quebrada; `carimbo` só quando íntegra. Outra conferência em curso: 409 (e não gasta o limite). Grava
    `conferiu_cadeia` depois de conferir; se a gravação falhar: 500 sem resultado."""
    _equipe(ator, "conferir_cadeia_auditoria")
    if not _trava_da_conferencia.acquire(blocking=False):
        raise ErroDeNegocio(409, "conferencia_em_andamento", "Já há uma conferência em andamento. Espere ela terminar.")
    try:
        _limitar(banco, ator, "conferir_cadeia_auditoria", ip)
        with _leitor(banco) as ler:
            v = registro.verificar_cadeia(ler, LOTE, ORCAMENTO_SEGUNDOS)
        resposta: dict = {
            "situacao": "quebrada" if v.quebrada_na is not None else ("integra" if v.completa else "incompleta"),
            "linhasConferidas": v.conferidas, "primeiraLinha": v.primeira,
            "ultimaLinha": {"id": v.ultima[0], "quando": _iso_texto(v.ultima[1])} if v.ultima else None,
        }
        if v.quebrada_na is not None:
            resposta["quebradaNaLinha"] = v.quebrada_na
        elif v.completa and v.ultima:
            resposta["carimbo"] = f"{v.ultima[0]}-{v.ultimo_hash[:16]}"  # Q-08: para o dono anotar fora do sistema
        with transacao(banco) as con:
            auditar_em(con, equipe_id=ator.id, papel=ator.papel, acao="conferiu_cadeia", alvo_tipo=None, alvo_id=None, motivo=None, ip=ip,
                       aparelho=None)
        return resposta
    finally:
        _trava_da_conferencia.release()
