"""Conta e login da Órbita (etapa 7a): e-mail e senha, sempre com código de 6 dígitos por e-mail.

Contrato usado pelo site (src/pages/entrar.astro e src/middleware.ts), com base em /auth:
  POST /auth/cadastro         {nome, email, senha, plano?} -> 202 código enviado | 409 e-mail já tem conta | 429 muitos_envios
  POST /auth/login            {email, senha}               -> 202 código enviado | 401 não confere | 429 (10 falhas por e-mail+IP)
  POST /auth/codigo           {codigo, manter?}            -> 200 sessão criada (cookie)
                                                              | 400 {tentativas_restantes} | 410 expirado | 429 sem tentativas
  POST /auth/codigo/reenviar  {}                           -> 202 | 429 espere 60 s | 410 sem desafio
  POST /auth/senha/esqueci    {email}                      -> 202 sempre (não revela se a conta existe)
  GET  /auth/sessao                                        -> 200 {id, email, nome} | 401
  PUT  /auth/conta            {nome}                       -> 200 | 422
  DELETE /auth/conta                                       -> 204 | 409 assinatura_ativa (cancele antes)
  POST /auth/sair                                          -> 204
  GET  /auth/sessoes                                       -> 200 [{id, aparelho, tipo, criada, ultimo_uso, atual, mesmo_aparelho}]
  POST /auth/sair-dos-outros                               -> 204 (encerra todas as sessões menos esta)
  DELETE /auth/sessoes/{id}                                -> 204 (sai daquele aparelho) | 404
  POST /auth/sair-de-todos                                 -> 204 (encerra todas, inclusive esta)
  POST /auth/senha/trocar     {atual, nova}                -> 202 código enviado ao e-mail | 401 senha atual errada
  POST /auth/email/trocar     {email, senha}               -> 202 código enviado ao e-mail NOVO | 401 senha atual errada | 409 em uso
  POST /auth/confirmar        {codigo}                     -> 200 troca feita (as outras sessões caem; troca de e-mail avisa o antigo)
  GET/PUT /auth/preferencias  {novidades, resumo_semanal}  -> preferências de e-mail (item 9)

Sessão (item 1 da rodada de testes, 25/11/2026): no máximo 30 dias a partir do login, sem renovar.
Com "manter conectado" (padrão), o cookie dura 30 dias; sem ele, o cookie some ao fechar o navegador e a
sessão no servidor vale 12 horas. Cada sessão guarda o aparelho (do User-Agent), quando foi criada e o último
uso; excluir a conta encerra todas.

Segurança: senha com scrypt (biblioteca padrão), código e tokens guardados só como SHA-256,
cookies HttpOnly. A conta só nasce depois do código confirmado. Só e-mail e senha: o login
pelo Google saiu em 25/11/2026. Envio do código: por SMTP (app/correio.py) quando SMTP_HOST está
definido; sem ele, vai para o log da API (e, em desenvolvimento, na resposta, se
AUTH_CODIGO_NA_RESPOSTA=true).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import sqlite3
import threading
import time
import uuid
from collections import deque
from email.utils import getaddresses
from typing import Callable

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.correio import avisar_troca_de_email, enviar_codigo
from app.erros import corpo_plano
from app.servicos import emails
from app.servicos import contas
from app.servicos.base import Ator, ErroDeNegocio

log = logging.getLogger("orbita.auth")

COOKIE_SESSAO = "orbita_sessao"
COOKIE_DESAFIO = "orbita_desafio"
CODIGO_VALIDADE = 10 * 60
CODIGO_TENTATIVAS = 5
REENVIO_ESPERA = 60
SESSAO_VALIDADE = 30 * 24 * 3600
SESSAO_CURTA = 12 * 3600  # sem "manter conectado"
ULTIMO_USO_PASSO = 60  # grava o último uso no máximo uma vez por minuto
LOGIN_JANELA, LOGIN_MAX_FALHAS = 15 * 60, 10
LOGIN_MAX_FALHAS_EMAIL = 50  # ARES-SEC-020: teto por e-mail (todos os IPs); só vale para IP que já falhou para ele
# PLAN-002 T3 (ARES-SEC-019 / ARES-SEC-028): envio de código a um endereço escolhido pelo cliente (cadastro, reenvio, troca
# de e-mail). Por (destino normalizado, IP) 3 e por IP 20, em 15 minutos; teto de 10 por hora por destino, que SÓ vale para
# um IP que já pediu aquele destino na janela do par (senão pedidos de terceiros trancariam a vítima fora do cadastro).
ENVIO_PAR_MAX, ENVIO_IP_MAX = 3, 20
ENVIO_DESTINO_MAX, ENVIO_DESTINO_JANELA = 10, 3600
SENHA_ATUAL_MAX_FALHAS = 5  # ARES-SEC-018: senha atual errada na troca de senha/e-mail, por conta, na mesma janela
# ARES-SEC-002 / ARES-SEC-032: códigos errados na mesma janela, somando todos os desafios de uma FINALIDADE, com política
# explícita por finalidade (PLAN-006 D1, FINAL-REVIEW-3 B1):
# - login, senha, email: teto ABSOLUTO por (finalidade, e-mail), de qualquer IP (CODIGO_TETO_ABSOLUTO). O desafio só nasce
#   com a senha ou a sessão, então um anônimo não o enche; o código é o 2FA, e trocar de IP não dá chutes novos.
# - cadastro: um anônimo cria desafio para o e-mail de OUTRA pessoa, então o teto absoluto trancaria a vítima (SEC-032).
#   Por (e-mail, IP) 10 (CODIGO_MAX_FALHAS_CONTA); teto por e-mail 50 (CODIGO_MAX_FALHAS_EMAIL) que só recusa um IP que já
#   errou para aquele e-mail (mesmo desenho do ARES-SEC-020).
CODIGO_TETO_ABSOLUTO = 10
FINALIDADES_COM_TETO_ABSOLUTO = frozenset({"login", "senha", "email"})
CODIGO_MAX_FALHAS_CONTA = 10
CODIGO_MAX_FALHAS_EMAIL = 50
# Segurança (26/11/2026): o regex antigo, r"^[^@\s]+@[^@\s]+\.[^@\s]+$", voltava atrás em tempo quadrático num domínio
# longo cheio de pontos (ReDoS) e, como o regex segura o GIL, travava a API inteira. Este não volta atrás: os pedaços do
# domínio não contêm ponto, e o ponto é literal entre eles. Além disso, o e-mail passa por limite de tamanho antes.
#
# PLAN-002 T2 (ARES-SEC-009): o regex da 26/11 aceitava `,` `<` `>` `"` `;` e encoded-word (`=?utf-8?q?...?=`), então um
# "e-mail" podia virar dois destinatários (o EmailMessage decodifica o encoded-word no cabeçalho To). Agora é lista
# positiva, só ASCII: parte local dot-atom (sem `=?`, até 64) e domínio com rótulos LDH (`xn--` vale; TLD de 2+ letras ou
# `xn--`). IDN em Unicode precisa vir em punycode (PR-03 do plano). O tamanho total (EMAIL_MAX) é conferido DENTRO do
# regex, antes de qualquer outra coisa, e `\Z` (não `$`) impede aceitar uma quebra de linha no fim.
EMAIL_MAX = 254
_ATEXT = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]"
_ROTULO = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
EMAIL_RE = re.compile(
    rf"^(?=[\s\S]{{1,{EMAIL_MAX}}}\Z)"  # tamanho total
    rf"(?=[^@]{{1,64}}@)(?![^@]{{0,64}}=\?)"  # parte local de até 64 caracteres, sem encoded-word
    rf"{_ATEXT}+(?:\.{_ATEXT}+)*@"
    rf"(?:{_ROTULO}\.)+(?:[A-Za-z]{{2,63}}|xn--[A-Za-z0-9-]{{1,59}})\Z"
)


def email_valido(texto: object) -> bool:
    """Um único endereço ASCII simples (regex acima) que o parser de e-mail da biblioteca padrão também lê como UM
    endereço, sem nome de exibição. É a validação das bordas (contato, cadastro, troca de e-mail) e do `correio.enviar`."""
    if not isinstance(texto, str) or not EMAIL_RE.match(texto):
        return False
    return getaddresses([texto]) == [("", texto)]


_GMAIL = ("gmail.com", "googlemail.com")


def normalizar_destino(email: str) -> str:
    """Chave de LIMITE para "a mesma caixa": minúsculas, sem `+etiqueta` e, no Gmail, sem pontos na parte local
    (googlemail.com = gmail.com). Nunca é o endereço a que se envia (PR-04): o e-mail gravado e o enviado são os digitados."""
    e = email.strip().lower()
    local, _, dominio = e.rpartition("@")
    if not local:
        return e
    dominio = "gmail.com" if dominio in _GMAIL else dominio
    base = local.split("+", 1)[0] or local  # "+x@dominio": sem nada antes do "+", mantém a parte local inteira
    if dominio == "gmail.com":
        base = base.replace(".", "") or base
    return f"{base}@{dominio}"


def ip_do_cliente(req: Request) -> str:
    """IP do cliente para os limites por IP (um lugar só: contato, cadastro, login, envio de código).

    Devolve `req.client.host`, que é o IP da conexão TCP. A API NÃO lê `X-Forwarded-For` por conta própria. Atrás de um
    proxy, o uvicorn só reescreve `client.host` com o cabeçalho quando o proxy está em `--forwarded-allow-ips` (padrão:
    127.0.0.1) e o `--proxy-headers` está ligado; configurar isso errado faz todo cliente parecer o mesmo IP (bloqueio
    coletivo) ou deixa um cliente escolher o próprio "IP" (limite contornável): ARES-SEC-030, ver docs/ciberseguranca.md
    §4.2. Sem cliente (teste ou socket Unix), devolve "?"."""
    return req.client.host if req.client else "?"


ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id          TEXT PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,
    nome        TEXT NOT NULL,
    senha_hash  TEXT NOT NULL,
    criado_em   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS desafios (
    token_hash   TEXT PRIMARY KEY,
    finalidade   TEXT NOT NULL,          -- cadastro | login | senha | email
    email        TEXT NOT NULL,
    nome         TEXT,
    senha_hash   TEXT,
    codigo_hash  TEXT NOT NULL,
    expira       REAL NOT NULL,
    tentativas   INTEGER NOT NULL,
    enviado_em   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessoes (
    token_hash  TEXT PRIMARY KEY,
    usuario_id  TEXT NOT NULL REFERENCES usuarios(id),
    expira      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS preferencias (
    usuario_id      TEXT PRIMARY KEY,
    novidades       INTEGER NOT NULL DEFAULT 1,
    resumo_semanal  INTEGER NOT NULL DEFAULT 1
);
"""

# Colunas da sessão acrescentadas no item 1 (bancos antigos ganham as colunas na migração 1, app/migracoes.py).
COLUNAS_SESSAO = {"id": "TEXT", "criada": "REAL", "ultimo_uso": "REAL", "aparelho": "TEXT", "manter": "INTEGER"}


def aparelho(user_agent: str) -> str:
    """Nome curto do aparelho, para a lista de sessões: navegador e sistema."""
    ua = user_agent or ""
    nav = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("FxiOS/", "Firefox"), ("CriOS/", "Chrome"),
                               ("Chrome/", "Chrome"),
                               ("Safari/", "Safari")) if k in ua), "Navegador")
    so = next((n for k, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                              ("Mac OS", "macOS"), ("Linux", "Linux")) if k in ua), "")
    return f"{nav} no {so}" if so else nav


def tipo_aparelho(nome: str) -> str:
    """Item 47: computador, celular ou tablet, a partir do nome curto (para o ícone da lista)."""
    if "iPad" in nome:
        return "tablet"
    if "iPhone" in nome or "Android" in nome:
        return "celular"
    return "computador"


def _sha(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def hash_senha(senha: str) -> str:
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1)
    return f"scrypt${sal.hex()}${dk.hex()}"


def confere_senha(senha: str, guardado: str) -> bool:
    try:
        _, sal, dk = guardado.split("$")
    except ValueError:
        return False
    novo = hashlib.scrypt(senha.encode(), salt=bytes.fromhex(sal), n=2**14, r=8, p=1)
    return hmac.compare_digest(novo.hex(), dk)


# ARES-SEC-007: hash de uma senha qualquer, conferido quando o e-mail do login não existe, para o tempo da resposta
# ser o mesmo nos dois casos (sem isso, a resposta rápida revelava que a conta não existe).
SENHA_FICTICIA = hash_senha(secrets.token_hex(16))


def sessao_valida(banco, token: str | None) -> dict | None:
    """Sessão do cookie, se existe e não expirou; marca o último uso (no máximo uma vez por minuto)."""
    if not token:
        return None
    s = banco.um(
        "SELECT u.id, u.email, u.nome, u.situacao, u.ultima_atividade, s.expira, s.ultimo_uso, s.id AS sessao_id FROM sessoes s "
        "JOIN usuarios u ON u.id=s.usuario_id WHERE s.token_hash=?",
        _sha(token),
    )
    agora = time.time()
    # Passo 3 da preparação: conta suspensa não tem sessão válida (a suspensão já apaga as sessões; isto é a segunda trava).
    if not s or s["expira"] < agora or s["situacao"] != "ativa":
        return None
    if not s["ultimo_uso"] or agora - s["ultimo_uso"] > ULTIMO_USO_PASSO:
        banco.executar("UPDATE sessoes SET ultimo_uso=? WHERE token_hash=?", agora, _sha(token))
    contas.registrar_atividade(banco, s["id"], s["ultima_atividade"], agora)
    return {"id": s["id"], "email": s["email"], "nome": s["nome"], "sessao_id": s["sessao_id"]}


def usuario_logado(req: Request, orbita_sessao: str | None = Cookie(None)) -> dict:
    """Dependência das rotas do assinante: devolve {id, email, nome} da sessão ou responde 401."""
    s = sessao_valida(req.app.state.banco, orbita_sessao)
    if not s:
        raise HTTPException(401, detail={"codigo": "sem_sessao", "mensagem": "Entre na sua conta."})
    s.pop("sessao_id")
    return s


# Limites de tamanho em todo texto que entra (segurança, 26/11/2026): nada de string gigante chegando ao regex,
# ao scrypt ou ao banco. Acima do limite, a API responde 422 antes de qualquer processamento.
class Cadastro(BaseModel):
    nome: str = Field(max_length=120)
    email: str = Field(max_length=EMAIL_MAX)
    senha: str = Field(max_length=128)
    plano: str | None = Field(default=None, max_length=20)


class Login(BaseModel):
    email: str = Field(max_length=EMAIL_MAX)
    senha: str = Field(max_length=128)


class Codigo(BaseModel):
    codigo: str = Field(max_length=12)
    manter: bool = True


class Esqueci(BaseModel):
    email: str = Field(max_length=EMAIL_MAX)


class Nome(BaseModel):
    nome: str = Field(max_length=120)


class TrocaSenha(BaseModel):
    atual: str = Field(max_length=128)
    nova: str = Field(max_length=128)


class TrocaEmail(BaseModel):
    email: str = Field(max_length=EMAIL_MAX)
    senha: str = Field(max_length=128)  # ARES-SEC-017: só a sessão não basta para trocar o e-mail


class Confirmacao(BaseModel):
    codigo: str = Field(max_length=12)


class Preferencias(BaseModel):
    novidades: bool
    resumo_semanal: bool


class Limitador:
    """Contador de falhas por chave numa janela de tempo, na memória do processo.

    ARES-SEC-016: a versão anterior era um defaultdict que criava uma chave a cada e-mail digitado (até numa leitura)
    e só apagava no login certo; um anônimo fazia a memória crescer sem limite mandando logins com e-mails inventados.
    Agora: ler não cria chave; fila vazia é apagada; a chave é um hash curto (não o e-mail); cada fila guarda no máximo
    o teto daquele limite; e a cada 1.000 falhas (ou acima de TETO_CHAVES) as chaves vencidas são varridas. Assim a
    memória fica proporcional às falhas dos últimos 15 minutos, com no máximo ~10 registros por chave."""

    TETO_CHAVES = 50_000
    VARRER_A_CADA = 1_000

    def __init__(self, janela: float):
        self.janela = janela
        self.filas: dict[str, deque] = {}
        self._escritas = 0
        # ARES-SEC-022 (PLAN-002 T1): sem trava, "conferir" e "registrar" eram dois passos, e uma rajada paralela passava
        # inteira pela conferência antes da primeira falha ser registrada. RLock: `falhou` pode chamar `varrer`.
        self._trava = threading.RLock()

    @staticmethod
    def _k(chave: str) -> str:
        return hashlib.sha256(chave.encode()).hexdigest()[:24]

    def _podar(self, k: str, agora: float) -> int:
        q = self.filas.get(k)
        if q is None:
            return 0
        while q and agora - q[0] > self.janela:
            q.popleft()
        if not q:
            del self.filas[k]
            return 0
        return len(q)

    def _registrar(self, k: str, maximo: int, agora: float) -> None:
        self.filas.setdefault(k, deque(maxlen=maximo)).append(agora)
        self._escritas += 1
        if self._escritas % self.VARRER_A_CADA == 0 or len(self.filas) > self.TETO_CHAVES:
            self.varrer()

    def bloqueado(self, chave: str, maximo: int) -> bool:
        """Só lê (não cria chave). Para decidir e registrar de uma vez, use `tentar`."""
        with self._trava:
            return self._podar(self._k(chave), time.time()) >= maximo

    def tentar(self, chave: str, maximo: int) -> bool:
        """Confere e registra numa seção crítica só: devolve True e conta uma tentativa se ainda há espaço na janela;
        False (sem registrar nada) se a chave já atingiu o teto. É a operação que o login, a senha atual, o código e o
        contato usam, reservando a tentativa ANTES do trabalho caro (scrypt, comparação do código)."""
        k, agora = self._k(chave), time.time()
        with self._trava:
            if self._podar(k, agora) >= maximo:
                return False
            self._registrar(k, maximo, agora)
            return True

    def tentar_e_ver(self, chave: str, maximo: int) -> tuple[bool, bool]:
        """Como `tentar`, mas devolve também se a chave JÁ tinha registros antes desta chamada, lido na MESMA seção crítica
        (ARES-SEC-031: ler "este IP já falhou?" com `bloqueado` e reservar com `tentar` eram duas seções, e uma rajada de um
        IP novo via "limpo" em todas as requisições). Devolve (reservou, havia_antes); recusado => (False, True)."""
        k, agora = self._k(chave), time.time()
        with self._trava:
            n = self._podar(k, agora)
            if n >= maximo:
                return False, n > 0
            self._registrar(k, maximo, agora)
            return True, n > 0

    def falhou(self, chave: str, maximo: int) -> None:
        k, agora = self._k(chave), time.time()
        with self._trava:
            self._podar(k, agora)
            self._registrar(k, maximo, agora)

    def desfazer(self, chave: str) -> None:
        """Devolve a tentativa mais recente da chave (quando a reserva de outro limite não saiu)."""
        k = self._k(chave)
        with self._trava:
            q = self.filas.get(k)
            if q:
                q.pop()
                if not q:
                    del self.filas[k]

    def zerar(self, chave: str) -> None:
        with self._trava:
            self.filas.pop(self._k(chave), None)

    def varrer(self) -> None:
        with self._trava:
            agora = time.time()
            for k in list(self.filas):
                self._podar(k, agora)
            if len(self.filas) > self.TETO_CHAVES:
                log.warning("Limitador de login com %d chaves ativas (acima de %d): possível ataque de volume", len(self.filas), self.TETO_CHAVES)


def _erro(status: int, codigo: str, descricao: str, **extra) -> JSONResponse:
    return JSONResponse(corpo_plano(codigo, descricao, **extra), status_code=status)  # DN-01 aditivo: chaves planas + detail


def criar_router(enviar: Callable[[str, str], None] | None = None) -> APIRouter:
    r = APIRouter(prefix="/auth", tags=["Conta e login"])
    falhas = Limitador(LOGIN_JANELA)
    r.limitador = falhas  # main.py guarda em app.state.limitador_login (observação e testes)
    # Limites de ENVIO de código: contadores próprios, separados dos do login (prefixos e instâncias diferentes), para um
    # limite não alimentar o outro. `envios`: janela de 15 min (par destino+IP e IP); `envios_destino`: janela de 1 hora.
    envios = Limitador(LOGIN_JANELA)
    envios_destino = Limitador(ENVIO_DESTINO_JANELA)
    r.limitador_envios = envios
    falhas_por_email = Limitador(LOGIN_JANELA)  # ARES-SEC-020: teto de senhas erradas por e-mail, somando todos os IPs

    def banco(req: Request):
        return req.app.state.banco

    def cookie(resp: Response, nome: str, valor: str, max_age: int | None) -> None:
        # max_age None: cookie de sessão do navegador (some ao fechar).
        s = get_settings()
        resp.set_cookie(nome, valor, max_age=max_age, httponly=True, samesite="lax", secure=s.cookie_secure, path="/")

    def novo_desafio(req: Request, resp: Response, finalidade: str, email: str, nome=None, senha_hash=None, usuario_id=None) -> dict:
        token, codigo = secrets.token_urlsafe(32), f"{secrets.randbelow(10**6):06d}"
        agora = time.time()
        # ARES-SEC-019: desafio vencido não serve a mais nada; apagar aqui impede a tabela de crescer com o abuso
        # (a rotina diária de limpeza continua, mas um dia de pedidos já enchia a tabela).
        banco(req).executar("DELETE FROM desafios WHERE expira < ?", agora)
        banco(req).executar(
            "INSERT INTO desafios (token_hash, finalidade, email, nome, senha_hash, codigo_hash, expira, tentativas, enviado_em, usuario_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            _sha(token), finalidade, email, nome, senha_hash, _sha(codigo), agora + CODIGO_VALIDADE, CODIGO_TENTATIVAS, agora, usuario_id,
        )
        cookie(resp, COOKIE_DESAFIO, token, CODIGO_VALIDADE)
        (enviar or enviar_codigo)(email, codigo)
        emails.registrar_codigo(banco(req), email, finalidade)  # passo 5: fica anotado que saiu, sem o código
        corpo = {"enviado_para": email, "validade_segundos": CODIGO_VALIDADE}
        if get_settings().auth_codigo_na_resposta:
            corpo["codigo_dev"] = codigo
        return corpo

    def desafio_atual(req: Request, token: str | None) -> dict | None:
        return banco(req).um("SELECT * FROM desafios WHERE token_hash=?", _sha(token)) if token else None

    def chaves_de_codigo(email: str, ip: str, finalidade: str, usuario_id: str | None = None) -> tuple[str, str]:
        """ARES-SEC-032: chaves do teto de códigos errados. Por FINALIDADE (um desafio de cadastro, que qualquer anônimo
        cria para o e-mail de outra pessoa, nunca gasta o teto do login). Devolve (chave do par (e-mail, IP), chave do
        teto por e-mail); prefixos disjuntos dos do login e do envio. O par só é usado em `cadastro`; nas finalidades de
        FINALIDADES_COM_TETO_ABSOLUTO só a chave do teto conta (sem depender do IP).
        ARES-SEC-040: na finalidade `email`, `email` é o DESTINO da troca (qualquer conta pode escolher o endereço de outra
        pessoa), então a chave do teto é a CONTA (`usuario_id` do desafio). Chaveado pelo destino, os erros de uma conta
        trancavam o código certo de outra que trocava para o mesmo endereço. Em login e senha, `email` já é o da conta."""
        alvo = usuario_id if finalidade == "email" and usuario_id else email
        return f"codigo:{finalidade}:{email}|{ip}", f"codigo-email:{finalidade}:{alvo}"

    def codigos_esgotados(email: str, ip: str, finalidade: str, usuario_id: str | None = None) -> bool:
        """Só lê. login/senha/email: o teto absoluto por (finalidade, conta) está cheio (qualquer IP)? cadastro: este IP já
        errou códigos demais para este e-mail (10), ou já errou algum e o teto por e-mail (50) está cheio? (Um IP que nunca
        errou para ele não é recusado pelo teto por e-mail.)"""
        par, teto = chaves_de_codigo(email, ip, finalidade, usuario_id)
        if finalidade in FINALIDADES_COM_TETO_ABSOLUTO:
            return falhas_por_email.bloqueado(teto, CODIGO_TETO_ABSOLUTO)
        if falhas.bloqueado(par, CODIGO_MAX_FALHAS_CONTA):
            return True
        return falhas.bloqueado(par, 1) and falhas_por_email.bloqueado(teto, CODIGO_MAX_FALHAS_EMAIL)

    def reservar_chute(email: str, ip: str, finalidade: str, usuario_id: str | None = None) -> tuple[str, str | None] | None:
        """ARES-SEC-022 / ARES-SEC-031: reserva atomicamente um chute de código ANTES de compará-lo, pela política da
        finalidade (ver CODIGO_TETO_ABSOLUTO). Devolve None se recusado (nada fica reservado), ou (chave do teto, chave do
        par ou None) para `liberar_chute`. Um lugar só para a política, em vez de repetida em cada chamador (FR3-05)."""
        par, teto = chaves_de_codigo(email, ip, finalidade, usuario_id)
        if finalidade in FINALIDADES_COM_TETO_ABSOLUTO:
            # Teto absoluto: o IP não entra na conta, nem para "IP sujo". Só chutes errados ficam registrados (o acerto devolve).
            return (teto, None) if falhas_por_email.tentar(teto, CODIGO_TETO_ABSOLUTO) else None
        reservou, sujo = falhas.tentar_e_ver(par, CODIGO_MAX_FALHAS_CONTA)
        if not reservou:
            return None
        if sujo:
            if not falhas_por_email.tentar(teto, CODIGO_MAX_FALHAS_EMAIL):
                falhas.desfazer(par)
                return None
        else:
            falhas_por_email.falhou(teto, CODIGO_MAX_FALHAS_EMAIL)  # conta no teto sem poder ser recusado por ele
        return teto, par

    def liberar_chute(reserva: tuple[str, str | None], acertou: bool) -> None:
        """Devolve a reserva de um chute que não é falha: acertou (o par também zera) ou o desafio esgotou em paralelo."""
        teto, par = reserva
        if par is not None:
            (falhas.zerar if acertou else falhas.desfazer)(par)
        falhas_por_email.desfazer(teto)  # nunca zera o teto: os erros de outros chutes (e IPs) continuam contando

    def pode_enviar_codigo(req: Request, destino: str) -> JSONResponse | None:
        """ARES-SEC-019 / ARES-SEC-028: limite de envio de código a um endereço escolhido pelo cliente. Chamada ANTES de
        qualquer escrita ou envio, em cadastro, reenvio e troca de e-mail. Devolve a resposta 429 `muitos_envios` ou None.

        - (destino normalizado, IP): 3 em 15 min; IP: 20 em 15 min (soma de todos os destinos);
        - teto por destino: 10 por hora, mas SÓ recusa um IP que já pediu aquele destino na janela do par. Um IP que
          nunca pediu aquele destino conta no teto sem ser recusado: terceiros não conseguem, com pedidos próprios,
          impedir que a vítima receba o código a partir do IP dela (ARES-SEC-028).
        As chaves têm prefixo `envio…` e ficam em instâncias próprias: não somam com as do login nem as do código."""
        ip, dest = ip_do_cliente(req), normalizar_destino(destino)
        par, por_ip, por_dest = f"envio:{dest}|{ip}", f"envio-ip:{ip}", f"envio-destino:{dest}"
        # ARES-SEC-031: "este IP já pediu este destino na janela?" é lido na mesma seção crítica que reserva o pedido.
        reservou, conhecido = envios.tentar_e_ver(par, ENVIO_PAR_MAX)
        limite = None
        if not reservou:
            limite, chave = "destino+ip", par
        elif not envios.tentar(por_ip, ENVIO_IP_MAX):
            envios.desfazer(par)
            limite, chave = "ip", por_ip
        elif conhecido and not envios_destino.tentar(por_dest, ENVIO_DESTINO_MAX):
            envios.desfazer(par)
            envios.desfazer(por_ip)
            limite, chave = "destino", por_dest
        if limite:
            log.info("Limite de envio de código (%s) atingido, chave %s", limite, Limitador._k(chave))  # nunca e-mail/IP em claro
            return _erro(429, "muitos_envios", "Muitos códigos pedidos. Espere alguns minutos para pedir outro.")
        if not conhecido:
            envios_destino.falhou(por_dest, ENVIO_DESTINO_MAX)  # conta no teto, sem poder ser recusado por ele
        return None

    def senha_atual_confere(req: Request, usuario_id: str, senha: str) -> JSONResponse | None:
        """ARES-SEC-018: a troca de senha (e a de e-mail) conferia a senha atual sem limite, o que permitia adivinhá-la
        por força bruta com uma sessão roubada, contornando o limite do login. Agora conta os erros por conta: no
        5º erro em 15 minutos, 429 até a janela passar (mesmo com a senha certa)."""
        chave = f"conta:{usuario_id}"
        # ARES-SEC-022: a tentativa é reservada antes do scrypt (conferir e registrar numa operação só) e devolvida no acerto.
        if not falhas.tentar(chave, SENHA_ATUAL_MAX_FALHAS):
            return _erro(429, "muitas_tentativas", "Muitas tentativas com a senha atual. Espere alguns minutos.")
        u = banco(req).um("SELECT senha_hash FROM usuarios WHERE id=?", usuario_id)
        if not confere_senha(senha, u["senha_hash"]):
            return _erro(401, "senha_atual", "A senha atual não confere.")
        falhas.zerar(chave)
        return None

    @r.post("/cadastro", status_code=202)
    def cadastro(dados: Cadastro, req: Request, resp: Response):
        email, nome = dados.email.strip().lower(), dados.nome.strip()
        if not nome or not email_valido(email):
            return _erro(422, "dados_invalidos", "Informe nome e um e-mail válido.")
        if len(dados.senha) < 8:
            return _erro(422, "senha_curta", "A senha precisa ter pelo menos 8 caracteres.")
        # ARES-SEC-019: o limite de envio vem ANTES da conferência de existência, para o 409 também não ser um
        # enumerador de contas sem limite (o 409 em si continua como está: decisão do dono, ARES-SEC-007).
        limitado = pode_enviar_codigo(req, email)
        if limitado:
            return limitado
        if banco(req).um("SELECT 1 FROM usuarios WHERE email=?", email):
            return _erro(409, "email_em_uso", "Esse e-mail já tem conta.")
        return novo_desafio(req, resp, "cadastro", email, nome, hash_senha(dados.senha))

    @r.post("/login", status_code=202)
    def login(dados: Login, req: Request, resp: Response):
        email = dados.email.strip().lower()
        # ARES-SEC-020 (PLAN-002 T4): a chave era só o e-mail, então 10 senhas erradas de QUALQUER pessoa trancavam o dono.
        # Agora a chave dura é (e-mail, IP): falhas de outro IP nunca bloqueiam o dono. O teto por e-mail (50, soma de
        # todos os IPs) só recusa um IP que já falhou para aquele e-mail na janela; um IP limpo continua sendo avaliado
        # (a senha certa dele passa; o 2FA por e-mail continua obrigatório). Contadores próprios (prefixo `login`),
        # separados dos do envio de código (cadastro).
        par, teto = f"login:{email}|{ip_do_cliente(req)}", f"login-email:{email}"
        # ARES-SEC-022: reserva a tentativa ANTES do scrypt (atômico); o acerto abaixo desfaz a reserva. Quem passou do
        # teto recebe 429 sem gastar scrypt. ARES-SEC-031: "este IP já falhou para este e-mail?" (`sujo`) é lido na mesma
        # seção crítica da reserva, senão uma rajada de um IP novo via "limpo" em todas as requisições.
        reservou, sujo = falhas.tentar_e_ver(par, LOGIN_MAX_FALHAS)
        if not reservou:
            return _erro(429, "muitas_tentativas", "Muitas tentativas. Espere alguns minutos.")
        if sujo:
            if not falhas_por_email.tentar(teto, LOGIN_MAX_FALHAS_EMAIL):
                falhas.desfazer(par)
                return _erro(429, "muitas_tentativas", "Muitas tentativas. Espere alguns minutos.")
        else:
            falhas_por_email.falhou(teto, LOGIN_MAX_FALHAS_EMAIL)  # conta no teto sem poder ser recusado por ele
        u = banco(req).um("SELECT * FROM usuarios WHERE email=?", email)
        senha_ok = confere_senha(dados.senha, u["senha_hash"] if u else SENHA_FICTICIA)  # sempre roda o scrypt
        if not u or not senha_ok:
            return _erro(401, "credenciais", "E-mail ou senha não conferem.")
        falhas.zerar(par)
        falhas_por_email.desfazer(teto)  # a reserva do teto era de uma tentativa que acertou: não é falha
        if u["situacao"] != "ativa":
            return _erro(403, "conta_suspensa", "Esta conta está suspensa. Fale com a equipe da Órbita pelo e-mail do suporte.")
        if codigos_esgotados(email, ip_do_cliente(req), "login"):
            # ARES-SEC-002 / PLAN-006 D1: com o teto ABSOLUTO de códigos de login errados deste e-mail cheio (qualquer IP, só
            # chutes errados de desafios de login), ninguém ganha desafio novo (nem mais 5 chutes). Só chega aqui quem já
            # passou da senha; desafios de cadastro (SEC-032) têm outra chave e não contam. O limite de SENHAS (SEC-020)
            # acima continua por (e-mail, IP): o dono, de outro IP, passa da senha; é o 2FA que fica fechado.
            return _erro(429, "muitas_tentativas", "Muitos códigos errados. Espere alguns minutos para pedir outro.")
        return novo_desafio(req, resp, "login", email)

    def conferir(req: Request, d: dict | None, codigo: str) -> JSONResponse | None:
        """Confere o código de um desafio: expirado, sem tentativas ou errado viram a resposta de erro."""
        if not d or d["expira"] < time.time():
            return _erro(410, "expirado", "O código expirou. Peça outro.")
        if d["tentativas"] <= 0:
            return _erro(429, "sem_tentativas", "Muitas tentativas. Peça um código novo.")
        # ARES-SEC-002: além das 5 tentativas de cada desafio, um teto somando todos os desafios; sem ele, cada login novo
        # dava mais 5 chutes e o código de 6 dígitos caía por força bruta com a senha já descoberta.
        # ARES-SEC-032 / PLAN-006 D1: o teto depende da finalidade (ver CODIGO_TETO_ABSOLUTO). login/senha/email: absoluto
        # por (finalidade, e-mail), de qualquer IP (o PLAN-005 C1 o tinha enfraquecido para "por IP", e cada IP novo dava
        # 10 chutes novos). cadastro: por (e-mail, IP) com teto por e-mail só contra IP que já errou, porque um anônimo
        # cria desafio de cadastro com o e-mail da vítima e um teto absoluto a trancaria fora (SEC-032).
        # ARES-SEC-022 / ARES-SEC-031: cada chute reserva uma tentativa ANTES de ser comparado, nos limites e de forma
        # atômica (UPDATE condicional + rowcount no desafio; `tentar`/`tentar_e_ver` nos contadores).
        reserva = reservar_chute(d["email"], ip_do_cliente(req), d["finalidade"], d["usuario_id"])
        if reserva is None:
            return _erro(429, "sem_tentativas", "Muitos códigos errados. Espere alguns minutos para pedir outro.")
        b = banco(req)
        if b.executar("UPDATE desafios SET tentativas=tentativas-1 WHERE token_hash=? AND tentativas>0", d["token_hash"]) == 0:
            liberar_chute(reserva, acertou=False)  # o desafio acabou de esgotar (ou sumiu) em outra requisição: este chute não conta
            return _erro(429, "sem_tentativas", "Muitas tentativas. Peça um código novo.")
        if not hmac.compare_digest(_sha(codigo.strip()), d["codigo_hash"]):
            atual = b.um("SELECT tentativas FROM desafios WHERE token_hash=?", d["token_hash"])
            restantes = atual["tentativas"] if atual else 0
            if restantes <= 0:
                return _erro(429, "sem_tentativas", "Muitas tentativas. Peça um código novo.")
            return _erro(400, "codigo_errado", "Código incorreto.", tentativas_restantes=restantes)
        liberar_chute(reserva, acertou=True)  # a reserva era de um chute que acertou: não é falha
        return None

    @r.post("/codigo")
    def codigo(dados: Codigo, req: Request, resp: Response, orbita_desafio: str | None = Cookie(None)):
        d = desafio_atual(req, orbita_desafio)
        if d and d["finalidade"] not in ("cadastro", "login"):
            d = None  # código de troca de senha/e-mail não serve para entrar
        erro = conferir(req, d, dados.codigo)
        if erro:
            return erro

        b = banco(req)
        if d["finalidade"] == "cadastro":
            if b.um("SELECT 1 FROM usuarios WHERE email=?", d["email"]):
                return _erro(409, "email_em_uso", "Esse e-mail já tem conta.")
            uid = str(uuid.uuid4())
            try:
                b.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?,?,?,?)", uid, d["email"], d["nome"], d["senha_hash"])
            except sqlite3.IntegrityError:  # ARES-QA-011: outro cadastro do mesmo e-mail entrou entre a conferência e o INSERT
                return _erro(409, "email_em_uso", "Esse e-mail já tem conta.")
            # ARES-SEC-032: a conta existe; os desafios de cadastro desse e-mail (inclusive os que terceiros abriram com ele)
            # não servem mais a nada e não podem ficar para trás.
            b.executar("DELETE FROM desafios WHERE email=? AND finalidade='cadastro'", d["email"])
        else:
            existente = b.um("SELECT id, situacao FROM usuarios WHERE email=?", d["email"])
            if existente["situacao"] != "ativa":
                return _erro(403, "conta_suspensa", "Esta conta está suspensa. Fale com a equipe da Órbita pelo e-mail do suporte.")
            uid = existente["id"]
        b.executar("DELETE FROM desafios WHERE token_hash=?", d["token_hash"])

        # Token novo a cada login; o token velho deste navegador, se houver, é encerrado.
        token, agora = secrets.token_urlsafe(32), time.time()
        velho = req.cookies.get(COOKIE_SESSAO)
        if velho:
            b.executar("DELETE FROM sessoes WHERE token_hash=?", _sha(velho))
        validade = SESSAO_VALIDADE if dados.manter else SESSAO_CURTA
        b.executar(
            "INSERT INTO sessoes (token_hash, usuario_id, expira, id, criada, ultimo_uso, aparelho, manter) VALUES (?,?,?,?,?,?,?,?)",
            _sha(token), uid, agora + validade, secrets.token_hex(8), agora, agora,
            aparelho(req.headers.get("user-agent", "")), int(dados.manter),
        )
        cookie(resp, COOKIE_SESSAO, token, SESSAO_VALIDADE if dados.manter else None)
        resp.delete_cookie(COOKIE_DESAFIO, path="/")
        u = b.um("SELECT id, email, nome FROM usuarios WHERE id=?", uid)
        return {"usuario": u}

    @r.post("/codigo/reenviar", status_code=202)
    def reenviar(req: Request, resp: Response, orbita_desafio: str | None = Cookie(None)):
        d = desafio_atual(req, orbita_desafio)
        if not d:
            return _erro(410, "expirado", "Entre de novo para receber outro código.")
        if d["expira"] < time.time():
            # ARES-SEC-041 / ARES-QA-026: desafio vencido não se renova (antes: 202, com 5 chutes e 10 min novos, sem conferir
            # nada). Mesmo 410/"expirado" de /auth/codigo; o desafio vencido é apagado. Texto (decisão do dono): o mesmo do
            # caso sem desafio nesta rota.
            banco(req).executar("DELETE FROM desafios WHERE token_hash=?", d["token_hash"])
            return _erro(410, "expirado", "Entre de novo para receber outro código.")
        if d["finalidade"] == "cadastro" and banco(req).um("SELECT 1 FROM usuarios WHERE email=?", d["email"]):
            # ARES-SEC-032: o e-mail virou conta depois do desafio; reenviar daria um desafio de cadastro novo a um e-mail
            # que já tem dono (e mandaria código a ele). O desafio está morto: apaga e responde como desafio inexistente.
            banco(req).executar("DELETE FROM desafios WHERE token_hash=?", d["token_hash"])
            return _erro(410, "expirado", "Entre de novo para receber outro código.")
        espera = REENVIO_ESPERA - (time.time() - d["enviado_em"])
        if espera > 0:
            return _erro(429, "espere", "Espere para pedir outro código.", espere_segundos=int(espera) + 1)
        limitado = pode_enviar_codigo(req, d["email"])  # ARES-SEC-019: o reenvio também conta no limite de envio
        if limitado:
            return limitado
        banco(req).executar("DELETE FROM desafios WHERE token_hash=?", d["token_hash"])
        # ARES-QA-010: sem o usuario_id, o desafio reenviado da troca de senha/e-mail não era mais "daquela conta" e o
        # /auth/confirmar sempre respondia 410.
        return novo_desafio(req, resp, d["finalidade"], d["email"], d["nome"], d["senha_hash"], usuario_id=d["usuario_id"])

    @r.post("/senha/esqueci", status_code=202)
    def esqueci(dados: Esqueci, req: Request):
        email = dados.email.strip().lower()
        if banco(req).um("SELECT 1 FROM usuarios WHERE email=?", email):
            # Troca de senha por link: etapa futura. Por ora, só registra o pedido.
            log.warning("Pedido de troca de senha recebido (envio do link: a definir)")  # ARES-QA-041: sem o e-mail no log
        return {"ok": True}

    @r.get("/sessao")
    def sessao(req: Request, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        s.pop("sessao_id")
        return s

    # ---------- Item 9: troca de senha e de e-mail, sempre com código ----------
    @r.post("/senha/trocar", status_code=202)
    def trocar_senha(dados: TrocaSenha, req: Request, resp: Response, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        erro = senha_atual_confere(req, s["id"], dados.atual)
        if erro:
            return erro
        if len(dados.nova) < 8:
            return _erro(422, "senha_curta", "A senha nova precisa ter pelo menos 8 caracteres.")
        if dados.nova == dados.atual:
            return _erro(422, "senha_igual", "A senha nova precisa ser diferente da atual.")
        return novo_desafio(req, resp, "senha", s["email"], senha_hash=hash_senha(dados.nova), usuario_id=s["id"])

    @r.post("/email/trocar", status_code=202)
    def trocar_email(dados: TrocaEmail, req: Request, resp: Response, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        # ARES-SEC-017: com uma sessão roubada, trocar o e-mail sem a senha tomava a conta de vez (a recuperação
        # vai para o e-mail). Agora a senha atual é exigida, como na troca de senha.
        erro = senha_atual_confere(req, s["id"], dados.senha)
        if erro:
            return erro
        email = dados.email.strip().lower()
        if not email_valido(email):
            return _erro(422, "dados_invalidos", "Informe um e-mail válido.")
        if email == s["email"]:
            return _erro(422, "email_igual", "Esse já é o seu e-mail.")
        limitado = pode_enviar_codigo(req, email)  # ARES-SEC-019: antes da conferência de existência, como no cadastro
        if limitado:
            return limitado
        if banco(req).um("SELECT 1 FROM usuarios WHERE email=?", email):
            return _erro(409, "email_em_uso", "Esse e-mail já tem conta.")
        # O código vai para o e-mail NOVO: prova que a pessoa tem acesso a ele.
        return novo_desafio(req, resp, "email", email, usuario_id=s["id"])

    @r.post("/confirmar")
    def confirmar(dados: Confirmacao, req: Request, resp: Response, orbita_sessao: str | None = Cookie(None), orbita_desafio: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        d = desafio_atual(req, orbita_desafio)
        if d and (d["finalidade"] not in ("senha", "email") or d["usuario_id"] != s["id"]):
            d = None
        erro = conferir(req, d, dados.codigo)
        if erro:
            return erro
        b = banco(req)
        b.executar("DELETE FROM desafios WHERE token_hash=?", d["token_hash"])
        resp.delete_cookie(COOKIE_DESAFIO, path="/")
        if d["finalidade"] == "senha":
            b.executar("UPDATE usuarios SET senha_hash=? WHERE id=?", d["senha_hash"], s["id"])
            # Senha nova: todas as outras sessões caem; esta continua (S13 do documento de segurança).
            b.executar("DELETE FROM sessoes WHERE usuario_id=? AND id<>?", s["id"], s["sessao_id"])
            # ARES-SEC-041: quem tinha a senha antiga podia ter um desafio de login pendente (e renová-lo por /reenviar); a troca
            # de senha também os encerra. Só apaga desafios: o teto de códigos errados (SEC-002) não é zerado.
            b.executar("DELETE FROM desafios WHERE email=? AND finalidade='login'", s["email"])
            return {"ok": True, "trocou": "senha"}
        if b.um("SELECT 1 FROM usuarios WHERE email=?", d["email"]):
            return _erro(409, "email_em_uso", "Esse e-mail já tem conta.")
        try:
            b.executar("UPDATE usuarios SET email=? WHERE id=?", d["email"], s["id"])
        except sqlite3.IntegrityError:  # ARES-QA-011: o e-mail virou de outra conta entre a conferência e o UPDATE
            return _erro(409, "email_em_uso", "Esse e-mail já tem conta.")
        # ARES-SEC-017 / ARES-QA-012: como na troca de senha, as outras sessões caem; e o endereço antigo é avisado,
        # para o dono perceber se não foi ele.
        b.executar("DELETE FROM sessoes WHERE usuario_id=? AND id<>?", s["id"], s["sessao_id"])
        # ARES-SEC-041: desafios de login do endereço antigo (já sem conta) não podem sobreviver à troca.
        b.executar("DELETE FROM desafios WHERE email=? AND finalidade='login'", s["email"])
        avisar_troca_de_email(s["email"], d["email"], b)
        return {"ok": True, "trocou": "email", "email": d["email"]}

    @r.get("/preferencias")
    def preferencias(req: Request, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        p = banco(req).um("SELECT novidades, resumo_semanal FROM preferencias WHERE usuario_id=?", s["id"])
        p = p or {"novidades": 1, "resumo_semanal": 1}
        return {"novidades": bool(p["novidades"]), "resumo_semanal": bool(p["resumo_semanal"]), "avisos_de_cobranca": True}

    @r.put("/preferencias")
    def salvar_preferencias(dados: Preferencias, req: Request, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        banco(req).executar(
            "INSERT INTO preferencias (usuario_id, novidades, resumo_semanal) VALUES (?,?,?) "
            "ON CONFLICT(usuario_id) DO UPDATE SET novidades=excluded.novidades, resumo_semanal=excluded.resumo_semanal",
            s["id"], int(dados.novidades), int(dados.resumo_semanal),
        )
        return {"novidades": dados.novidades, "resumo_semanal": dados.resumo_semanal, "avisos_de_cobranca": True}

    @r.get("/sessoes")
    def sessoes(req: Request, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        linhas = banco(req).todos(
            "SELECT id, aparelho, criada, ultimo_uso, manter FROM sessoes WHERE usuario_id=? AND expira>? ORDER BY ultimo_uso DESC",
            s["id"], time.time(),
        )
        # Item 47: "mesmo_aparelho" marca outra sessão aberta no mesmo navegador e sistema desta (um login antigo aqui).
        este = aparelho(req.headers.get("user-agent", ""))
        return [
            {
                **l,
                "manter": bool(l["manter"]),
                "tipo": tipo_aparelho(l["aparelho"] or ""),
                "atual": l["id"] == s["sessao_id"],
                "mesmo_aparelho": l["id"] != s["sessao_id"] and (l["aparelho"] or "") == este,
            }
            for l in linhas
        ]

    @r.post("/sair-dos-outros", status_code=204)
    def sair_dos_outros(req: Request, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        contas.encerrar_sessoes(banco(req), Ator.cliente(s["id"]), s["id"], manter_sessao_id=s["sessao_id"])
        return Response(status_code=204)

    @r.delete("/sessoes/{sid}", status_code=204)
    def encerrar(sid: str, req: Request, resp: Response, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        # Só encerra sessão da própria conta: o id de outra pessoa não é achado.
        try:
            contas.encerrar_sessao(banco(req), Ator.cliente(s["id"]), s["id"], sid)
        except ErroDeNegocio as e:
            return _erro(e.status, e.codigo, e.mensagem)
        if sid == s["sessao_id"]:
            resp.delete_cookie(COOKIE_SESSAO, path="/")
        resp.status_code = 204
        return resp

    @r.post("/sair-de-todos", status_code=204)
    def sair_de_todos(req: Request, resp: Response, orbita_sessao: str | None = Cookie(None)):
        s = sessao_valida(banco(req), orbita_sessao)
        if not s:
            return _erro(401, "sem_sessao", "Entre na sua conta.")
        contas.encerrar_sessoes(banco(req), Ator.cliente(s["id"]), s["id"])
        resp.delete_cookie(COOKIE_SESSAO, path="/")
        resp.status_code = 204
        return resp

    @r.put("/conta")
    def trocar_nome(dados: Nome, req: Request, orbita_sessao: str | None = Cookie(None)):
        u = usuario_logado(req, orbita_sessao)
        try:
            nome = contas.trocar_nome(banco(req), Ator.cliente(u["id"]), u["id"], dados.nome)
        except ErroDeNegocio as e:
            return _erro(e.status, e.codigo, e.mensagem)
        return {**u, "nome": nome}

    @r.delete("/conta", status_code=204)
    def excluir(req: Request, resp: Response, orbita_sessao: str | None = Cookie(None)):
        u = usuario_logado(req, orbita_sessao)
        try:
            contas.excluir(banco(req), Ator.cliente(u["id"]), u["id"], u["email"])
        except ErroDeNegocio as e:
            return _erro(e.status, e.codigo, e.mensagem)
        resp.delete_cookie(COOKIE_SESSAO, path="/")
        resp.status_code = 204
        return resp

    @r.post("/sair", status_code=204)
    def sair(req: Request, resp: Response, orbita_sessao: str | None = Cookie(None)):
        if orbita_sessao:
            banco(req).executar("DELETE FROM sessoes WHERE token_hash=?", _sha(orbita_sessao))
        resp.delete_cookie(COOKIE_SESSAO, path="/")
        resp.status_code = 204
        return resp

    return r
