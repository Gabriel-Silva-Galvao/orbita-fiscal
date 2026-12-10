"""TOTP (RFC 6238), derivação do segredo e códigos de recuperação da equipe (PLAN-010, F1-T3, DN-02/DN-03).

Só biblioteca padrão. Sem FastAPI, sem leitura de configuração (a chave entra como argumento) e **sem log**:
segredos, códigos e URIs nunca podem aparecer em registro.

O segredo TOTP não é guardado: é recalculado a cada uso a partir de `EQUIPE_CHAVE_TOTP` + `equipe_id` + `sal`
(tabela `equipe_fator`). Trocar a chave invalida os apps cadastrados.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import struct
from urllib.parse import quote

PASSO_PADRAO = 30
DIGITOS_PADRAO = 6
TAMANHO_MIN_CHAVE = 32
_ROTULO_V1 = b"orbita-totp-v1|"
_RE_CODIGO = re.compile(r"[0-9]{6}")  # ASCII explícito; \d aceitaria dígitos Unicode
_RE_RECUPERACAO = re.compile(r"[A-Z2-7]{16}")


def _bytes(valor: str | bytes) -> bytes:
    return valor if isinstance(valor, bytes) else valor.encode("utf-8")


def hotp(segredo: bytes, contador: int, digitos: int = DIGITOS_PADRAO) -> str:
    """RFC 4226: HMAC-SHA1 com truncamento dinâmico."""
    if contador < 0:
        raise ValueError("contador negativo")
    mac = hmac.new(segredo, struct.pack(">Q", contador), hashlib.sha1).digest()
    desloc = mac[-1] & 0x0F
    numero = struct.unpack(">I", mac[desloc:desloc + 4])[0] & 0x7FFFFFFF
    return str(numero % (10 ** digitos)).zfill(digitos)


def totp(segredo: bytes, t: float, passo: int = PASSO_PADRAO, digitos: int = DIGITOS_PADRAO) -> str:
    """RFC 6238: código do instante `t` (segundos desde a época)."""
    return hotp(segredo, int(t // passo), digitos)


def derivar_segredo(chave: str | bytes, equipe_id: str | bytes, sal: str | bytes, versao: int = 1) -> bytes:
    """Segredo de 20 bytes = HMAC-SHA256(chave, b"orbita-totp-v1|" + equipe_id + b"|" + sal)[:20] (DN-02).

    Recusa chave vazia ou com menos de 32 bytes. Só a versão 1 existe; versão nova = rótulo novo.
    """
    if versao != 1:
        raise ValueError("versão de derivação desconhecida")
    k = _bytes(chave)
    if len(k) < TAMANHO_MIN_CHAVE:
        raise ValueError("chave TOTP curta demais")
    msg = _ROTULO_V1 + _bytes(equipe_id) + b"|" + _bytes(sal)
    return hmac.new(k, msg, hashlib.sha256).digest()[:20]


def novo_sal() -> str:
    """Sal aleatório de 128 bits (urlsafe) para `equipe_fator.sal`."""
    return secrets.token_urlsafe(16)


def uri_otpauth(segredo: bytes, conta: str, emissor: str = "Órbita") -> str:
    """URI `otpauth://` para o QR. Só vai ao CLI; nunca registrar em log."""
    b32 = base64.b32encode(segredo).decode("ascii").rstrip("=")
    rotulo = quote(f"{emissor}:{conta}", safe="")
    return (
        f"otpauth://totp/{rotulo}?secret={b32}&issuer={quote(emissor, safe='')}"
        f"&algorithm=SHA1&digits={DIGITOS_PADRAO}&period={PASSO_PADRAO}"
    )


def verificar(segredo: bytes, codigo: str, agora: float, ultimo_passo: int, janela: int = 1) -> int | None:
    """Confere o código nos passos `atual-janela .. atual+janela`.

    Devolve o passo que bateu, mas só se for **maior** que `ultimo_passo`; senão None (reuso ou atraso).
    Formato aceito: exatamente 6 dígitos ASCII.

    CONTRATO DO CHAMADOR (anti-reuso atômico): um retorno não-None ainda NÃO autoriza o login. É preciso
    gravar o passo com `UPDATE equipe_fator SET ultimo_passo=? WHERE equipe_id=? AND ultimo_passo<?` e só
    prosseguir se `rowcount == 1` (ver `registrar_passo`). Sem isso, dois pedidos simultâneos reusariam o código.
    """
    if not isinstance(codigo, str) or not _RE_CODIGO.fullmatch(codigo):
        return None
    atual = int(agora // PASSO_PADRAO)
    achado: int | None = None
    # Percorre sempre todos os passos, sem sair no primeiro acerto.
    for passo in range(atual - janela, atual + janela + 1):
        if passo < 0:
            continue
        if hmac.compare_digest(hotp(segredo, passo), codigo) and achado is None:
            achado = passo
    if achado is None or achado <= ultimo_passo:
        return None
    return achado


def passo_ja_gasto(segredo: bytes, codigo: str, agora: float, ultimo_passo: int, janela: int = 1) -> bool:
    """PLAN-014 C6 (Q-04): True se o código bate com um passo da janela que JÁ foi gasto (passo <= `ultimo_passo`), isto é, é o código que
    `verificar` recusa por reuso ou atraso. Mesmo trabalho de `verificar` (percorre todos os passos). Só serve para a mensagem "este código já
    foi usado" depois de a senha ser conferida: nunca autoriza nada."""
    if not isinstance(codigo, str) or not _RE_CODIGO.fullmatch(codigo):
        return False
    atual = int(agora // PASSO_PADRAO)
    gasto = False
    for passo in range(atual - janela, atual + janela + 1):
        if passo < 0:
            continue
        if hmac.compare_digest(hotp(segredo, passo), codigo) and passo <= ultimo_passo:
            gasto = True
    return gasto


def registrar_passo(con: sqlite3.Connection, equipe_id: str, passo: int) -> bool:
    """Grava o passo se for maior que o último. `con` deve estar numa transação (BEGIN já feito)."""
    if not con.in_transaction:
        raise RuntimeError("registrar_passo exige transação aberta")
    cur = con.execute(
        "UPDATE equipe_fator SET ultimo_passo = ? WHERE equipe_id = ? AND ultimo_passo < ?",
        (passo, equipe_id, passo),
    )
    return cur.rowcount == 1


# --- códigos de recuperação --------------------------------------------------

def gerar_codigos_recuperacao(n: int = 10) -> list[str]:
    """`n` códigos de 80 bits. Forma canônica: 16 caracteres base32 maiúsculos (A-Z, 2-7), sem hífen.

    Para exibição vêm agrupados de 4 em 4 com hífen (`ABCD-EFGH-2345-67AB`); `normalizar_codigo_recuperacao`
    desfaz a formatação. Mostrar uma única vez; só o hash é guardado.
    """
    if n < 1:
        raise ValueError("n deve ser positivo")
    codigos: set[str] = set()
    while len(codigos) < n:
        bruto = base64.b32encode(secrets.token_bytes(10)).decode("ascii")  # 10 bytes = 16 chars, sem '='
        codigos.add("-".join(bruto[i:i + 4] for i in range(0, 16, 4)))
    return list(codigos)


def normalizar_codigo_recuperacao(codigo: str) -> str:
    """Remove espaços e hífens, põe em maiúsculas e valida (16 caracteres de A-Z2-7). ValueError se inválido."""
    if not isinstance(codigo, str):
        raise ValueError("código inválido")
    limpo = re.sub(r"[\s-]", "", codigo).upper()
    if not _RE_RECUPERACAO.fullmatch(limpo):
        raise ValueError("código de recuperação inválido")
    return limpo


def hash_codigo_recuperacao(codigo: str) -> str:
    """SHA-256 hex da forma normalizada."""
    return hashlib.sha256(normalizar_codigo_recuperacao(codigo).encode("ascii")).hexdigest()


def queimar_codigo(con: sqlite3.Connection, equipe_id: str, codigo: str, agora: float) -> bool:
    """Marca o código como usado, uma única vez. `con` deve estar numa transação.

    False se o formato for inválido, o código não existir para a equipe ou já tiver sido usado.
    """
    if not con.in_transaction:
        raise RuntimeError("queimar_codigo exige transação aberta")
    try:
        h = hash_codigo_recuperacao(codigo)
    except ValueError:
        return False
    cur = con.execute(
        "UPDATE equipe_recuperacao SET usado_em = ? WHERE equipe_id = ? AND codigo_hash = ? AND usado_em IS NULL",
        (agora, equipe_id, h),
    )
    return cur.rowcount == 1
