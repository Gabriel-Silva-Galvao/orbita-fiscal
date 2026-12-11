"""Plano Demo (PLAN-009, B3): 7 dias grátis, sem cartão e sem Asaas, um por pessoa.

Serviço sem FastAPI: recebe o `Ator` e o `Banco`, levanta `ErroDeNegocio` e devolve dicionários. O Demo NÃO é assinatura:
vive em tabelas próprias (`demos`, `demo_marcas`), fora de `PLANOS`/`assinaturas`, e nunca chama o Asaas.

Regras (DN-xx provisórias do plano, constantes aqui):
- DN-08: 7 x 24 h a partir da ativação, só no relógio do servidor (`agora` injetável nos testes).
- DN-10: um por pessoa = e-mail normalizado (`auth.normalizar_destino`) em HMAC-SHA-256 com `ANTIABUSO_CHAVE` (a marca
  sobrevive à exclusão da conta e é a trava da corrida: `INSERT` na chave única) + limite brando de 3 ativações por IP em
  24 h (em memória, chave com hash; o IP nunca vai ao banco nem ao log).
- DN-11: a marca é guardada por 24 meses (`limpar_marcas`). Quem JÁ PAGOU também ganha a marca (`marcar_email`, no pagamento e na
  exclusão da conta): ARES-SEC-045.
- DN-12: quem já pagou algum plano não ativa o Demo. DN-15: desligado por padrão (`DEMO_HABILITADO`).
- DN-13/14: ao fim, a conta continua, as conexões do Demo são desfeitas e saem os e-mails de véspera e de fim.

O QUE A B4 DEVE CHAMAR (ganchos; nada disto foi ligado nas rotas nesta rodada):
- `POST /billing/demo` -> `ativar(banco, Ator.cliente(uid), uid, email_da_conta, ip_do_cliente(req))`, que devolve
  `(dados, criado)`: 201 se `criado`, 200 se for o mesmo Demo vigente. `dados` = `{plano, ativado_em, termina_em, aparelhos_max}`.
  Erros: 404 `indisponivel`, 403 `conta_suspensa`, 409 `demo_indisponivel` (mensagem única), 409 `em_andamento`, 429 `muitas_ativacoes`.
- `GET /billing/plano` -> `estado(banco, uid)` na chave `demo` (`None` ou `{termina_em, encerrado}`).
- `rotinas.py` -> `encerrar_vencidos(banco, agora)` e `avisar_vespera(banco, agora)` (de hora em hora) e
  `limpar_marcas(banco, agora)` dentro da limpeza.
- `contas.excluir` -> `acesso_plugin.revogar_tudo(..., "conta_excluida")` (o Demo da conta excluída é encerrado, como
  `conta_excluida`, pela próxima `encerrar_vencidos`; a marca fica).
"""
from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
from datetime import datetime

from app.auth import Limitador, normalizar_destino
from app.config import ANTIABUSO_CHAVE_MIN, get_settings
from app.db import Banco
from app.servicos import acesso_plugin
from app.servicos.assinaturas import STATUS_FINAIS, tem_acesso, uma_operacao_por_vez
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.registro import registrar

DIA = 86400
DEMO_DURACAO = 7 * DIA  # DN-08
DEMO_MARCA_GUARDA = 730 * DIA  # DN-11: 24 meses
IP_MAX, IP_JANELA = 3, DIA  # DN-10: limite brando por IP
AVISO_VESPERA = DIA  # avisa quando faltam até 24 h
MENSAGEM_INDISPONIVEL = "O Demo não está disponível para esta conta. Escolha um plano para continuar."

# Memória do processo, como o limitador do login (vale `IP_MAX x processos`; é limite brando por desenho: a marca e as
# tabelas é que são firmes). A chave é um hash curto: o IP não fica legível.
LIMITADOR_IP = Limitador(IP_JANELA)


def _indisponivel() -> ErroDeNegocio:
    return ErroDeNegocio(409, "demo_indisponivel", MENSAGEM_INDISPONIVEL)  # a MESMA mensagem em toda recusa (T-19)


def _marca(email: str) -> str:
    """HMAC-SHA-256(ANTIABUSO_CHAVE, e-mail normalizado). Sem a chave não se refaz a marca de um e-mail conhecido."""
    chave = get_settings().antiabuso_chave.encode()
    return hmac.new(chave, normalizar_destino(email).encode(), hashlib.sha256).hexdigest()


def _dados(d: dict) -> dict:
    return {"plano": "demo", "ativado_em": d["ativado_em"], "termina_em": d["termina_em"], "aparelhos_max": acesso_plugin.LIMITE_APARELHOS["demo"]}


def _brasilia(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=acesso_plugin.FUSO_BRASILIA).strftime("%d/%m/%Y")


def ja_pagou(banco: Banco, usuario_id: str) -> bool:
    """DN-12: a conta tem (ou teve) assinatura com a primeira cobrança paga, na atual ou em `assinaturas_anteriores`."""
    a = banco.um("SELECT primeira_paga_em FROM assinaturas WHERE usuario_id = ?", usuario_id)
    if a and a["primeira_paga_em"]:
        return True
    return bool(banco.um("SELECT 1 FROM assinaturas_anteriores WHERE usuario_id = ? AND primeira_paga_em IS NOT NULL LIMIT 1", usuario_id))


def marcar_email(banco: Banco, email: str, agora: float | None = None, con=None) -> bool:
    """ARES-SEC-045: guarda a marca HMAC do e-mail de quem JÁ PAGOU, para que a exclusão da conta (que apaga o `usuario_id`)
    não devolva o Demo a quem o plano pago impede de usá-lo (DN-12). Upsert: a guarda só aumenta (`MAX`). Sem chave
    antiabuso forte não grava e não falha (a exclusão e o pagamento nunca dependem dela). Sem log: nem o e-mail, nem a marca."""
    if len(get_settings().antiabuso_chave) < ANTIABUSO_CHAVE_MIN:
        return False
    agora = time.time() if agora is None else agora
    sql = ("INSERT INTO demo_marcas (chave, criada_em, guardar_ate) VALUES (?, ?, ?)"
           " ON CONFLICT(chave) DO UPDATE SET guardar_ate = MAX(guardar_ate, excluded.guardar_ate)")
    if con is not None:  # PLAN-015 C6: dentro da transação de quem chama (mudar_status); `executar` a confirmaria
        con.execute(sql, (_marca(email), agora, agora + DEMO_MARCA_GUARDA))
    else:
        banco.executar(sql, _marca(email), agora, agora + DEMO_MARCA_GUARDA)
    return True


def estado(banco: Banco, usuario_id: str, agora: float | None = None) -> dict | None:
    """`None` se a conta nunca teve Demo; senão `{termina_em, encerrado}` (encerrado = a rotina marcou ou o prazo já passou)."""
    agora = time.time() if agora is None else agora
    d = banco.um("SELECT termina_em, encerrado_em FROM demos WHERE usuario_id = ?", usuario_id)
    if not d:
        return None
    return {"termina_em": d["termina_em"], "encerrado": d["encerrado_em"] is not None or agora >= d["termina_em"]}


def ativar(banco: Banco, ator: Ator, usuario_id: str, email: str, ip: str, agora: float | None = None) -> tuple[dict, bool]:
    """Ativa o Demo da conta. Devolve `(dados, criado)`; `criado` é False quando já havia Demo vigente (idempotente: o mesmo
    Demo, sem esticar o prazo). Ordem da §5.2: desligado -> conta -> assinatura -> já pagou -> Demo da conta -> IP -> gravação.
    `email` é o da conta (já verificado no cadastro). Toda recusa 409 usa a mesma mensagem."""
    ator.pode_agir_sobre(usuario_id)
    agora = time.time() if agora is None else agora
    s = get_settings()
    # 1) desligado, ou sem chave forte (falha fechada: nunca grava marca com chave fraca)
    if not s.demo_habilitado or len(s.antiabuso_chave) < ANTIABUSO_CHAVE_MIN:
        raise ErroDeNegocio(404, "indisponivel", "O Demo não está disponível no momento.")
    with uma_operacao_por_vez(banco, usuario_id):  # a mesma reserva do `assinar`: não corre junto com a cobrança
        # 2) conta ativa; assinatura com acesso, em qualquer estado não final, ou pendente
        u = banco.um("SELECT situacao FROM usuarios WHERE id = ?", usuario_id)
        if not u:
            raise ErroDeNegocio(404, "conta_inexistente", "Conta não encontrada.")
        if u["situacao"] != "ativa":
            raise ErroDeNegocio(403, "conta_suspensa", "Esta conta está suspensa. Fale com o suporte da Órbita.")
        a = banco.um("SELECT status_acesso, acesso_ate, primeira_paga_em FROM assinaturas WHERE usuario_id = ?", usuario_id)
        if a and (tem_acesso(a, datetime.fromtimestamp(agora).date()) or a["status_acesso"] not in STATUS_FINAIS):
            raise _indisponivel()
        # 3) já pagou algum plano (DN-12): assinatura atual ou anterior com primeira cobrança paga
        if ja_pagou(banco, usuario_id):
            raise _indisponivel()
        # 4) Demo da conta: vigente -> o mesmo (200); antigo -> recusa
        d = banco.um("SELECT ativado_em, termina_em, encerrado_em FROM demos WHERE usuario_id = ?", usuario_id)
        if d:
            if d["encerrado_em"] is None and agora < d["termina_em"]:
                return _dados(d), False
            raise _indisponivel()
        # 5) limite brando por IP (gasta a tentativa; o IP fica só como hash em memória)
        if not LIMITADOR_IP.tentar(f"demo:{ip}", IP_MAX):
            raise ErroDeNegocio(429, "muitas_ativacoes", "Muitas ativações do Demo por aqui. Tente de novo mais tarde ou escolha um plano.")
        # 6) marca + Demo numa transação: o UNIQUE da marca decide a corrida e o "mesmo e-mail"
        termina = agora + DEMO_DURACAO
        try:
            with acesso_plugin.transacao(banco) as con:
                con.execute(
                    "INSERT INTO demo_marcas (chave, criada_em, guardar_ate) VALUES (?, ?, ?)",
                    (_marca(email), agora, agora + DEMO_MARCA_GUARDA),
                )
                con.execute("INSERT INTO demos (usuario_id, ativado_em, termina_em) VALUES (?, ?, ?)", (usuario_id, agora, termina))
        except sqlite3.IntegrityError:
            raise _indisponivel() from None
    # 7) histórico (sem e-mail, sem IP)
    registrar(banco, ator, usuario_id, "ativou_demo", {"termina_em": termina})
    return _dados({"ativado_em": agora, "termina_em": termina}), True


# ---------- rotinas ----------
def _avisar(banco: Banco, usuario_id: str, tipo: str, assunto: str, texto: str) -> None:
    acesso_plugin._avisar(banco, usuario_id, tipo, assunto, texto)


def _tem_plano_pago_com_acesso(banco: Banco, usuario_id: str, agora: float) -> bool:
    a = banco.um("SELECT status_acesso, acesso_ate FROM assinaturas WHERE usuario_id = ?", usuario_id)
    return bool(a) and tem_acesso(a, datetime.fromtimestamp(agora).date())


def encerrar_vencidos(banco: Banco, agora: float | None = None) -> dict:
    """Rotina (de hora em hora). Para cada Demo aberto: conta excluída -> `conta_excluida`; plano pago com acesso ->
    `assinou` (sem e-mail); prazo vencido -> `prazo`, conexões do Demo desfeitas (`fim_do_demo`) e e-mail "Seu Demo terminou".
    O `UPDATE ... WHERE encerrado_em IS NULL` decide quem encerra: rodando duas vezes (ou em dois processos), o efeito e o
    e-mail saem uma vez só. O acesso do plugin já parou na hora do vencimento (conferência a cada pergunta), sem esta rotina."""
    agora = time.time() if agora is None else agora
    abertos = banco.todos(
        "SELECT d.usuario_id, d.termina_em, u.id AS conta FROM demos d LEFT JOIN usuarios u ON u.id = d.usuario_id WHERE d.encerrado_em IS NULL"
    )
    feito = {"encerrados": 0, "assinou": 0, "conta_excluida": 0}
    for d in abertos:
        uid = d["usuario_id"]
        if d["conta"] is None:
            motivo = "conta_excluida"
        elif _tem_plano_pago_com_acesso(banco, uid, agora):
            motivo = "assinou"
        elif d["termina_em"] <= agora:
            motivo = "prazo"
        else:
            continue
        if not banco.executar("UPDATE demos SET encerrado_em = ?, motivo_fim = ? WHERE usuario_id = ? AND encerrado_em IS NULL", agora, motivo, uid):
            continue  # outro processo encerrou primeiro
        registrar(banco, Ator.sistema("demo"), uid, "demo_encerrado", {"motivo": motivo})
        if motivo == "prazo":
            acesso_plugin.revogar_tudo(banco, uid, "fim_do_demo", agora)
            _avisar(
                banco, uid, "demo_fim", "Seu Demo da Órbita terminou",
                f"Olá,\n\nSeu Demo da Órbita terminou em {_brasilia(d['termina_em'])}. O acesso ao plugin foi encerrado e a sua conta "
                "continua ativa.\nQuando quiser continuar, escolha um plano em orbitafiscal.com.br/planos.\n\nEquipe Órbita\n",
            )
            feito["encerrados"] += 1
        elif motivo == "assinou":
            feito["assinou"] += 1
        else:
            acesso_plugin.revogar_tudo(banco, uid, "conta_excluida", agora)
            feito["conta_excluida"] += 1
    return feito


def avisar_vespera(banco: Banco, agora: float | None = None) -> dict:
    """Rotina (de hora em hora): Demo vigente que termina nas próximas 24 h e ainda não foi avisado -> e-mail "termina amanhã".
    Idempotente (`avisado_vespera`). Não avisa com o Demo desligado, nem quem já tem plano pago com acesso."""
    agora = time.time() if agora is None else agora
    if not get_settings().demo_habilitado:
        return {"avisados": 0}
    candidatos = banco.todos(
        "SELECT usuario_id, termina_em FROM demos WHERE encerrado_em IS NULL AND avisado_vespera = 0 AND termina_em > ? AND termina_em <= ?",
        agora, agora + AVISO_VESPERA,
    )
    n = 0
    for d in candidatos:
        uid = d["usuario_id"]
        if _tem_plano_pago_com_acesso(banco, uid, agora):
            continue
        if not banco.executar("UPDATE demos SET avisado_vespera = 1 WHERE usuario_id = ? AND avisado_vespera = 0", uid):
            continue
        quando = datetime.fromtimestamp(d["termina_em"], tz=acesso_plugin.FUSO_BRASILIA).strftime("%d/%m/%Y às %H:%M")
        _avisar(
            banco, uid, "demo_vespera", "Seu Demo da Órbita termina amanhã",
            f"Olá,\n\nSeu Demo da Órbita termina em {quando} (horário de Brasília). Depois disso o acesso ao plugin é encerrado e a sua "
            "conta continua ativa.\nPara continuar usando, escolha um plano em orbitafiscal.com.br/planos.\n\nEquipe Órbita\n",
        )
        n += 1
    return {"avisados": n}


def limpar_marcas(banco: Banco, agora: float | None = None) -> int:
    """Limpeza (DN-11): apaga as marcas cuja guarda (24 meses) venceu. Devolve quantas. Idempotente."""
    agora = time.time() if agora is None else agora
    return banco.executar("DELETE FROM demo_marcas WHERE guardar_ate < ?", agora)


def limpar_demos(banco: Banco, agora: float | None = None) -> int:
    """Limpeza (ARES-QA-040, LGPD art. 15/16): apaga a linha de `demos` de CONTA EXCLUÍDA, já encerrada, com a mesma guarda das
    marcas (24 meses depois do encerramento). Nunca apaga Demo aberto (a rotina `encerrar_vencidos` fecha antes) nem o de conta
    que ainda existe (é o histórico dela). Devolve quantas. Idempotente."""
    agora = time.time() if agora is None else agora
    return banco.executar(
        "DELETE FROM demos WHERE encerrado_em IS NOT NULL AND encerrado_em < ? AND usuario_id NOT IN (SELECT id FROM usuarios)",
        agora - DEMO_MARCA_GUARDA,
    )
