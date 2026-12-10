"""Identidade da equipe: senha, login (senha + app autenticador ou código de recuperação), reautenticação e logout
(PLAN-010, F1-T4; RF-12 a RF-15, RF-17, RF-21; RNF-01 a RNF-04). Sem FastAPI: as rotas (F1-T6) só validam a entrada e chamam
estas funções, que levantam `ErroDeNegocio`.

Login em TRÊS fases (padrão ARES-SEC-022, RNF-01: nenhum scrypt dentro de `BEGIN IMMEDIATE`):

1. Reserva curta (uma transação): confere o limite por IP e o bloqueio/limite da conta NA REDE DE ORIGEM e GRAVA a tentativa.
   Gravar antes de verificar faz o limite valer também entre processos e pedidos simultâneos (no máximo `equipe_limite_conta`
   tentativas por conta+área+rede e `equipe_limite_ip` por IP na janela, mesmo que todas estejam "em voo"). Também grava uma linha
   PROVISÓRIA (`_CHAVE_PROVISORIA`, ARES-SEC-048) que nenhuma busca lê: ela existe só para a fase 3 de todo pedido mudar uma linha.
2. Fora de qualquer transação: scrypt (contra o hash real ou contra `SENHA_FICTICIA`), TOTP e hash do código de
   recuperação, SEMPRE calculados (mesmo com senha errada ou e-mail inexistente). O CPU das fases 1 e 2 é parecido entre os
   caminhos; o que separava a senha certa da errada era a escrita da fase 3, que agora é a mesma (item 3).
3. Finalização curta (uma transação): sucesso = reconfere que o fator da conta+área não foi trancado entre a fase 1 e agora
   (ARES-SEC-047), consome o passo TOTP ou o código (UPDATE atômico + rowcount), apaga as tentativas da conta NA REDE e a
   provisória, cria a sessão (token novo, ip, aparelho) e grava a auditoria na MESMA transação. Falha = se esta foi a que chegou
   ao limite, bloqueia a conta NAQUELA REDE, audita `bloqueou_conta` e enfileira o aviso aos Admins (DN-10); e, se a senha estava
   certa e o segundo fator foi recusado, a provisória vira a linha do orçamento do fator (abaixo) e, ao chegar a
   `equipe_limite_fator`, tranca a conta+área.
   ARES-SEC-048: abaixo dos limites, TODO 401 (e-mail inexistente, senha errada, código errado, rede ou fator trancado, corrida
   perdida, sessão morta na reautenticação) muda EXATAMENTE uma linha na fase 3 (a provisória, convertida ou apagada) e faz um
   COMMIT com escrita; só a tentativa que faz cair um limite (bloqueio da rede, teto, bloqueio do fator) escreve mais. A
   contagem do fator também roda em toda falha de membro real, mesmo quando a tentativa não conta.

Respostas: e-mail inexistente, senha errada, código errado, conta bloqueada pelo limite da conta e corrida perdida pelo
passo/código dão TODOS o mesmo 401 `credenciais_invalidas` (nada revela se o e-mail existe nem se a conta está bloqueada).
Só o limite por IP responde diferente (429 `muitas_tentativas`, sem dizer o tempo, DN-09).

Bloqueio por conta + área + REDE de origem (ARES-SEC-046, decisão do dono de 03/12/2026): antes a chave só dependia da conta e
da área, e qualquer anônimo que soubesse o e-mail de um membro o mantinha fora (5 erros a cada 15 min). Agora a chave é
`sha(conta:<id>:<área>)/sha(rede:<rede>)`, com a rede de `rede.rede_de_origem` (/24 IPv4, /64 IPv6, IPv4 mapeado = IPv4). O
prefixo de 64 hex é a conta+área (o `desbloquear` apaga por ele); nada em claro. Um TETO por conta+área somando as redes
(`equipe_alerta_conta`, 20) só AVISA os Admins (um e-mail por janela) e NUNCA bloqueia (mesmo desenho da ARES-SEC-020 do
cliente, `auth.py`). Cada bloqueio é auditado; o e-mail de bloqueio sai no máximo uma vez por conta+área por janela, para K
redes trancadas não gerarem K e-mails. `ADMIN_IPS` não isenta ninguém do bloqueio. Sem migração: as linhas do teto usam
`tipo='ip'` (a `CHECK` só aceita 'conta'/'ip') com a chave de 64 hex da conta+área, que não colide com `sha(ip:<ip>)`; o
marcador do aviso do teto é uma linha de `equipe_bloqueios` com essa mesma chave de 64 hex (nenhuma busca de bloqueio a lê).

Orçamento do segundo fator (ARES-SEC-047, decisão do dono de 04/12/2026): depois da SEC-046, quem SABE a senha de um membro
tinha 5 chutes de TOTP por rede (/24, /64) e por janela: 5 x N redes. Por isso há um contador por conta+área SOMANDO TODAS AS
REDES, com a chave `sha(conta:<id>:<área>)/sha("fator")` (`tipo='conta'`, sem migração; o prefixo de 64 hex a deixa ao alcance
do `desbloquear`, que não muda). Só conta a tentativa com a senha CERTA e o segundo fator RECUSADO: TOTP errado ou fora de
formato, código de recuperação errado ou fora de formato, passo repetido ou corrida perdida; na reautenticação, o TOTP errado
(na área da sessão). Senha errada e e-mail inexistente NUNCA o tocam (o anônimo continua sem trancar ninguém: SEC-046), e a
senha certa com o código certo vindo de uma rede já bloqueada também não (o código nem chega a ser aceito). Ao chegar a
`equipe_limite_fator` (10) na janela (a linha do contador nasce como a provisória da fase 1 e só vira a do fator na fase 3, quando
a tentativa conta: ARES-SEC-048), a conta+área fica trancada em TODAS as redes por `equipe_bloqueio_s` (linha em
`equipe_bloqueios` com a mesma chave e `avisado_em` NULL, para ficar fora da deduplicação do e-mail por rede), o contador zera,
audita `bloqueou_conta_fator` e enfileira UM e-mail `equipe_bloqueio_fator` só aos Admins. A resposta é o mesmo 401. A fase 1
trata o fator trancado como a rede trancada; a fase 3 RECONFERE dentro da transação, para as tentativas em voo de muitas redes
não passarem do limite. Um acerto NÃO zera este contador (D-R9): as linhas vencem com a janela.

Decisões registradas (ver relatório da F1-T4):
- Na área `admin`, o IP fora de `ADMIN_IPS` (403 `ip_recusado`) e o papel diferente de Admin (403 `papel`) são conferidos
  ANTES da senha e não contam tentativa. O 403 `papel` diz que o e-mail existe e não é Admin; só chega a quem já está em
  `ADMIN_IPS` (obrigatório em produção). `ip_recusado` não depende do e-mail.
- E-mail inexistente também é contado e bloqueado (chave `email:<e-mail normalizado>`), com a mesma regra, mas esse bloqueio
  não gera auditoria nem e-mail (nenhuma conta real foi bloqueada e quem digita e-mails aleatórios não pode encher a auditoria
  de 5 anos nem a caixa dos Admins).
- Os avisos aos Admins entram na fila `emails_saida` DENTRO da transação da finalização (não se perdem se o processo cair
  entre a auditoria e o aviso); quem envia é a rotina `emails` (a cada minuto).
- Auditoria sem motivo digitado (D-05), com `equipe_id`, `ip` e `aparelho`; nunca o e-mail digitado.

Logs: só nomes de evento; nunca e-mail, senha, código, token, segredo ou URI otpauth.
"""
from __future__ import annotations

import hashlib
import logging
import re
import secrets
import sqlite3
import time
import unicodedata
from dataclasses import dataclass

from app import correio
from app.auth import SENHA_FICTICIA, confere_senha
from app.config import get_settings
from app.db import Banco, transacao
from app.equipe import limites
from app.equipe.sessao import AREAS, MAXIMO_SEGUNDOS, OCIOSA_SEGUNDOS, REAUTH_SEGUNDOS, _sha as hash_token
from app.servicos import registro, rede, senhas_vazadas, totp
from app.servicos.base import ErroDeNegocio

log = logging.getLogger("orbita.equipe.identidade")

SENHA_MIN = 12
SENHA_MAX = 128
EMAIL_MAX = 254
_CONTROLE = re.compile(r"[\x00-\x1f\x7f]")
_ID_FICTICIO = "equipe-inexistente"  # só para igualar o trabalho do TOTP quando o e-mail não existe
_SAL_FICTICIO = "sal-ficticio-0000000000"


# --------------------------------------------------------------------------------------------------------------------
# Senha nova (RF-21, DN-06)
# --------------------------------------------------------------------------------------------------------------------

def _dobrar(texto: str) -> str:
    """Minúsculas e sem acentos, para comparar 'contém o nome' sem diferenciar `José`/`jose`."""
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).casefold()


def validar_senha_nova(senha: str, email: str, nome: str) -> None:
    """Recusa (422, sem repetir a senha) a senha que: tem menos de 12 ou mais de 128 caracteres; contém o e-mail inteiro, a
    parte local do e-mail (4 caracteres ou mais, para não recusar qualquer senha com 'a1') ou o nome (o nome inteiro ou
    cada palavra de 3 letras ou mais), sem diferenciar maiúsculas nem acentos; ou está na lista de senhas vazadas."""
    if not isinstance(senha, str):
        raise ErroDeNegocio(422, "senha_invalida", "Senha inválida.")
    if len(senha) < SENHA_MIN:
        raise ErroDeNegocio(422, "senha_curta", f"A senha precisa ter de {SENHA_MIN} a {SENHA_MAX} caracteres.")
    if len(senha) > SENHA_MAX:
        raise ErroDeNegocio(422, "senha_longa", f"A senha precisa ter de {SENHA_MIN} a {SENHA_MAX} caracteres.")
    s = _dobrar(senha)
    e = _dobrar((email or "").strip())
    local = e.split("@", 1)[0]
    n = _dobrar(" ".join((nome or "").split()))
    alvos = []
    if e:
        alvos.append(e)
    if len(local) >= 4:
        alvos.append(local)
    if n:
        alvos.append(n)
        alvos.extend(p for p in n.split() if len(p) >= 3)
    if any(a in s for a in alvos):
        raise ErroDeNegocio(422, "senha_com_dados_pessoais", "A senha não pode conter o seu e-mail nem o seu nome.")
    if senhas_vazadas.e_comum(senha):
        raise ErroDeNegocio(422, "senha_comum", "Essa senha é muito comum ou já apareceu em vazamentos. Escolha outra.")


# --------------------------------------------------------------------------------------------------------------------
# Resultados
# --------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ResultadoLogin:
    """O que a rota devolve (e o cookie leva `token`). `codigos_restantes` só vem quando se entrou com código de recuperação."""
    equipe_id: str
    nome: str
    papel: str
    area: str
    token: str
    criada_em: float
    expira_em: float  # criada_em + 8 h
    ociosa_ate: float  # agora + 30 min
    codigos_restantes: int | None = None


@dataclass(frozen=True)
class ResultadoReautenticacao:
    token: str  # token NOVO (o antigo foi apagado)
    reauth_ate: float
    criada_em: float  # igual ao da sessão antiga: a reautenticação não estende as 8 h
    expira_em: float
    ociosa_ate: float


def _credenciais_invalidas() -> ErroDeNegocio:
    return ErroDeNegocio(401, "credenciais_invalidas", "Não deu para entrar com esses dados. Confira e tente de novo.")


def _muitas_tentativas() -> ErroDeNegocio:
    return ErroDeNegocio(429, "muitas_tentativas", "Muitas tentativas. Tente de novo mais tarde.")


def _sem_sessao() -> ErroDeNegocio:
    return ErroDeNegocio(401, "sem_sessao_equipe", "Entre na área da equipe.")


# --------------------------------------------------------------------------------------------------------------------
# Auxiliares
# --------------------------------------------------------------------------------------------------------------------

def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _limpo(valor: object, maximo: int) -> str | None:
    """ip/aparelho vão para a auditoria, cujo hash separa campos por \\x1f: tira controles e limita o tamanho."""
    if valor is None:
        return None
    return _CONTROLE.sub("", str(valor))[:maximo] or None


def _email_normalizado(email: object) -> str:
    return str(email if isinstance(email, str) else "").strip().lower()[:EMAIL_MAX]


def _chave_da_rede(base: str, origem: str) -> str:
    """ARES-SEC-046: chave do bloqueio = `sha(<base>)/sha(rede:<rede>)`. O prefixo de 64 hex é só a conta+área (ou o e-mail
    inexistente+área); quem destrava apaga por ele sem saber as redes. Nada em claro."""
    return f"{_sha(base)}/{_sha('rede:' + origem)}"


@dataclass(frozen=True)
class _Limites:
    conta: int
    ip: int
    janela: int
    bloqueio: int
    alerta: int  # teto por conta+área somando as redes: só avisa, nunca bloqueia (ARES-SEC-046)
    fator: int  # senha certa + segundo fator recusado, por conta+área somando as redes: ao chegar, tranca a conta+área (ARES-SEC-047)


def _limites() -> _Limites:
    s = get_settings()
    return _Limites(s.equipe_limite_conta, s.equipe_limite_ip, s.equipe_janela_s, s.equipe_bloqueio_s, s.equipe_alerta_conta,
                    s.equipe_limite_fator)


def _chave_do_fator(chave_teto: str | None) -> str | None:
    """ARES-SEC-047: chave do orçamento do segundo fator = `sha(conta:<id>:<área>)/sha("fator")` (129 caracteres, como as chaves por
    rede; não colide com elas nem com o teto de 64 hex). Só existe para membro real. O prefixo de 64 hex é o do `desbloquear`."""
    return f"{chave_teto}/{_sha('fator')}" if chave_teto else None


# ARES-SEC-048: nenhuma busca lê esta chave (`_contar` e `_bloqueada` usam chave exata; ela não tem o sufixo `/sha("fator")` nem o
# prefixo de nenhuma conta, então o `desbloquear` também não a toca). Existe só para a fase 3 de todo pedido mudar uma linha.
_CHAVE_PROVISORIA = _sha("provisoria:login-equipe")


def _exigir_fora_de_transacao(banco: Banco) -> None:
    # Sob a trava do banco (como `registro._recusar_transacao_aberta`): uma transação aberta por OUTRA thread do mesmo
    # processo não pode virar um RuntimeError aqui; a trava faz o pedido esperar. Só a transação da própria thread conta.
    with banco.trava:
        aberta = banco.con.in_transaction
    if aberta:
        raise RuntimeError("login da equipe não pode rodar dentro de uma transação aberta (RNF-01: scrypt fora do BEGIN).")


def _contar(con, chave: str, tipo: str, agora: float, janela: int) -> int:
    return con.execute(
        "SELECT COUNT(*) FROM equipe_tentativas WHERE chave_hash = ? AND tipo = ? AND quando > ?", (chave, tipo, agora - janela)
    ).fetchone()[0]


def _bloqueada(con, chave: str, agora: float) -> bool:
    return con.execute("SELECT 1 FROM equipe_bloqueios WHERE chave_hash = ? AND ate > ?", (chave, agora)).fetchone() is not None


@dataclass
class _Reserva:
    chave_conta: str  # `sha(conta:<id>:<área>)/sha(rede:<rede>)` (ou `email:...` se o e-mail não existe): o bloqueio da rede
    chave_ip: str
    conta_bloqueada: bool  # a conta NESTA REDE (ou o fator da conta+área, ou o e-mail inexistente) já está no limite: não pode dar certo
    chave_teto: str | None = None  # `sha(conta:<id>:<área>)`, só para membro real: o teto que soma as redes (só avisa)
    id_teto: int | None = None  # linha do teto gravada por esta tentativa (desfeita no acerto)
    chave_fator: str | None = None  # `sha(conta:<id>:<área>)/sha("fator")`, só para membro real: o orçamento do segundo fator (SEC-047)
    id_provisoria: int | None = None  # linha provisória gravada por esta tentativa (SEC-048): a fase 3 a fecha, uma linha em todo caminho


def _reservar(banco: Banco, *, chave_conta: str, ip: str | None, agora: float, lim: _Limites, chave_teto: str | None = None,
              chave_fator: str | None = None) -> _Reserva:
    """Fase 1. Levanta 429 se o IP estourou o limite (sem gravar nada). Senão grava a tentativa do IP e, se a conta ainda tem
    folga NESTA REDE, a da conta+rede. Conta+rede já bloqueada ou já no limite: não grava (não empurra o desbloqueio) e a
    tentativa vai falhar. Com `chave_teto` (membro real), grava também a linha do teto da conta+área, que NUNCA recusa. Com
    `chave_fator` (membro real), a conta+área trancada pelo orçamento do segundo fator (ARES-SEC-047) conta como bloqueada em
    qualquer rede: a tentativa não grava a linha da rede e vai falhar. Aqui não se conta o fator: a senha ainda não foi conferida.
    Em todo pedido que não deu 429, grava também UMA linha provisória (`_CHAVE_PROVISORIA`, `tipo='conta'`, ARES-SEC-048), qualquer
    que seja o estado de bloqueio: a fase 3 a converte na linha do fator ou a apaga, para mudar uma linha em todo caminho."""
    chave_ip = _sha("ip:" + (_limpo(ip, 64) or "?"))
    id_teto = None
    id_provisoria = None
    with transacao(banco) as con:
        if _bloqueada(con, chave_ip, agora) or _contar(con, chave_ip, "ip", agora, lim.janela) >= lim.ip:
            estourou_ip = True
            conta_bloqueada = True
        else:
            estourou_ip = False
            conta_bloqueada = (
                _bloqueada(con, chave_conta, agora) or _contar(con, chave_conta, "conta", agora, lim.janela) >= lim.conta
                or (chave_fator is not None and _bloqueada(con, chave_fator, agora))
            )
            con.execute("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?, 'ip', ?)", (chave_ip, agora))
            if not conta_bloqueada:
                con.execute("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?, 'conta', ?)", (chave_conta, agora))
            if chave_teto:
                # `tipo='ip'` só porque a `CHECK` não aceita outro (sem migração); a chave de 64 hex não colide com a do IP.
                id_teto = con.execute(
                    "INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?, 'ip', ?)", (chave_teto, agora)
                ).lastrowid
            # ARES-SEC-048: a linha provisória; nenhuma contagem a lê. A fase 3 a fecha (UPDATE para o fator ou DELETE).
            id_provisoria = con.execute(
                "INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?, 'conta', ?)", (_CHAVE_PROVISORIA, agora)
            ).lastrowid
            # `conta_bloqueada` por limite (sem linha em equipe_bloqueios) é a corrida de tentativas em voo: quem fecha a
            # 5ª falha cria o bloqueio na fase 3.
    if estourou_ip:
        log.warning("login da equipe: limite por IP atingido")
        raise _muitas_tentativas()
    return _Reserva(chave_conta, chave_ip, conta_bloqueada, chave_teto, id_teto, chave_fator, id_provisoria)


def _enfileirar_email(con, destino: str, assunto: str, texto: str, tipo: str, agora: float) -> None:
    """Põe o aviso na fila `emails_saida` na transação aberta (mesmas colunas de `emails.enviar_agora`); a rotina `emails` envia."""
    msg = correio.texto_simples(destino, assunto, texto)
    con.execute(
        "INSERT INTO emails_saida (tipo, destino, assunto, mensagem, situacao, tentativas, proxima_tentativa, criado_em)"
        " VALUES (?,?,?,?, 'pendente', 0, ?, ?)",
        (tipo, destino, assunto, msg.as_bytes(), agora, agora),
    )


def _avisar_admins(con, assunto: str, texto: str, tipo: str, agora: float) -> None:
    for r in con.execute("SELECT email FROM equipe WHERE papel = 'admin' AND removido_em IS NULL ORDER BY id").fetchall():
        _enfileirar_email(con, r[0], assunto, texto, tipo, agora)


def _auditar(con, membro: dict | None, acao: str, ip: str | None, aparelho: str | None, *, area: str | None = None) -> None:
    """`area` (só em `bloqueou_conta`) vai em alvo_tipo/alvo_id: o bloqueio vale por área e a auditoria diz qual."""
    registro.auditar_em(
        con, equipe_id=membro["id"] if membro else None, papel=membro["papel"] if membro else None, acao=acao,
        alvo_tipo=("area" if area else "equipe") if membro else None, alvo_id=(area or membro["id"]) if membro else None, motivo=None,
        ip=_limpo(ip, 64), aparelho=_limpo(aparelho, 120),
    )


def _fechar_provisoria(con, reserva: _Reserva, chave_se_conta: str | None) -> None:
    """ARES-SEC-048: fecha a linha provisória da fase 1 com UM comando, em todo caminho da fase 3. Com `chave_se_conta` (a tentativa
    conta no orçamento do fator) a linha vira a do fator (`UPDATE ... WHERE id = ?`); sem ela, é apagada (`DELETE ... WHERE id = ?`).
    Sempre muda exatamente uma linha, para a escrita (e o COMMIT) da fase 3 não depender da senha nem do estado de bloqueio."""
    if reserva.id_provisoria is None:
        return
    if chave_se_conta is None:
        con.execute("DELETE FROM equipe_tentativas WHERE id = ?", (reserva.id_provisoria,))
    else:
        con.execute("UPDATE equipe_tentativas SET chave_hash = ? WHERE id = ?", (chave_se_conta, reserva.id_provisoria))


def _contar_fator(con, chave_fator: str, agora: float, janela: int) -> int:
    """ARES-SEC-047: quantas tentativas do orçamento do segundo fator a conta+área tem na janela. Roda em toda falha de membro real
    (ARES-SEC-048), contando ou não a tentativa, para a escrita da fase 3 não depender da senha; ainda há leituras só do caminho
    da senha certa (ARES-QA-087)."""
    return _contar(con, chave_fator, "conta", agora, janela)


def _registrar_falha(con, reserva: _Reserva, membro: dict | None, ip, aparelho, agora: float, lim: _Limites, area: str,
                     fator_recusado: bool = False) -> None:
    """Fase 3, caminho de falha. (1) Se a conta chegou ao limite NESTA REDE na janela, bloqueia a rede (uma vez só), zera a
    contagem dela e, para conta REAL, audita `bloqueou_conta` (a cada bloqueio) e avisa os Admins (no máximo um e-mail de
    bloqueio por conta+área por janela). (2) Se as falhas da conta+área somando as redes chegaram ao teto, avisa os Admins
    (um e-mail por janela) e audita `alertou_tentativas`; NÃO bloqueia. (3) ARES-SEC-047: com `fator_recusado` (membro real, senha
    CERTA e segundo fator recusado) e o fator ainda não trancado, grava uma linha do orçamento do fator; ao chegar a
    `lim.fator`, tranca a conta+área em TODAS as redes por `lim.bloqueio` (`avisado_em` NULL), zera o contador, audita
    `bloqueou_conta_fator` e avisa só os Admins (um e-mail por bloqueio). Senha errada e e-mail inexistente nunca passam por (3).
    (4) ARES-SEC-048: em TODO caminho fecha a linha provisória da fase 1 com um só comando (vira a linha do fator quando a
    tentativa conta em (3); senão é apagada) e, para membro real, roda a contagem do fator mesmo quando a tentativa não conta:
    abaixo dos limites, a fase 3 muda exatamente uma linha em qualquer falha."""
    n = _contar(con, reserva.chave_conta, "conta", agora, lim.janela)
    if n >= lim.conta and not _bloqueada(con, reserva.chave_conta, agora):
        avisado_em = None
        avisar = False
        if membro:
            # Já houve e-mail de bloqueio desta conta+área na janela (de qualquer rede)? Então esta linha herda o instante dele
            # (a linha de outra rede pode vencer e ser limpa antes da janela acabar) e nenhum e-mail novo sai.
            avisado_em = con.execute(
                "SELECT MAX(avisado_em) FROM equipe_bloqueios WHERE substr(chave_hash, 1, 65) = ? AND avisado_em > ?",
                (reserva.chave_conta[:64] + "/", agora - lim.janela),
            ).fetchone()[0]
            avisar = avisado_em is None
            if avisar:
                avisado_em = agora
        con.execute(
            "INSERT OR REPLACE INTO equipe_bloqueios (chave_hash, ate, avisado_em) VALUES (?, ?, ?)",
            (reserva.chave_conta, agora + lim.bloqueio, avisado_em),
        )
        con.execute("DELETE FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'", (reserva.chave_conta,))
        if membro:
            _auditar(con, membro, "bloqueou_conta", ip, aparelho, area=area)
            if avisar:
                _avisar_admins(
                    con, "Conta da equipe bloqueada · Órbita",
                    f"A conta de {membro['nome']} ({membro['papel']}) foi bloqueada na área {area}, para uma rede de origem, por "
                    f"{lim.bloqueio // 60} minutos depois de {lim.conta} tentativas de entrada sem sucesso.\n\nEntradas vindas de "
                    "outras redes não foram bloqueadas. Se não foi essa pessoa, avise-a e confira a auditoria.\n\nEquipe Órbita\n",
                    "equipe_bloqueio", agora,
                )
            log.warning("conta da equipe bloqueada por tentativas")
    if membro and reserva.chave_teto and not _bloqueada(con, reserva.chave_teto, agora):
        if _contar(con, reserva.chave_teto, "ip", agora, lim.janela) >= lim.alerta:
            # Marcador do aviso desta janela (nunca lido como bloqueio de rede: a chave de 64 hex não é a de nenhuma rede).
            con.execute(
                "INSERT OR REPLACE INTO equipe_bloqueios (chave_hash, ate, avisado_em) VALUES (?, ?, ?)",
                (reserva.chave_teto, agora + lim.janela, agora),
            )
            _auditar(con, membro, "alertou_tentativas", ip, aparelho, area=area)
            _avisar_admins(
                con, "Muitas tentativas de entrada numa conta da equipe · Órbita",
                f"A conta de {membro['nome']} ({membro['papel']}) teve {lim.alerta} ou mais tentativas de entrada sem sucesso na área "
                f"{area} em {lim.janela // 60} minutos, somando várias redes de origem.\n\nA conta não foi bloqueada por este aviso. "
                "Se não foi essa pessoa, avise-a e confira a auditoria.\n\nEquipe Órbita\n",
                "equipe_alerta", agora,
            )
            log.warning("conta da equipe com muitas tentativas de entrada")
    contar = bool(membro and fator_recusado and reserva.chave_fator and not _bloqueada(con, reserva.chave_fator, agora))
    _fechar_provisoria(con, reserva, reserva.chave_fator if contar else None)
    if membro and reserva.chave_fator:
        no_limite = _contar_fator(con, reserva.chave_fator, agora, lim.janela) >= lim.fator
        if contar and no_limite:
            con.execute(
                "INSERT OR REPLACE INTO equipe_bloqueios (chave_hash, ate, avisado_em) VALUES (?, ?, NULL)",
                (reserva.chave_fator, agora + lim.bloqueio),
            )
            con.execute("DELETE FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'", (reserva.chave_fator,))
            _auditar(con, membro, "bloqueou_conta_fator", ip, aparelho, area=area)
            _avisar_admins(
                con, "Conta da equipe bloqueada por código errado · Órbita",
                f"A conta de {membro['nome']} ({membro['papel']}) foi bloqueada na área {area}, em todas as redes de origem, depois de "
                "várias entradas com a senha certa e o código do app (ou de recuperação) errado.\n\nIsso indica que a senha desta "
                "pessoa provavelmente é conhecida por outra pessoa. Fale com ela e confira a auditoria.\n\nEquipe Órbita\n",
                "equipe_bloqueio_fator", agora,
            )
            log.warning("conta da equipe bloqueada por segundo fator recusado")


def _limpar_tentativas_da_conta(con, reserva: _Reserva) -> None:
    """Acerto: zera a contagem da rede, desfaz a reserva do teto desta tentativa (como `falhas_por_email.desfazer`) e apaga a linha
    provisória da fase 1 (ARES-SEC-048). NÃO apaga o orçamento do segundo fator (ARES-SEC-047, D-R9): quem acerta no meio não
    devolve chutes a quem tem a senha; as linhas vencem com a janela."""
    con.execute("DELETE FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'", (reserva.chave_conta,))
    if reserva.id_teto is not None:
        con.execute("DELETE FROM equipe_tentativas WHERE id = ?", (reserva.id_teto,))
    _fechar_provisoria(con, reserva, None)


def inserir_sessao(con, *, equipe_id: str, area: str, token: str, agora: float, ip: str | None, aparelho: str | None,
                   criada_em: float | None = None, reauth_ate: float | None = None, login_id: str | None = None) -> None:
    """Cria a linha de `equipe_sessoes` na transação aberta de `con`, com o mesmo hash de token de `equipe.sessao`. Só o hash
    do token vai ao banco. `criada_em` diferente de `agora` serve à reautenticação e à troca de área (mantêm as 8 h). `login_id`
    (PLAN-014 C8, D-12) liga as sessões de um mesmo login: o login cria um novo; a reautenticação e o resgate copiam o da origem."""
    if not con.in_transaction:
        raise RuntimeError("inserir_sessao exige transação aberta.")
    if area not in AREAS:
        raise ValueError("área inválida")
    con.execute(
        "INSERT INTO equipe_sessoes (token_hash, equipe_id, area, criada_em, ultimo_uso, ip, aparelho, reauth_ate, login_id)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (hash_token(token), equipe_id, area, criada_em if criada_em is not None else agora, agora, _limpo(ip, 64),
         _limpo(aparelho, 120), reauth_ate, login_id),
    )


def _chave_totp_ok() -> str:
    chave = get_settings().equipe_chave_totp
    if len(chave) < totp.TAMANHO_MIN_CHAVE:
        # Configuração (problemas_da_equipe cobre produção). Antes de gravar qualquer tentativa.
        raise ErroDeNegocio(503, "login_indisponivel", "O login da equipe ainda não está configurado.")
    return chave


def _verificar_credenciais(banco: Banco, *, membro: dict | None, senha: object, codigo: str | None, recuperacao: str | None,
                           agora: float) -> tuple[bool, int | None]:
    """Fase 2 (fora de transação). Devolve (senha_ok, passo_totp). Calcula tudo sempre, com o membro real ou com valores
    fictícios, e sem consumir nada. `passo_totp` é o passo aceito (ainda NÃO gravado) ou None; para código de recuperação
    devolve (senha_ok, 0) quando o formato é válido e None se não for. Quem decide é a fase 3."""
    texto = senha if isinstance(senha, str) else ""
    bateu = confere_senha(texto[:SENHA_MAX], (membro or {}).get("senha_hash") or SENHA_FICTICIA)  # SEMPRE roda o scrypt
    senha_ok = bool(bateu) and membro is not None and bool(membro.get("senha_hash")) and isinstance(senha, str) and len(senha) <= SENHA_MAX
    passo: int | None = None
    if codigo is not None:
        fator = banco.um("SELECT sal, ultimo_passo FROM equipe_fator WHERE equipe_id = ?", membro["id"]) if membro else None
        chave = get_settings().equipe_chave_totp
        eid, sal, ultimo = (membro["id"], fator["sal"], fator["ultimo_passo"]) if fator else (_ID_FICTICIO, _SAL_FICTICIO, 0)
        achado = totp.verificar(totp.derivar_segredo(chave, eid, sal), codigo, agora, ultimo)
        passo = achado if fator else None
    else:
        try:
            totp.hash_codigo_recuperacao(recuperacao or "")
            passo = 0
        except ValueError:
            totp.hash_codigo_recuperacao("AAAAAAAAAAAAAAAA")  # igual trabalho
            passo = None
    return senha_ok, passo


# --------------------------------------------------------------------------------------------------------------------
# Login
# --------------------------------------------------------------------------------------------------------------------

def entrar(banco: Banco, *, email: str, senha: str, codigo: str | None = None, recuperacao: str | None = None, area: str,
           ip: str | None, aparelho: str | None, agora: float | None = None) -> ResultadoLogin:
    """Login em uma requisição (DN-04). Exatamente um entre `codigo` (TOTP de 6 dígitos) e `recuperacao`.

    Erros: 422 `entrada_invalida`; 403 `ip_recusado` / `papel` (só na área `admin`, antes da senha, sem contar tentativa);
    429 `muitas_tentativas` (limite por IP); 401 `credenciais_invalidas` (todo o resto); 503 `login_indisponivel` (sem chave TOTP).
    """
    if area not in AREAS:
        raise ErroDeNegocio(422, "entrada_invalida", "Área inválida.")
    if (codigo is None) == (recuperacao is None):
        raise ErroDeNegocio(422, "entrada_invalida", "Informe o código do app ou um código de recuperação.")
    _exigir_fora_de_transacao(banco)
    s = get_settings()
    if codigo is not None:
        _chave_totp_ok()
    agora = time.time() if agora is None else agora
    lim = _limites()

    # Portões da área `admin` (D-01, D-07): antes de olhar a senha e sem contar tentativa.
    if area == "admin" and not rede.ip_permitido(ip, s.admin_ips):
        log.warning("login da equipe: IP fora de ADMIN_IPS")
        raise ErroDeNegocio(403, "ip_recusado", "Este endereço não pode entrar na administração.")
    norm = _email_normalizado(email)
    membro = banco.um(
        "SELECT id, nome, papel, senha_hash FROM equipe WHERE lower(email) = ? AND removido_em IS NULL", norm
    ) if norm else None
    if area == "admin" and membro and membro["papel"] != "admin":
        raise ErroDeNegocio(403, "papel", "A administração é só para o papel Admin.")

    # O bloqueio vale POR ÁREA (C01/R6): errar pelo `suporte.` não pode trancar o Admin no `admin.`. O limite por IP segue global.
    # E POR REDE DE ORIGEM (ARES-SEC-046): erros de outra rede nunca trancam o membro. O teto da conta+área (soma das redes) só avisa.
    # ARES-SEC-047: com a senha certa, o segundo fator tem um orçamento por conta+área SOMANDO as redes (`chave_fator`).
    base = f"conta:{membro['id']}:{area}" if membro else f"email:{norm}:{area}"
    chave_teto = _sha(base) if membro else None
    reserva = _reservar(banco, chave_conta=_chave_da_rede(base, rede.rede_de_origem(ip)), ip=ip, agora=agora, lim=lim,
                        chave_teto=chave_teto, chave_fator=_chave_do_fator(chave_teto))
    senha_ok, passo = _verificar_credenciais(banco, membro=membro, senha=senha, codigo=codigo, recuperacao=recuperacao, agora=agora)

    resultado: ResultadoLogin | None = None
    with transacao(banco) as con:
        vivo = None
        if membro and senha_ok and passo is not None and not reserva.conta_bloqueada:
            vivo = con.execute("SELECT id, nome, papel FROM equipe WHERE id = ? AND removido_em IS NULL", (membro["id"],)).fetchone()
            if vivo and _bloqueada(con, reserva.chave_fator, agora):
                vivo = None  # reconferência (SEC-047): o fator foi trancado depois da fase 1 (tentativas em voo de outras redes)
        consumiu = False
        restantes: int | None = None
        if vivo:
            if codigo is not None:
                consumiu = totp.registrar_passo(con, membro["id"], passo)
            else:
                consumiu = totp.queimar_codigo(con, membro["id"], recuperacao, agora)
        if consumiu:
            _limpar_tentativas_da_conta(con, reserva)
            token = secrets.token_urlsafe(32)
            inserir_sessao(con, equipe_id=membro["id"], area=area, token=token, agora=agora, ip=ip, aparelho=aparelho,
                           login_id=secrets.token_urlsafe(16))  # PLAN-014 C8 (D-12): um login = um `login_id`
            _auditar(con, membro, "entrou", ip, aparelho)
            if recuperacao is not None:
                restantes = con.execute(
                    "SELECT COUNT(*) FROM equipe_recuperacao WHERE equipe_id = ? AND usado_em IS NULL", (membro["id"],)
                ).fetchone()[0]
                _auditar(con, membro, "usou_recuperacao", ip, aparelho)
                _avisar_admins(
                    con, "Código de recuperação usado · Órbita",
                    f"{membro['nome']} ({membro['papel']}) entrou com um código de recuperação. Restam {restantes}.\n\n"
                    "Se não foi essa pessoa, remova o acesso dela e confira a auditoria.\n\nEquipe Órbita\n",
                    "equipe_recuperacao", agora,
                )
            resultado = ResultadoLogin(
                equipe_id=membro["id"], nome=membro["nome"], papel=membro["papel"], area=area, token=token, criada_em=agora,
                expira_em=agora + MAXIMO_SEGUNDOS, ociosa_ate=agora + OCIOSA_SEGUNDOS, codigos_restantes=restantes,
            )
        else:
            # Segundo fator RECUSADO (SEC-047): senha certa e (código fora de formato ou errado, ou o consumo falhou: código de
            # recuperação errado, passo repetido, corrida perdida). Senha errada e e-mail inexistente nunca contam.
            fator_recusado = bool(membro and senha_ok and (passo is None or vivo))
            _registrar_falha(con, reserva, membro, ip, aparelho, agora, lim, area, fator_recusado)
    # Fora do `with`: a falha precisa CONFIRMAR o bloqueio e a auditoria antes de levantar o erro.
    if resultado is None:
        raise _credenciais_invalidas()
    return resultado


# --------------------------------------------------------------------------------------------------------------------
# Reautenticação (RF-14)
# --------------------------------------------------------------------------------------------------------------------

_SQL_SESSAO = (
    "SELECT s.token_hash, s.area, s.criada_em, s.ultimo_uso, s.login_id, e.id, e.nome, e.papel, e.senha_hash, e.removido_em"
    " FROM equipe_sessoes s JOIN equipe e ON e.id = s.equipe_id WHERE s.token_hash = ?"
)


def _sessao_viva(s: dict | None, agora: float) -> bool:
    return bool(s) and not s["removido_em"] and agora - s["ultimo_uso"] <= OCIOSA_SEGUNDOS and agora - s["criada_em"] <= MAXIMO_SEGUNDOS


def reautenticar(banco: Banco, *, token: str, senha: str, codigo: str, ip: str | None, aparelho: str | None,
                 agora: float | None = None) -> ResultadoReautenticacao:
    """Senha + código do app de novo, para ações sensíveis. Mesmas três fases e mesmos limites do login, inclusive o orçamento do
    segundo fator (ARES-SEC-047): TOTP errado, fora de formato ou repetido, com a senha certa, conta na área da SESSÃO. Sucesso, numa só
    transação: sessão NOVA com o mesmo `criada_em` (as 8 h não se estendem), `reauth_ate = agora + 300`, a antiga apagada e a
    auditoria `reautenticou`. Erros: 401 `sem_sessao_equipe` (token desconhecido/vencido); 401 `credenciais_invalidas`; 429."""
    if not isinstance(token, str) or not token:
        raise _sem_sessao()
    if not isinstance(codigo, str):
        raise ErroDeNegocio(422, "entrada_invalida", "Informe o código do app.")
    _exigir_fora_de_transacao(banco)
    _chave_totp_ok()
    agora = time.time() if agora is None else agora
    lim = _limites()
    antigo_hash = hash_token(token)
    atual = banco.um(_SQL_SESSAO, antigo_hash)
    if not _sessao_viva(atual, agora):
        raise _sem_sessao()
    membro = {"id": atual["id"], "nome": atual["nome"], "papel": atual["papel"], "senha_hash": atual["senha_hash"]}
    # A área vem da LINHA da sessão, nunca do chamador: tentativas e bloqueio valem para a área em que a sessão vive.
    base = f"conta:{membro['id']}:{atual['area']}"
    chave_teto = _sha(base)
    reserva = _reservar(banco, chave_conta=_chave_da_rede(base, rede.rede_de_origem(ip)), ip=ip, agora=agora, lim=lim,
                        chave_teto=chave_teto, chave_fator=_chave_do_fator(chave_teto))
    senha_ok, passo = _verificar_credenciais(banco, membro=membro, senha=senha, codigo=codigo, recuperacao=None, agora=agora)

    resultado: ResultadoReautenticacao | None = None
    sem_sessao = False
    with transacao(banco) as con:
        linha = con.execute(_SQL_SESSAO, (antigo_hash,)).fetchone()
        s = dict(linha) if linha else None
        # `tentou`: o código chegou a ser aceito para consumo (reconferência do fator trancado, SEC-047, dentro da transação).
        tentou = bool(_sessao_viva(s, agora) and senha_ok and passo is not None and not reserva.conta_bloqueada
                      and not _bloqueada(con, reserva.chave_fator, agora))
        consumiu = tentou and totp.registrar_passo(con, membro["id"], passo)
        if not _sessao_viva(s, agora):
            sem_sessao = True
            _fechar_provisoria(con, reserva, None)  # ARES-SEC-048: a mesma escrita da fase 3 (uma linha) também quando a sessão morreu
        elif consumiu:
            _limpar_tentativas_da_conta(con, reserva)
            novo = secrets.token_urlsafe(32)
            ate = agora + REAUTH_SEGUNDOS
            con.execute("DELETE FROM equipe_sessoes WHERE token_hash = ?", (antigo_hash,))
            inserir_sessao(con, equipe_id=membro["id"], area=s["area"], token=novo, agora=agora, ip=ip, aparelho=aparelho,
                           criada_em=s["criada_em"], reauth_ate=ate, login_id=s["login_id"])
            _auditar(con, membro, "reautenticou", ip, aparelho)
            resultado = ResultadoReautenticacao(
                token=novo, reauth_ate=ate, criada_em=s["criada_em"], expira_em=s["criada_em"] + MAXIMO_SEGUNDOS,
                ociosa_ate=agora + OCIOSA_SEGUNDOS,
            )
        else:
            # TOTP recusado com a senha certa (fora de formato, errado, passo repetido ou corrida perdida) conta no fator da
            # ÁREA DA SESSÃO (SEC-047); senha errada nunca conta.
            _registrar_falha(con, reserva, membro, ip, aparelho, agora, lim, atual["area"],
                             bool(senha_ok and (passo is None or tentou)))
    if sem_sessao:
        raise _sem_sessao()
    if resultado is None:
        raise _credenciais_invalidas()
    return resultado


# --------------------------------------------------------------------------------------------------------------------
# Operações do servidor, usadas só pelo CLI `python -m app.equipe.comando` (F1-T5, RF-11, DN-05)
# --------------------------------------------------------------------------------------------------------------------
# Quem chama já fez o scrypt, o sal, o segredo e a confirmação do código FORA da transação (RNF-01). Aqui só entra a escrita,
# numa transação, auditada com `papel="servidor"` e sem motivo digitado (D-05). Nada aqui registra em log.

def existe_admin_ativo(banco: Banco) -> bool:
    return banco.um("SELECT 1 AS x FROM equipe WHERE papel = 'admin' AND removido_em IS NULL LIMIT 1") is not None


def membro_ativo_por_email(banco: Banco, email: str) -> dict | None:
    """Só `id` e `papel` do membro ativo com este e-mail (sem diferenciar maiúsculas), ou None."""
    norm = _email_normalizado(email)
    return banco.um("SELECT id, papel FROM equipe WHERE lower(email) = ? AND removido_em IS NULL", norm) if norm else None


def _auditar_servidor(con, acao: str, equipe_id: str) -> None:
    registro.auditar_em(con, equipe_id=None, papel="servidor", acao=acao, alvo_tipo="equipe", alvo_id=equipe_id, motivo=None,
                        ip=None, aparelho=None)


def _gravar_codigos(con, equipe_id: str, codigos_hash: list[str], agora: float) -> None:
    con.executemany(
        "INSERT INTO equipe_recuperacao (equipe_id, codigo_hash, criado_em) VALUES (?,?,?)",
        [(equipe_id, h, agora) for h in codigos_hash],
    )


def criar_primeiro_admin(banco: Banco, *, equipe_id: str, email: str, nome: str, senha_hash: str, sal: str, passo: int,
                         codigos_hash: list[str], agora: float) -> None:
    """Cria o primeiro Admin, o fator (`passo` = passo do código de confirmação, já gasto), os códigos de recuperação e a
    auditoria `criou_primeiro_admin`, numa só transação. A regra "só um primeiro Admin" é conferida DENTRO dela (409
    `admin_ja_existe`); e-mail já cadastrado dá 409 `email_ja_cadastrado`. Erro = nada gravado."""
    _exigir_fora_de_transacao(banco)
    try:
        with transacao(banco) as con:
            if con.execute("SELECT 1 FROM equipe WHERE papel = 'admin' AND removido_em IS NULL LIMIT 1").fetchone():
                raise ErroDeNegocio(409, "admin_ja_existe", "Já existe um Admin ativo.")
            con.execute("INSERT INTO equipe (id, nome, email, papel, senha_hash) VALUES (?,?,?,'admin',?)",
                        (equipe_id, nome, _email_normalizado(email), senha_hash))
            con.execute("INSERT INTO equipe_fator (equipe_id, versao, sal, ultimo_passo, ativado_em) VALUES (?, 1, ?, ?, ?)",
                        (equipe_id, sal, passo, agora))
            _gravar_codigos(con, equipe_id, codigos_hash, agora)
            _auditar_servidor(con, "criou_primeiro_admin", equipe_id)
    except sqlite3.IntegrityError:
        raise ErroDeNegocio(409, "email_ja_cadastrado", "Esse e-mail já está cadastrado.") from None


def resetar_fator(banco: Banco, *, equipe_id: str, sal: str, passo: int, codigos_hash: list[str], agora: float) -> None:
    """Operação privilegiada DO SERVIDOR (quem roda tem acesso à máquina; não pede a senha). Numa só transação: confere que
    o membro ainda está ativo, troca o fator (novo `sal` invalida o segredo velho; `ultimo_passo` = `passo`, o do código de
    confirmação já gasto), apaga os códigos de recuperação velhos e grava os novos, apaga TODAS as sessões do membro e
    audita `resetou_fator`. 404 `membro_inexistente` se não houver membro ativo."""
    _exigir_fora_de_transacao(banco)
    with transacao(banco) as con:
        if con.execute("SELECT 1 FROM equipe WHERE id = ? AND removido_em IS NULL", (equipe_id,)).fetchone() is None:
            raise ErroDeNegocio(404, "membro_inexistente", "Membro não encontrado.")
        con.execute("DELETE FROM equipe_fator WHERE equipe_id = ?", (equipe_id,))
        con.execute("INSERT INTO equipe_fator (equipe_id, versao, sal, ultimo_passo, ativado_em) VALUES (?, 1, ?, ?, ?)",
                    (equipe_id, sal, passo, agora))
        con.execute("DELETE FROM equipe_recuperacao WHERE equipe_id = ?", (equipe_id,))
        _gravar_codigos(con, equipe_id, codigos_hash, agora)
        con.execute("DELETE FROM equipe_sessoes WHERE equipe_id = ?", (equipe_id,))
        _auditar_servidor(con, "resetou_fator", equipe_id)


def desbloquear_conta(banco: Banco, *, equipe_id: str) -> None:
    """Saída de emergência do bloqueio de login (ARES-QA-070), só para o servidor. Numa só transação: confere que o membro
    está ativo (404 `membro_inexistente`), apaga de `equipe_bloqueios` e de `equipe_tentativas` TODA linha cujo prefixo de 64 hex
    (`substr(chave_hash, 1, 64)`) é `sha(conta:<id>:<área>)` de qualquer área, qualquer que seja o `tipo`: as chaves por rede
    (`.../sha(rede:...)`), as linhas do teto (`tipo='ip'`, chave só de 64 hex) e o marcador do aviso do teto (ARES-SEC-046), e
    audita `desbloqueou_conta` (`papel="servidor"`, sem motivo, D-05). Apaga também o bloqueio e o contador do segundo fator
    (`sha(conta:<id>:<área>)/sha("fator")`, ARES-SEC-047: o prefixo de 64 hex é o mesmo); não troca o app autenticador
    (`equipe_fator`), os códigos de recuperação nem as sessões. Não toca as linhas por IP (`sha(ip:...)`), a linha provisória do
    login (ARES-SEC-048) nem as de outro membro ou de e-mail inexistente (outro prefixo). Quem bloqueou
    pode bloquear de novo: isto não corrige a causa, só destrava. O instante vem do banco (como em toda auditoria)."""
    _exigir_fora_de_transacao(banco)
    prefixos = [(_sha(f"conta:{equipe_id}:{area}"),) for area in AREAS]  # uma por área ("suporte" e "admin")
    with transacao(banco) as con:
        if con.execute("SELECT 1 FROM equipe WHERE id = ? AND removido_em IS NULL", (equipe_id,)).fetchone() is None:
            raise ErroDeNegocio(404, "membro_inexistente", "Membro não encontrado.")
        con.executemany("DELETE FROM equipe_bloqueios WHERE substr(chave_hash, 1, 64) = ?", prefixos)
        con.executemany("DELETE FROM equipe_tentativas WHERE substr(chave_hash, 1, 64) = ?", prefixos)
        _auditar_servidor(con, "desbloqueou_conta", equipe_id)


# --------------------------------------------------------------------------------------------------------------------
# Logout (RF-15)
# --------------------------------------------------------------------------------------------------------------------

def sair(banco: Banco, token: str | None, *, area: str | None = None, ip: str | None = None, aparelho: str | None = None,
         agora: float | None = None) -> bool:
    """Apaga a sessão e audita `saiu` na mesma transação. Idempotente: token ausente, desconhecido ou vencido não audita (o
    vencido é só apagado). Com `area`, uma sessão de OUTRA área não é tocada (o token de uma área não derruba a da outra).
    Apaga também as sessões do mesmo `login_id` MESMO QUANDO a clicada já estava ociosa (ARES-SEC-051). Devolve True se encerrou
    alguma sessão viva (a clicada ou a irmã)."""
    if not isinstance(token, str) or not token:
        return False
    agora = time.time() if agora is None else agora
    h = hash_token(token)
    previa = banco.um(_SQL_SESSAO, h)
    if previa is None or (area is not None and previa["area"] != area):
        return False
    with transacao(banco) as con:
        linha = con.execute(_SQL_SESSAO, (h,)).fetchone()
        if linha is None:
            return False
        s = dict(linha)
        con.execute("DELETE FROM equipe_sessoes WHERE token_hash = ?", (h,))
        encerrou_viva = _sessao_viva(s, agora)
        if encerrou_viva:
            _auditar(con, {"id": s["id"], "papel": s["papel"]}, "saiu", ip, aparelho)
        # PLAN-014 C8 (Q-06, D-12): as outras sessões do MESMO login (a da outra área) caem na mesma transação, uma linha `saiu` por sessão
        # viva. Só da mesma pessoa e do mesmo `login_id`; logins feitos separadamente têm outro `login_id` e seguem independentes; sessão
        # antiga (`login_id` NULL) só encerra a própria.
        # PLAN-015 C1 (ARES-SEC-051): este bloco roda SEMPRE que a linha clicada existir com `login_id`, também quando ela já passou dos 30 min
        # sem uso (viva ou não): a aba parada é justamente a que a próxima pessoa usa para "Sair" e a outra área não pode ficar de pé. `saiu`
        # na auditoria só para sessão viva. A linha ociosa não é mais apagada pela leitura nem pela limpeza antes das 8 h (Q-01 a), para
        # que o `login_id` ainda esteja aqui; `_sessao_viva` continua a porta de acesso (ociosa segue 401).
        if s["login_id"]:
            irmas = [dict(r) for r in con.execute(_SQL_SESSAO.replace("WHERE s.token_hash = ?", "WHERE s.login_id = ? AND s.equipe_id = ?"),
                                                   (s["login_id"], s["id"])).fetchall()]
            for o in irmas:
                con.execute("DELETE FROM equipe_sessoes WHERE token_hash = ?", (o["token_hash"],))
                if _sessao_viva(o, agora):
                    _auditar(con, {"id": o["id"], "papel": o["papel"]}, "saiu", ip, aparelho)
                    encerrou_viva = True
    return encerrou_viva


# --------------------------------------------------------------------------------------------------------------------
# Troca de área (PLAN-014 C8, D-12, D-A): um login, duas áreas, pelo bilhete de uso único
# --------------------------------------------------------------------------------------------------------------------

BILHETE_TTL_S = 60
_ROTA_DA_PAGINA = "/equipe/entrar/area"  # a página da área de destino que resgata o bilhete (o bilhete vai no fragmento, D-B)


def _troca_recusada() -> ErroDeNegocio:
    """Texto único para toda falha do pedido por papel e do resgate: nada diz se o bilhete não existe, venceu, foi usado, veio de outra rede
    ou se a pessoa perdeu o papel ou a conta."""
    return ErroDeNegocio(403, "troca_recusada", "Não deu para abrir esta área. Entre de novo.")


def _ip_recusado() -> ErroDeNegocio:
    log.warning("troca de área: IP fora de ADMIN_IPS")
    return ErroDeNegocio(403, "ip_recusado", "Este endereço não pode entrar na administração.")


def _rede_do_bilhete(ip: str | None) -> str:
    """A rede de origem só como hash (`sha(rede:<rede>)`, como as chaves de bloqueio): o IP e a rede nunca vão em claro para o banco."""
    return _sha("rede:" + rede.rede_de_origem(ip))


def pedir_troca(banco: Banco, sessao: dict, destino: object, ip: str | None, agora: float | None = None) -> dict:
    """Pede o bilhete para abrir a OUTRA área com o mesmo login. `sessao` é a linha lida pela dependência `exige("trocar_area")`
    (a área vem dela, nunca do corpo). Regras: destino em AREAS e diferente da área atual (422); destino `admin` só com o IP em
    `ADMIN_IPS` (403 `ip_recusado`) e papel Admin RELIDO do banco com a conta ativa (403 `troca_recusada`); sessão sem `login_id`
    (aberta antes da migração 14) não troca (falha fechada); 10 pedidos em 15 min por pessoa (429). Grava só o HASH do bilhete (32 bytes
    aleatórios), com TTL de 60 s, o `login_id`, o `criada_em` da sessão de origem, a rede de origem (hash) e a área de destino.
    Devolve `{bilhete, url}`; a `url` leva o bilhete no FRAGMENTO."""
    if destino not in AREAS:
        raise ErroDeNegocio(422, "entrada_invalida", "Área inválida.")
    if not isinstance(sessao, dict) or sessao.get("area") not in AREAS:
        raise _troca_recusada()
    if destino == sessao["area"]:
        raise ErroDeNegocio(422, "entrada_invalida", "Você já está nesta área.")
    s = get_settings()
    if destino == "admin" and not rede.ip_permitido(ip, s.admin_ips):
        raise _ip_recusado()
    login_id = sessao.get("login_id")
    if not login_id or not isinstance(login_id, str):
        raise _troca_recusada()
    agora = time.time() if agora is None else agora
    membro = banco.um("SELECT id, papel FROM equipe WHERE id = ? AND removido_em IS NULL", sessao["id"])
    if membro is None or (destino == "admin" and membro["papel"] != "admin"):
        raise _troca_recusada()
    limites.consumir(banco, membro["id"], "trocar_area", agora)  # só pedido válido gasta o limite; 429 genérico
    bilhete = secrets.token_urlsafe(32)
    with transacao(banco) as con:
        vivo = con.execute("SELECT papel FROM equipe WHERE id = ? AND removido_em IS NULL", (membro["id"],)).fetchone()
        origem = con.execute("SELECT criada_em FROM equipe_sessoes WHERE token_hash = ? AND equipe_id = ? AND login_id = ?",
                             (sessao["token_hash"], membro["id"], login_id)).fetchone()
        if vivo is None or origem is None or (destino == "admin" and vivo["papel"] != "admin"):
            raise _troca_recusada()  # relido na transação: removido, rebaixado ou desconectado entre a leitura e agora
        con.execute(
            "INSERT INTO equipe_trocas_area (bilhete_hash, equipe_id, area_destino, login_id, sessao_criada_em, rede, criado_em)"
            " VALUES (?,?,?,?,?,?,?)",
            (_sha(bilhete), membro["id"], destino, login_id, origem["criada_em"], _rede_do_bilhete(ip), agora),
        )
    base = (s.admin_url if destino == "admin" else s.suporte_url).rstrip("/")
    return {"bilhete": bilhete, "url": f"{base}{_ROTA_DA_PAGINA}#b={bilhete}"}


def resgatar(banco: Banco, *, bilhete: object, area: str, ip: str | None, aparelho: str | None,
             agora: float | None = None) -> ResultadoLogin:
    """Resgata o bilhete na página da área de destino (`area` vem do `Origin`, nunca do corpo) e cria a sessão dessa área.

    Ordem: área válida → (só `admin`) `ADMIN_IPS` ANTES de tudo, 403 `ip_recusado` (sem tocar o bilhete) → numa transação, UM `UPDATE`
    atômico `SET usado_em ... WHERE bilhete_hash = ? AND usado_em IS NULL AND criado_em >= agora-60 AND area_destino = ?` com `rowcount == 1`
    (o uso único vale entre threads e processos) → mesma rede de origem → pessoa ativa e papel RELIDOS (`admin` só com papel Admin) → ainda
    existe sessão VIVA do mesmo `login_id` e as 8 h do login não passaram → conta+área de destino sem bloqueio de rede nem de fator
    (SEC-046/047) → sessão nova, token novo, `criada_em` herdado (as 8 h não se estendem), mesmo `login_id`, auditoria `trocou_area`.
    Qualquer falha: 403 `troca_recusada`, texto único. Depois que o `UPDATE` pegou o bilhete, a falha de uma conferência o deixa GASTO (a
    transação confirma e só depois o erro sobe): quem viu o bilhete na rede errada não tem uma segunda tentativa."""
    if area not in AREAS:
        raise _troca_recusada()
    s = get_settings()
    if area == "admin" and not rede.ip_permitido(ip, s.admin_ips):
        raise _ip_recusado()
    if not isinstance(bilhete, str) or not 0 < len(bilhete) <= 64:
        raise _troca_recusada()
    agora = time.time() if agora is None else agora
    lim = _limites()
    # Limite por IP das FALHAS (mesma tabela, `tipo='ip'` e janela/limite do login, `_limites().ip`; chave própria `ip:troca:<ip>` para as falhas
    # do resgate não gastarem o orçamento do login). Conferido ANTES do `UPDATE`: IP bloqueado nunca toca nem gasta um bilhete.
    chave_ip = _sha("ip:troca:" + (_limpo(ip, 64) or "?"))
    if banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'ip' AND quando > ?",
                chave_ip, agora - lim.janela)["n"] >= lim.ip:
        log.warning("troca de área: limite por IP atingido")
        raise _muitas_tentativas()
    token = secrets.token_urlsafe(32)
    resultado: ResultadoLogin | None = None
    with transacao(banco) as con:
        h = _sha(bilhete)
        pegou = con.execute(
            "UPDATE equipe_trocas_area SET usado_em = ? WHERE bilhete_hash = ? AND usado_em IS NULL AND criado_em >= ? AND area_destino = ?",
            (agora, h, agora - BILHETE_TTL_S, area),
        ).rowcount == 1
        if pegou:
            t = con.execute("SELECT equipe_id, login_id, sessao_criada_em, rede FROM equipe_trocas_area WHERE bilhete_hash = ?", (h,)).fetchone()
            membro = con.execute("SELECT id, nome, papel FROM equipe WHERE id = ? AND removido_em IS NULL", (t["equipe_id"],)).fetchone()
            ok = (
                membro is not None
                and t["rede"] == _rede_do_bilhete(ip)
                and (area != "admin" or membro["papel"] == "admin")
                and 0 <= agora - t["sessao_criada_em"] <= MAXIMO_SEGUNDOS
                and con.execute(
                    "SELECT 1 FROM equipe_sessoes WHERE login_id = ? AND equipe_id = ? AND ultimo_uso >= ? AND criada_em >= ?",
                    (t["login_id"], t["equipe_id"], agora - OCIOSA_SEGUNDOS, agora - MAXIMO_SEGUNDOS),
                ).fetchone() is not None
            )
            if ok:
                base = f"conta:{membro['id']}:{area}"
                chave_conta = _chave_da_rede(base, rede.rede_de_origem(ip))
                chave_fator = _chave_do_fator(_sha(base))
                ok = not (_bloqueada(con, chave_conta, agora) or _contar(con, chave_conta, "conta", agora, lim.janela) >= lim.conta
                          or _bloqueada(con, chave_fator, agora))
            if ok:
                inserir_sessao(con, equipe_id=membro["id"], area=area, token=token, agora=agora, ip=ip, aparelho=aparelho,
                               criada_em=t["sessao_criada_em"], login_id=t["login_id"])
                _auditar(con, dict(membro), "trocou_area", ip, aparelho, area=area)
                resultado = ResultadoLogin(
                    equipe_id=membro["id"], nome=membro["nome"], papel=membro["papel"], area=area, token=token,
                    criada_em=t["sessao_criada_em"], expira_em=t["sessao_criada_em"] + MAXIMO_SEGUNDOS, ociosa_ate=agora + OCIOSA_SEGUNDOS,
                )
    if resultado is None:
        log.warning("troca de área recusada")
        with transacao(banco) as con:  # só a falha conta (o sucesso não grava nada)
            con.execute("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?, 'ip', ?)", (chave_ip, agora))
        raise _troca_recusada()
    return resultado
