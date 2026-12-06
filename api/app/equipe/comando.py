"""Comandos de servidor da equipe (PLAN-010, F1-T5; RF-11, DN-05):

    python -m app.equipe.comando primeiro-admin --email E --nome N
    python -m app.equipe.comando resetar-fator --email E
    python -m app.equipe.comando desbloquear --email E
    python -m app.equipe.comando semente-exemplo     (PLAN-012: só desenvolvimento, dados fictícios; ver app/equipe/semente.py)

Quem roda é o DONO, no servidor, com `EQUIPE_CHAVE_TOTP` no ambiente (32 caracteres ou mais e diferente da chave de teste;
os três comandos conferem a chave antes de abrir o banco, `desbloquear` também, embora não use o TOTP).

* `primeiro-admin`: recusa se já houver Admin ativo. Lê a senha duas vezes (sem eco), mostra o QR do app autenticador e a chave
  para digitar à mão, pede UM código atual para provar que o app funciona (até 3 tentativas) e só então grava tudo numa só
  transação: o Admin, o fator, 10 códigos de recuperação (só o hash) e a auditoria (`papel="servidor"`). Os 10 códigos são
  mostrados UMA vez, depois da gravação.
* `resetar-fator`: OPERAÇÃO PRIVILEGIADA DO SERVIDOR, para o Admin que perdeu o celular e os códigos. Não pede a senha (quem
  roda já tem acesso à máquina e ao banco). Troca o fator (o app velho para de valer), emite 10 códigos novos (os velhos são
  apagados), apaga TODAS as sessões do membro e audita. Também exige o código do app novo.
* `desbloquear` (ARES-QA-070): saída de emergência para o membro bloqueado por erros de senha ou código. Não pede senha nem
  código. Apaga, numa só transação, os bloqueios, as tentativas, o teto, o marcador do aviso e o bloqueio e o contador do
  segundo fator (ARES-SEC-047) da conta nas DUAS áreas e em TODAS as redes, e audita `desbloqueou_conta` (`papel="servidor"`).
  Não toca o limite por IP, outros membros, o app autenticador (`equipe_fator`), os códigos de recuperação nem as sessões.
  Quem errou pode bloquear de novo.

Saída: segredo, QR e códigos só vão para a saída padrão; a senha só é lida do terminal. Mensagens de recusa (sem segredos e sem
o e-mail) vão para a saída de erro, em português. Código de saída 0 = feito; 1 = recusado; 2 = uso errado. Este módulo nunca
grava nada em log (não importa o módulo de log).

Dependências injetáveis (para os testes): banco, entrada, senha, saída, erro, relógio e chave.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import re
import secrets
import sys
import time
from typing import Callable, TextIO

import segno

from app import migracoes
from app.auth import hash_senha
from app.config import CHAVE_TOTP_TESTE, EQUIPE_CHAVE_TOTP_MIN, get_settings
from app.db import Banco
from app.servicos import identidade_equipe as ide
from app.servicos import totp
from app.servicos.base import ErroDeNegocio

TENTATIVAS_CODIGO = 3
CODIGOS_DE_RECUPERACAO = 10
_CONTROLE = re.compile(r"[\x00-\x1f\x7f]")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
NOME_MAX = 120


class _Recusa(Exception):
    """Recusa com mensagem curta em português (sem segredos, sem o e-mail)."""


class _Parser(argparse.ArgumentParser):
    def __init__(self, *a, erro: TextIO, **k):
        super().__init__(*a, **k)
        self._erro = erro

    def error(self, message):  # type: ignore[override]
        self._erro.write(f"Uso incorreto: {message}\n")
        raise SystemExit(2)


def _parser(erro: TextIO) -> _Parser:
    p = _Parser(prog="python -m app.equipe.comando", description="Comandos de servidor da equipe (rodar só pelo dono).", erro=erro)
    sub = p.add_subparsers(dest="comando", required=True, parser_class=lambda **k: _Parser(erro=erro, **k))
    a = sub.add_parser("primeiro-admin", help="cria o primeiro Admin (recusa se já existir um)")
    a.add_argument("--email", required=True)
    a.add_argument("--nome", required=True)
    r = sub.add_parser("resetar-fator", help="troca o app autenticador e os códigos de quem perdeu o celular (operação do servidor)")
    r.add_argument("--email", required=True)
    d = sub.add_parser("desbloquear", help="destrava o login de um membro nas duas áreas e em todas as redes (operação do servidor)")
    d.add_argument("--email", required=True)
    sub.add_parser("semente-exemplo", help="cria clientes e pedidos de reembolso FICTÍCIOS para ver as telas (só desenvolvimento)")
    return p


# --------------------------------------------------------------------------------------------------------------------

def _chave_do_ambiente(chave: str | None) -> str:
    """Chave injetada (só testes): basta ter o tamanho mínimo. Sem injeção: vem de `EQUIPE_CHAVE_TOTP`, com o mínimo e diferente
    da chave de teste (que está no repositório)."""
    injetada = chave is not None
    valor = chave if injetada else get_settings().equipe_chave_totp
    if not valor:
        raise _Recusa("EQUIPE_CHAVE_TOTP não está definida. Defina uma chave própria (32 caracteres ou mais) no ambiente do servidor.")
    if len(valor) < EQUIPE_CHAVE_TOTP_MIN:
        raise _Recusa(f"EQUIPE_CHAVE_TOTP tem menos de {EQUIPE_CHAVE_TOTP_MIN} caracteres. Crie uma chave maior.")
    if not injetada and valor == CHAVE_TOTP_TESTE:
        raise _Recusa("EQUIPE_CHAVE_TOTP é a chave de teste do repositório. Crie uma chave própria.")
    return valor


def _abrir_banco(banco: Banco | None) -> Banco:
    if banco is not None:
        return banco
    novo = Banco(get_settings().database_path)
    with novo.trava:
        migracoes.aplicar(novo.con)
    return novo


def _email_valido(email: str) -> str:
    e = (email or "").strip()
    if not e or len(e) > 254 or _CONTROLE.search(e) or not _EMAIL.fullmatch(e):
        raise _Recusa("E-mail inválido.")
    return e


def _nome_valido(nome: str) -> str:
    n = " ".join((nome or "").split())
    if not n or len(n) > NOME_MAX or _CONTROLE.search(n):
        raise _Recusa(f"Nome inválido (1 a {NOME_MAX} caracteres).")
    return n


def _mostrar_fator(segredo: bytes, conta: str, saida: TextIO) -> None:
    """QR de terminal + chave para digitar à mão, só na saída padrão. A URI otpauth nunca é impressa (vai dentro do QR)."""
    saida.write("\nCadastre o app autenticador (Google Authenticator, Authy, 1Password...) lendo o QR abaixo.\n\n")
    try:
        segno.make(totp.uri_otpauth(segredo, conta), error="m").terminal(out=saida, compact=True)
    except UnicodeEncodeError:
        saida.write("(Este terminal não mostra o QR. Use a chave abaixo.)\n")
    b32 = base64.b32encode(segredo).decode("ascii").rstrip("=")
    saida.write(f"\nSe não conseguir ler o QR, digite a chave à mão no app (tipo: baseado em tempo).\nChave para digitar: {b32}\n\n")


def _relogio() -> float:
    """Relógio de verdade; o `main` usa um relógio fixo quando os testes injetam `agora`."""
    return time.time()


def _confirmar_app(segredo: bytes, entrada: Callable[[str], str], relogio: Callable[[], float]) -> int:
    """Pede um código atual (até 3 tentativas) e devolve o passo que bateu. Sem acerto: recusa.

    O instante é lido DEPOIS de cada código digitado (QA-069): quem lê o QR e abre o app leva dezenas de segundos."""
    for _ in range(TENTATIVAS_CODIGO):
        codigo = (entrada("Digite o código de 6 dígitos que o app mostra agora: ") or "").strip()
        passo = totp.verificar(segredo, codigo, relogio(), 0)
        if passo is not None:
            return passo
    raise _Recusa("Código do app incorreto. Nada foi gravado.")


def _mostrar_codigos(codigos: list[str], saida: TextIO) -> None:
    saida.write(
        "\nCódigos de recuperação (cada um vale uma vez). Anote em lugar seguro: ELES NÃO SERÃO MOSTRADOS DE NOVO.\n\n"
    )
    for i, c in enumerate(codigos, 1):
        saida.write(f"  {i:2d}. {c}\n")
    saida.write("\n")


def _ler_senha(senha: Callable[[str], str], email: str, nome: str) -> str:
    a = senha("Senha (12 a 128 caracteres): ")
    b = senha("Repita a senha: ")
    if a != b:
        raise _Recusa("As senhas não são iguais. Nada foi gravado.")
    try:
        ide.validar_senha_nova(a, email, nome)
    except ErroDeNegocio as e:
        raise _Recusa(f"{e.mensagem} Nada foi gravado.") from None
    return a


# --------------------------------------------------------------------------------------------------------------------

def _primeiro_admin(a, banco, entrada, senha, saida, relogio, chave) -> None:
    email, nome = _email_valido(a.email), _nome_valido(a.nome)
    if ide.existe_admin_ativo(banco):
        raise _Recusa("Já existe um Admin ativo. Para quem perdeu o celular, use resetar-fator.")
    pwd = _ler_senha(senha, email, nome)
    senha_hash = hash_senha(pwd)  # scrypt fora da transação (RNF-01)
    del pwd
    equipe_id = "e" + secrets.token_hex(8)
    sal = totp.novo_sal()
    segredo = totp.derivar_segredo(chave, equipe_id, sal)
    _mostrar_fator(segredo, "admin", saida)
    passo = _confirmar_app(segredo, entrada, relogio)
    codigos = totp.gerar_codigos_recuperacao(CODIGOS_DE_RECUPERACAO)
    try:
        ide.criar_primeiro_admin(
            banco, equipe_id=equipe_id, email=email, nome=nome, senha_hash=senha_hash, sal=sal, passo=passo,
            codigos_hash=[totp.hash_codigo_recuperacao(c) for c in codigos], agora=relogio(),  # instante da gravação
        )
    except ErroDeNegocio as e:
        raise _Recusa(f"{e.mensagem} Nada foi gravado.") from None
    saida.write("Primeiro Admin criado.\n")
    _mostrar_codigos(codigos, saida)


def _resetar_fator(a, banco, entrada, saida, relogio, chave) -> None:
    email = _email_valido(a.email)
    membro = ide.membro_ativo_por_email(banco, email)
    if membro is None:
        raise _Recusa("Não há membro ativo com o e-mail informado.")
    sal = totp.novo_sal()
    segredo = totp.derivar_segredo(chave, membro["id"], sal)
    _mostrar_fator(segredo, membro["papel"], saida)
    passo = _confirmar_app(segredo, entrada, relogio)
    codigos = totp.gerar_codigos_recuperacao(CODIGOS_DE_RECUPERACAO)
    try:
        ide.resetar_fator(
            banco, equipe_id=membro["id"], sal=sal, passo=passo,
            codigos_hash=[totp.hash_codigo_recuperacao(c) for c in codigos], agora=relogio(),  # instante da gravação
        )
    except ErroDeNegocio as e:
        raise _Recusa(f"{e.mensagem} Nada foi alterado.") from None
    saida.write("Fator trocado: o app antigo e os códigos antigos não valem mais, e as sessões do membro foram encerradas.\n")
    _mostrar_codigos(codigos, saida)


def _desbloquear(a, banco, saida) -> None:
    email = _email_valido(a.email)
    membro = ide.membro_ativo_por_email(banco, email)
    if membro is None:
        raise _Recusa("Não há membro ativo com o e-mail informado.")
    try:
        ide.desbloquear_conta(banco, equipe_id=membro["id"])
    except ErroDeNegocio as e:
        raise _Recusa(f"{e.mensagem} Nada foi alterado.") from None
    saida.write("Conta desbloqueada: o suporte e a administração voltam a aceitar a entrada dela, de qualquer rede. "
                "O app autenticador, os códigos de recuperação e as sessões não mudaram.\n")


def _semente_exemplo(banco: Banco | None, saida: TextIO, ambiente: str | None, store, hoje) -> None:
    """Q-11. Não usa a chave do TOTP. A recusa de produção vem ANTES de abrir (e migrar) o banco."""
    from app.equipe import semente

    cfg = get_settings()
    if (ambiente or cfg.orbita_env) == "production":
        raise _Recusa("A semente de exemplo não roda com ORBITA_ENV=production. Nada foi gravado.")
    arquivo = None
    if store is None:
        if not cfg.asaas_sim_enabled:
            raise _Recusa("A semente usa a simulação do Asaas: defina ASAAS_SIM_ENABLED=true (só no desenvolvimento).")
        from pathlib import Path

        from app.asaas_sim.store import Store

        store = Store()
        arquivo = str(Path(cfg.database_path).with_suffix("")) + "-asaas-sim.json"
        store.carregar(arquivo)
    b = _abrir_banco(banco)
    try:
        contas = semente.aplicar(b, store, hoje, (lambda: store.salvar(arquivo)) if arquivo else None)
    except semente.Recusa as e:
        raise _Recusa(f"{e}") from None
    saida.write("Semente de exemplo criada (dados fictícios; sem senha, ninguém entra nestas contas):\n")
    for c in contas:
        saida.write(f"  {c['email']}  {c['id']}  ({c['chave']})\n")


def main(argv: list[str] | None = None, *, banco: Banco | None = None, entrada: Callable[[str], str] = input,
         senha: Callable[[str], str] = getpass.getpass, saida: TextIO | None = None, erro: TextIO | None = None,
         agora: float | None = None, chave: str | None = None, ambiente: str | None = None, store=None,
         hoje=None) -> int:
    saida = saida if saida is not None else sys.stdout
    erro = erro if erro is not None else sys.stderr
    try:
        args = _parser(erro).parse_args(argv if argv is not None else sys.argv[1:])
    except SystemExit as e:
        return int(e.code or 0)
    relogio: Callable[[], float] = _relogio if agora is None else (lambda: agora)
    try:
        if args.comando == "semente-exemplo":
            _semente_exemplo(banco, saida, ambiente, store, hoje)
            return 0
        chave_ok = _chave_do_ambiente(chave)  # antes de abrir o banco ou pedir qualquer coisa
        b = _abrir_banco(banco)
        if args.comando == "primeiro-admin":
            _primeiro_admin(args, b, entrada, senha, saida, relogio, chave_ok)
        elif args.comando == "desbloquear":
            _desbloquear(args, b, saida)
        else:
            _resetar_fator(args, b, entrada, saida, relogio, chave_ok)
    except _Recusa as e:
        erro.write(f"{e}\n")
        return 1
    except (EOFError, KeyboardInterrupt):
        erro.write("Interrompido. Nada foi gravado.\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
