"""Envio do código de verificação (2FA) por e-mail.

Com SMTP_HOST definido no api/.env, o código vai por SMTP (STARTTLS na porta 587 ou SSL na 465),
em texto e HTML. Sem SMTP_HOST, vai para o log da API: serve para desenvolvimento, junto com
AUTH_CODIGO_NA_RESPOSTA=true, que mostra o código na tela. Usuário e senha do SMTP ficam só no .env.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import getaddresses

from app.config import get_settings

log = logging.getLogger("orbita.email")

ASSUNTO = "Seu código da Órbita: {codigo}"
TEXTO = """Olá,

Seu código de verificação da Órbita é {codigo}.
Ele vale por 10 minutos. Se não foi você que pediu, ignore este e-mail: sem o código, ninguém entra na sua conta.

Equipe Órbita
"""
HTML = """<div style="font-family:Arial,sans-serif;color:#102f31;max-width:480px">
<p>Olá,</p>
<p>Seu código de verificação da Órbita é:</p>
<p style="font-size:32px;letter-spacing:8px;font-weight:bold;color:#10634f;margin:16px 0">{codigo}</p>
<p>Ele vale por 10 minutos. Se não foi você que pediu, ignore este e-mail: sem o código, ninguém entra na sua conta.</p>
<p>Equipe Órbita</p>
</div>"""


def montar(destino: str, codigo: str) -> EmailMessage:
    s = get_settings()
    m = EmailMessage()
    m["Subject"] = ASSUNTO.format(codigo=codigo)
    m["From"] = s.smtp_from
    m["To"] = destino
    m.set_content(TEXTO.format(codigo=codigo))
    m.add_alternative(HTML.format(codigo=codigo), subtype="html")
    return m


def _destinatario_unico(msg: EmailMessage) -> str | None:
    """ARES-SEC-009: o endereço do cabeçalho `To`, se for EXATAMENTE um e passar em `email_valido`; senão None.

    O `send_message(msg)` do smtplib tira os destinatários do cabeçalho; um `To` que vira dois endereços (vírgula, ponto
    e vírgula, encoded-word que o EmailMessage decodifica) mandava a mensagem a um terceiro. Aqui nada disso passa, e o
    envelope (`RCPT TO`) é fixado pelo chamador. Vale para o envio imediato e para a fila, que reenvia por esta função."""
    from app.auth import email_valido  # tardio: auth importa este módulo

    if msg["To"] is None:
        return None
    enderecos = getaddresses([str(msg["To"])])
    if len(enderecos) != 1 or not email_valido(enderecos[0][1]):
        return None
    return enderecos[0][1]


def enviar(msg: EmailMessage) -> bool:
    """Envia pelo SMTP configurado. Devolve False sem SMTP (desenvolvimento), se o destino não for um único endereço
    válido ou se o envio falhar (fica no log)."""
    destino = _destinatario_unico(msg)
    if destino is None:
        # ARES-QA-041 (CWE-532): nenhum endereço de cliente no log.
        log.warning("Destino recusado no envio (ausente, inválido ou mais de um endereço)")
        return False
    s = get_settings()
    if not s.smtp_host:
        return False
    ctx = ssl.create_default_context()
    try:
        if s.smtp_ssl:
            with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=15) as c:
                if s.smtp_user:
                    c.login(s.smtp_user, s.smtp_password)
                c.send_message(msg, to_addrs=[destino])
        else:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as c:
                c.starttls(context=ctx)
                if s.smtp_user:
                    c.login(s.smtp_user, s.smtp_password)
                c.send_message(msg, to_addrs=[destino])
        return True
    except (smtplib.SMTPException, OSError) as e:
        # ARES-QA-041: só o tipo da falha, sem `exc_info`: o texto de `SMTPRecipientsRefused` e o traceback levam o endereço.
        # Quem tem o id da fila (`servicos/emails.py`) registra a falha com o id e o tipo do e-mail.
        log.error("Falha ao enviar e-mail pelo SMTP (%s)", type(e).__name__)
        return False


_ENVIAR_ORIGINAL = enviar

AVISO_EMAIL = """Olá,

O e-mail de acesso da sua conta na Órbita acabou de ser trocado para {novo}.
A partir de agora, o login e os códigos de verificação vão para o endereço novo.

Se não foi você, responda a este e-mail ou escreva para {suporte} o quanto antes: vamos recuperar a conta.

Equipe Órbita
"""


def avisar_troca_de_email(antigo: str, novo: str, banco=None) -> None:
    """ARES-SEC-017: depois da troca, avisa o endereço ANTIGO. Sem SMTP (desenvolvimento), o aviso fica no log."""
    s = get_settings()
    msg = texto_simples(antigo, "O e-mail da sua conta na Órbita foi trocado", AVISO_EMAIL.format(novo=novo, suporte=s.contato_email),
                        responder_para=s.contato_email)
    if banco is not None:  # passo 5: pela fila, com nova tentativa
        from app.servicos import emails

        if not emails.enviar_agora(banco, msg, "aviso_troca_email"):
            log.warning("Aviso de troca de e-mail na fila (SMTP_HOST vazio ou falha no envio)")
        return
    if not enviar(msg):
        log.warning("Aviso de troca de e-mail não enviado: SMTP_HOST vazio ou falha no envio")


def texto_simples(destino: str, assunto: str, texto: str, responder_para: str | None = None) -> EmailMessage:
    m = EmailMessage()
    m["Subject"] = assunto
    m["From"] = get_settings().smtp_from
    m["To"] = destino
    if responder_para:
        m["Reply-To"] = responder_para
    m.set_content(texto)
    return m


def enviar_codigo(destino: str, codigo: str) -> None:
    if not get_settings().smtp_host:
        # Só chega aqui em desenvolvimento: `problemas_de_producao` (config.py) recusa SMTP_HOST vazio em produção. Sem o endereço.
        log.warning("Código de verificação %s (SMTP_HOST vazio: e-mail não enviado)", codigo)
        return
    # Se o envio falhar, não derruba o login: a pessoa pode pedir o reenvio. O erro fica no log, sem o código.
    enviar(montar(destino, codigo))
