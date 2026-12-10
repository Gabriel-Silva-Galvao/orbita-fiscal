"""Confirmação por ação da equipe (PLAN-014 C6, D-15; seções 5 C6, 6, 7 e 8 do plano). Sem FastAPI: as rotas só validam a entrada e chamam
estas funções, que levantam `ErroDeNegocio`.

Toda ação com `Regra.reauth = True` (documento inteiro, encerrar sessões, decisão de reembolso e as futuras) leva no corpo
`confirmacao: {senha, codigo}`, conferida AQUI, na hora, sem janela: não existe mais "vale 5 minutos" (`reauth_ate` não é lido por nada) e
o código do app é de uso único (`registrar_passo`, UPDATE atômico). Ordem nas rotas: `exige` (sessão, área, papel, `ADMIN_IPS`) -> sem
`confirmacao`: 403 `reautenticar` -> validação barata da ação (motivo, chave de idempotência, formato) -> limite da ação (só olha, não gasta)
-> `confirmar` -> serviço, com o corpo SEM `confirmacao` (D-E: a senha e o código nunca entram no hash da chave de idempotência, na tabela
`equipe_idempotencia`, na auditoria nem no log). Validar antes de confirmar evita gastar o código de quem só errou o motivo; o que falha
DEPOIS da confirmação (404, 409 `ja_decidido`...) gasta o código (D15-8, documentado).

`confirmar` reaproveita as TRÊS FASES da reautenticação (`identidade_equipe.reautenticar`) e tudo o que elas guardam: (1) reserva curta com o
limite por IP (429) e o limite por conta+área+rede, a linha do teto e a linha PROVISÓRIA (ARES-SEC-048); (2) scrypt, TOTP e comparações FORA de
transação, sempre calculados; (3) finalização numa transação: reconfere o fator trancado (SEC-047), grava o passo TOTP (atômico) e fecha a
linha provisória com um comando, em todo caminho. O orçamento do segundo fator (SEC-047) é o da área da SESSÃO. Diferenças para a reautenticação:
sucesso NÃO troca o token e NÃO grava `reauth_ate`; a resposta de falha é 403 `confirmacao_recusada` (não 401: a tela não deve achar que a
sessão caiu), com um texto só para senha errada, código errado e código fora de formato.

Q-04 (decisão do dono): com a senha CERTA e um código igual a um passo já gasto na janela (duas ações em menos de 30 s, ou a corrida entre duas
ações com o mesmo código), a resposta é 409 `codigo_repetido` e a tentativa NÃO conta no orçamento do segundo fator (o mesmo trabalho de CPU é
feito; só a contagem não é gravada). Não ajuda um atacante: o código repetido já foi gasto e só é reconhecido com a senha certa. Com senha errada
um código repetido é o mesmo 403 de qualquer outro erro. Rede ou fator trancados: 403, sem dizer o motivo.

Logs: só nomes de evento; nunca senha, código, token nem hash de token.
"""
from __future__ import annotations

import logging
import time

from app.config import get_settings
from app.db import Banco, transacao
from app.equipe import limites
from app.servicos import identidade_equipe as ide
from app.servicos import negativas, rede, totp
from app.servicos.base import Ator, ErroDeNegocio

log = logging.getLogger("orbita.equipe.confirmacao")

MSG_RECUSADA = "Senha ou código incorretos."
MSG_REPETIDO = "Este código já foi usado. Espere o próximo código do app."
MSG_PEDIR = "Confirme sua senha e o código do app para continuar."


def _recusada() -> ErroDeNegocio:
    return ErroDeNegocio(403, "confirmacao_recusada", MSG_RECUSADA)


def _repetido() -> ErroDeNegocio:
    return ErroDeNegocio(409, "codigo_repetido", MSG_REPETIDO)


def exigir(banco: Banco, ator: Ator, acao: str, confirmacao: object, *, ip: str | None, alvo_id: object = None) -> None:
    """Sem `confirmacao` no corpo: 403 `reautenticar` (o mesmo de antes da D-15), auditado como o 403 de `exige_auditado`. Quem já mandou a
    confirmação segue para a validação barata e para `confirmar`."""
    if confirmacao is not None:
        return
    negativas.auditar_negativa(banco, equipe_id=ator.id, papel=ator.papel, acao="acesso_negado", motivo=f"{acao}:reautenticar",
                               alvo_id=alvo_id, ip=ip)
    raise ErroDeNegocio(403, "reautenticar", MSG_PEDIR)


def limite_da_acao(banco: Banco, ator: Ator, acao: str, ip: str | None, agora: float | None = None) -> None:
    """Olha (sem gastar) se a pessoa ainda tem folga no limite da ação: acima do teto, 429 `limite_excedido` ANTES de gastar o código do app.
    Quem gasta o uso é o serviço da ação (como antes). Ação sem limite (encerrar sessões, QA-098): não faz nada."""
    regra = limites.LIMITES.get(acao)
    if regra is None:
        return
    maximo, janela = regra
    agora = time.time() if agora is None else agora
    usados = banco.um("SELECT COUNT(*) AS n FROM equipe_uso WHERE equipe_id = ? AND acao = ? AND quando > ?", ator.id or "", acao, agora - janela)["n"]
    if usados >= maximo:
        negativas.auditar_negativa(banco, equipe_id=ator.id, papel=ator.papel, acao="limite_excedido", motivo=acao, ip=ip)
        raise ErroDeNegocio(429, "limite_excedido", "Muitos pedidos em pouco tempo. Espere um pouco e tente de novo.")


def _codigo_ja_gasto(banco: Banco, equipe_id: str, codigo: str, agora: float) -> bool:
    """Q-04: o código bate com um passo já gasto da janela? Sempre faz o mesmo trabalho (membro sem fator usa valores fictícios)."""
    fator = banco.um("SELECT sal, ultimo_passo FROM equipe_fator WHERE equipe_id = ?", equipe_id)
    eid, sal, ultimo = (equipe_id, fator["sal"], fator["ultimo_passo"]) if fator else (ide._ID_FICTICIO, ide._SAL_FICTICIO, 0)
    segredo = totp.derivar_segredo(get_settings().equipe_chave_totp, eid, sal)
    gasto = totp.passo_ja_gasto(segredo, codigo, agora, ultimo)
    return bool(fator) and gasto


def confirmar(banco: Banco, token: str, senha: str, codigo: str, ip: str | None, aparelho: str | None, agora: float | None = None) -> None:
    """Confere senha + código do app da pessoa DONA DA SESSÃO (`token`, o cookie da área do pedido) e gasta o código. Devolve None; nada na
    sessão muda. Erros: 401 `sem_sessao_equipe`; 403 `confirmacao_recusada`; 409 `codigo_repetido` (Q-04); 429 `muitas_tentativas`
    (limite por IP); 503 `login_indisponivel` (sem chave TOTP)."""
    if not isinstance(token, str) or not token:
        raise ide._sem_sessao()
    if not isinstance(senha, str) or not isinstance(codigo, str):
        raise ErroDeNegocio(422, "entrada_invalida", "Informe a senha e o código do app.")
    ide._exigir_fora_de_transacao(banco)
    ide._chave_totp_ok()
    agora = time.time() if agora is None else agora
    lim = ide._limites()
    h = ide.hash_token(token)
    atual = banco.um(ide._SQL_SESSAO, h)
    if not ide._sessao_viva(atual, agora):
        raise ide._sem_sessao()
    membro = {"id": atual["id"], "nome": atual["nome"], "papel": atual["papel"], "senha_hash": atual["senha_hash"]}
    area = atual["area"]  # a área vem da LINHA da sessão, nunca do chamador
    base = f"conta:{membro['id']}:{area}"
    chave_teto = ide._sha(base)
    reserva = ide._reservar(banco, chave_conta=ide._chave_da_rede(base, rede.rede_de_origem(ip)), ip=ip, agora=agora, lim=lim,
                            chave_teto=chave_teto, chave_fator=ide._chave_do_fator(chave_teto))
    senha_ok, passo = ide._verificar_credenciais(banco, membro=membro, senha=senha, codigo=codigo, recuperacao=None, agora=agora)
    ja_gasto = _codigo_ja_gasto(banco, membro["id"], codigo, agora)  # sempre calculado, com a senha certa ou não

    sem_sessao = False
    repetido = False
    ok = False
    with transacao(banco) as con:
        linha = con.execute(ide._SQL_SESSAO, (h,)).fetchone()
        s = dict(linha) if linha else None
        viva = ide._sessao_viva(s, agora)
        # `tentou`: o código chegou a ser aceito para consumo (reconferência do fator trancado, SEC-047, dentro da transação).
        tentou = bool(viva and senha_ok and passo is not None and not reserva.conta_bloqueada
                      and not ide._bloqueada(con, reserva.chave_fator, agora))
        consumiu = bool(tentou and totp.registrar_passo(con, membro["id"], passo))
        if not viva:
            sem_sessao = True
            ide._fechar_provisoria(con, reserva, None)  # ARES-SEC-048: uma linha mudada também quando a sessão morreu
        elif consumiu:
            ide._limpar_tentativas_da_conta(con, reserva)
            ok = True
        else:
            # Código repetido (já gasto na janela, ou gasto agora por outra ação: corrida) com a senha certa e sem rede/fator trancados: 409 e
            # NÃO conta no orçamento do fator (Q-04). Senha errada, código errado ou fora de formato: conta só com a senha certa (SEC-047).
            repetido = bool(senha_ok and not reserva.conta_bloqueada and ((passo is None and ja_gasto) or (tentou and not consumiu)))
            ide._registrar_falha(con, reserva, membro, ip, aparelho, agora, lim, area, bool(senha_ok and passo is None and not ja_gasto))
    if sem_sessao:
        raise ide._sem_sessao()
    if ok:
        return
    if repetido:
        log.info("confirmação da equipe: código repetido")
        raise _repetido()
    log.info("confirmação da equipe recusada")
    raise _recusada()
