"""Configuração da API da Órbita, lida do ambiente ou de api/.env."""
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ARES-SEC-006: onde a API roda. O padrão é produção (o lado seguro); o desenvolvimento declara
    # ORBITA_ENV=development (.claude/launch.json, api/.env.example e os testes). Antes, "produção" era deduzida do
    # COOKIE_SECURE, e bastava COOKIE_SECURE=false para a simulação (acesso sem pagar) subir num servidor público.
    orbita_env: Literal["development", "production"] = "production"
    # Asaas: hoje a simulação local; depois, o sandbox ou a produção do Asaas.
    asaas_base_url: str = "http://127.0.0.1:8000/asaas-sim/v3"
    asaas_api_key: str = "$aact_hmlg_simulacao_orbita"
    # Item 17 (S1): desligada por padrão. Ligue só no desenvolvimento (ASAAS_SIM_ENABLED=true).
    asaas_sim_enabled: bool = False
    # PLAN-015 C7 (P2): só na simulação. Cadastra o webhook da Órbita já "interrompido" (como o Asaas faz depois de falhas seguidas): a simulação
    # gera os eventos mas não os entrega, para conferir a consulta de reserva (Portal e rotina). Sem efeito fora da simulação.
    asaas_sim_webhook_pausado: bool = False
    # Token que o Asaas manda no cabeçalho asaas-access-token de cada webhook (32 a 255 caracteres).
    asaas_webhook_token: str = "orbita-simulacao-token-do-webhook-0001"
    # Endereço público desta API, usado para cadastrar o webhook (/webhooks/asaas).
    api_public_url: str = "http://127.0.0.1:8000"
    # Banco SQLite com assinantes, assinaturas e eventos recebidos.
    database_path: str = "orbita.db"
    # Conta e login (etapa 7a).
    # Endereço do site, liberado no CORS com cookies (o site chama a API do navegador).
    site_url: str = "http://localhost:4321"
    # Cookies só por HTTPS. Ligue em produção.
    cookie_secure: bool = False
    # Só em desenvolvimento: devolve o código de 6 dígitos na resposta (não há provedor de e-mail ainda).
    auth_codigo_na_resposta: bool = False
    # Envio do código (2FA) por e-mail. Sem smtp_host, o código vai para o log da API.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_ssl: bool = False  # true para a porta 465 (SSL direto); false usa STARTTLS
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Órbita <nao-responda@orbitafiscal.com.br>"
    # Item 26: para onde vão as mensagens de planos empresariais (e-mail da Órbita, a confirmar).
    contato_email: str = "contato@orbitafiscal.com.br"
    # Item 40: segredo que o servidor MCP da Órbita manda no cabeçalho X-Orbita-Servidor ao avisar que o plugin
    # de um assinante fez uma pergunta (POST /plugin/uso). Vazio = rota desligada. Mínimo de 32 caracteres.
    plugin_servidor_token: str = ""
    # Passo 7 da preparação: a API da equipe (processo separado) só aceita estas duas origens.
    suporte_url: str = "http://localhost:4322"
    admin_url: str = "http://localhost:4323"
    # PLAN-009 (DN-15): o plano Demo nasce DESLIGADO. Só o dono liga (DEMO_HABILITADO=true no api/.env, junto com
    # PUBLIC_DEMO_HABILITADO no build do site).
    demo_habilitado: bool = False
    # PLAN-009 (DN-10, RNF-03): chave secreta do HMAC-SHA-256 que marca "este e-mail já usou o Demo". Só em api/.env,
    # mínimo de 32 caracteres, criada pelo dono; nunca no repositório nem em log. Vazia = o Demo não ativa.
    antiabuso_chave: str = ""
    # PLAN-010 (DN-02, RNF-04): chave do HMAC que deriva o segredo TOTP de cada pessoa da equipe. Só em api/.env, mínimo
    # de 32 caracteres, criada pelo dono; nunca no repositório nem em log. Trocar a chave obriga a recadastrar os apps.
    equipe_chave_totp: str = ""
    # PLAN-010 (DN-07): faixas de IP (CIDR, separadas por vírgula) que podem entrar na área `admin.`. Vazio = sem filtro
    # (só no desenvolvimento; em produção é obrigatório).
    admin_ips: str = ""
    # PLAN-010 (DN-09, DN-12): limites do login da equipe, guardados no banco.
    equipe_limite_conta: int = 5  # tentativas por conta na janela; a que chega ao limite bloqueia a conta
    equipe_limite_ip: int = 20  # tentativas por IP na janela
    # ARES-SEC-046: o bloqueio vale por conta + área + REDE de origem (/24, /64). Este teto soma as redes de uma conta+área na
    # janela e SÓ AVISA os Admins por e-mail (um por janela); nunca bloqueia (mesmo desenho da ARES-SEC-020 do cliente).
    equipe_alerta_conta: int = 20
    # ARES-SEC-047: tentativas com a senha certa e o segundo fator recusado, por conta + área, somando TODAS as redes, na janela.
    # Ao chegar aqui a conta+área é trancada em todas as redes por `equipe_bloqueio_s`.
    equipe_limite_fator: int = 10
    equipe_janela_s: int = 900
    equipe_bloqueio_s: int = 900
    equipe_retencao_tentativas_dias: int = 30


# Valores de exemplo que estão no repositório: em produção, nenhum deles pode ser usado.
TOKEN_WEBHOOK_EXEMPLO = "orbita-simulacao-token-do-webhook-0001"
CHAVE_SIMULACAO = "$aact_hmlg_simulacao_orbita"
ANTIABUSO_CHAVE_MIN = 32  # PLAN-009: tamanho mínimo da chave do HMAC da marca do Demo
EQUIPE_CHAVE_TOTP_MIN = 32  # PLAN-010: tamanho mínimo da EQUIPE_CHAVE_TOTP
# PLAN-010: chave FALSA, só para os testes (tests/conftest.py a põe no ambiente). Fica pública no repositório: por isso
# `problemas_da_equipe` a recusa em produção.
CHAVE_TOTP_TESTE = "chave-totp-FALSA-so-para-testes-0123456789-abcdef"


def _local(url: str) -> bool:
    return (urlsplit(url).hostname or "") in ("localhost", "127.0.0.1", "::1")


URL_SANDBOX_ASAAS = "https://api-sandbox.asaas.com/v3"
URL_PRODUCAO_ASAAS = "https://api.asaas.com/v3"
PREFIXO_CHAVE_SANDBOX = "$aact_hmlg_"


def _partes_da_url(url: str):
    """urlsplit que não levanta (porta inválida etc.): None se a URL não dá para ler."""
    try:
        p = urlsplit(url)
        _ = p.port  # valida a porta
        return p
    except ValueError:
        return None


def _e_url_exata(url: str, esquema: str, host: str, caminho: str, porta_livre: bool = False) -> bool:
    """Só esta forma: esquema, host e caminho exatos; sem usuário/senha, query, fragmento; porta só a padrão (ou, na simulação, qualquer 1..65535)."""
    p = _partes_da_url(url.strip())
    if p is None or p.scheme != esquema or p.hostname != host or "@" in p.netloc:
        return False
    if p.query or p.fragment or p.path.rstrip("/") != caminho:
        return False
    if porta_livre:
        return p.port is not None and 1 <= p.port <= 65535
    return p.port is None


def endereco_asaas_permitido(s: "Settings") -> bool:
    if s.asaas_sim_enabled:
        return _e_url_exata(s.asaas_base_url, "http", "127.0.0.1", "/asaas-sim/v3", porta_livre=True)
    return _e_url_exata(s.asaas_base_url, "https", "api-sandbox.asaas.com", "/v3")


def ambiente_asaas(s: "Settings") -> str:
    """"simulacao", "sandbox" ou "producao" (nunca a URL)."""
    if s.asaas_sim_enabled:
        return "simulacao"
    return "producao" if _e_url_exata(s.asaas_base_url, "https", "api.asaas.com", "/v3") else "sandbox"


def avisos_do_asaas(s: "Settings") -> list[str]:
    """Avisos (não recusam): o formato do prefixo da chave ainda não foi confirmado no sandbox (PLAN-016)."""
    if not s.asaas_sim_enabled and ambiente_asaas(s) == "sandbox" and not s.asaas_api_key.startswith(PREFIXO_CHAVE_SANDBOX):
        return [f"ASAAS_API_KEY não começa com {PREFIXO_CHAVE_SANDBOX} (prefixo da chave do sandbox; formato a confirmar): confira se a chave é do sandbox."]
    return []


def problemas_do_asaas(s: "Settings") -> list[str]:
    """PLAN-015 C4 (L-01): tudo o que o cliente do Asaas exige da configuração, para os TRÊS processos (API do cliente, da equipe e rotinas).
    Lista vazia = pode criar o cliente. Nenhuma mensagem repete a URL, a chave ou o token."""
    erros = []
    if s.asaas_sim_enabled:
        if s.orbita_env == "production":
            erros.append("ASAAS_SIM_ENABLED=true em produção (ORBITA_ENV=production): a simulação daria acesso sem pagar.")
        if s.cookie_secure:
            erros.append("ASAAS_SIM_ENABLED=true com COOKIE_SECURE=true: a simulação do Asaas não pode rodar em produção.")
        if not (_local(s.site_url) and _local(s.api_public_url)):
            erros.append("ASAAS_SIM_ENABLED=true com SITE_URL ou API_PUBLIC_URL fora de localhost: a simulação é só para a máquina local.")
        if not endereco_asaas_permitido(s):
            erros.append("ASAAS_BASE_URL fora da lista com a simulação ligada: só http://127.0.0.1:<porta>/asaas-sim/v3.")
        return erros
    if ambiente_asaas(s) == "producao":
        erros.append("ASAAS_BASE_URL é o Asaas de produção: Asaas de produção só no PLAN-021.")
    elif not endereco_asaas_permitido(s):
        erros.append(f"ASAAS_BASE_URL fora da lista: sem a simulação, só {URL_SANDBOX_ASAAS} (sem usuário, porta, caminho extra ou outro host).")
    if s.asaas_webhook_token == TOKEN_WEBHOOK_EXEMPLO or len(s.asaas_webhook_token) < 32:
        erros.append("ASAAS_WEBHOOK_TOKEN é o de exemplo (ou tem menos de 32 caracteres): gere um segredo próprio.")
    if s.asaas_api_key == CHAVE_SIMULACAO:
        erros.append("ASAAS_API_KEY é a chave da simulação: use a chave do Asaas (sandbox ou produção).")
    return erros


def problemas_de_producao(s: "Settings") -> list[str]:
    """Configurações perigosas (docs/backend-e-seguranca.md, S1, S2 e S4; ARES-SEC-006). Lista vazia = pode subir.

    - Em produção (ORBITA_ENV=production, o padrão): simulação proibida e COOKIE_SECURE obrigatório.
    - Em qualquer ambiente: a simulação só roda com o site e a API em localhost (nunca num endereço público).
    - Em qualquer ambiente: Demo ligado exige ANTIABUSO_CHAVE de 32 caracteres ou mais (PLAN-009).
    - Sem a simulação (Asaas de verdade): exige token do webhook e chave próprios, e o código do 2FA fora da resposta.
    """
    erros = []
    erros.extend(problemas_do_asaas(s))  # PLAN-015 C4: endereço, simulação, chave e token do webhook (os mesmos da fábrica do cliente)
    if s.orbita_env == "production":
        if not s.cookie_secure:
            erros.append("COOKIE_SECURE=false em produção (ORBITA_ENV=production): o cookie da sessão precisa de HTTPS.")
        if not s.smtp_host:
            # ARES-QA-007 (S4): sem SMTP, o código do 2FA vai para o log da API, onde quem lê o log entra na conta.
            erros.append("SMTP_HOST vazio em produção (ORBITA_ENV=production): o código do 2FA iria para o log em vez do e-mail.")
    if s.demo_habilitado and len(s.antiabuso_chave) < ANTIABUSO_CHAVE_MIN:
        # PLAN-009: a marca do Demo é um HMAC com esta chave; sem chave forte, qualquer um refaria a marca de um e-mail.
        erros.append(f"DEMO_HABILITADO=true com ANTIABUSO_CHAVE vazia ou com menos de {ANTIABUSO_CHAVE_MIN} caracteres: crie uma chave própria.")
    if not s.asaas_sim_enabled:
        if s.plugin_servidor_token and len(s.plugin_servidor_token) < 32:
            erros.append("PLUGIN_SERVIDOR_TOKEN tem menos de 32 caracteres: gere um segredo maior.")
        if s.auth_codigo_na_resposta:
            erros.append("AUTH_CODIGO_NA_RESPOSTA=true fora da simulação: o código do 2FA não pode ir na resposta.")
    return erros


def problemas_da_equipe(s: "Settings") -> list[str]:
    """Configuração perigosa da API da equipe (admin.md, seção 2). Lista vazia = pode subir."""
    erros = []
    from urllib.parse import urlsplit as _u

    urls = {"SUPORTE_URL": s.suporte_url, "ADMIN_URL": s.admin_url}
    nos = {k: (_u(v).scheme, (_u(v).hostname or "")) for k, v in urls.items()}
    if s.suporte_url.rstrip("/").lower() == s.admin_url.rstrip("/").lower():
        erros.append("SUPORTE_URL e ADMIN_URL iguais: cada área precisa do próprio endereço (e do próprio cookie).")
    if s.site_url.rstrip("/").lower() in {u.rstrip("/").lower() for u in urls.values()}:
        erros.append("SITE_URL igual a uma área da equipe: o site do cliente não pode ser origem da API da equipe.")
    if s.orbita_env == "production":
        for k, (esquema, host) in nos.items():
            if esquema != "https":
                erros.append(f"{k} sem https em produção: o cookie __Host- da equipe exige HTTPS.")
            if host in ("localhost", "127.0.0.1", "::1"):
                erros.append(f"{k} aponta para localhost em produção.")
    # PLAN-010 F1-T4 (RNF-04, DN-07). Chave TOTP: se existir, tem de ter 32 caracteres ou mais (em qualquer ambiente);
    # vazia só vale no desenvolvimento (o login com app autenticador fica indisponível); a chave de teste, que está no
    # repositório, é recusada em produção.
    chave = s.equipe_chave_totp
    faixas = [f.strip() for f in s.admin_ips.split(",") if f.strip()]
    if chave and len(chave) < EQUIPE_CHAVE_TOTP_MIN:
        erros.append(f"EQUIPE_CHAVE_TOTP com menos de {EQUIPE_CHAVE_TOTP_MIN} caracteres: crie uma chave maior.")
    if s.orbita_env == "production":
        if not chave:
            erros.append("EQUIPE_CHAVE_TOTP vazia em produção: sem ela ninguém da equipe consegue entrar.")
        if chave == CHAVE_TOTP_TESTE:
            erros.append("EQUIPE_CHAVE_TOTP é a chave de teste do repositório: crie uma chave própria.")
        if not s.cookie_secure:
            erros.append("COOKIE_SECURE=false em produção (ORBITA_ENV=production): o cookie da equipe precisa de HTTPS.")
        if not s.smtp_host:
            erros.append("SMTP_HOST vazio em produção: os avisos de bloqueio e de código de recuperação não sairiam.")
        if not faixas:  # ARES-QA-080: só separadores (",", ", ,") também é vazio; rede.ip_permitido deixaria todo IP passar
            erros.append("ADMIN_IPS vazio em produção: informe as faixas de IP que podem entrar na administração.")
    if faixas:
        import ipaddress

        for faixa in faixas:
            try:
                ipaddress.ip_network(faixa, strict=False)
            except ValueError:
                erros.append("ADMIN_IPS tem uma faixa inválida (use CIDR, por exemplo 203.0.113.0/24, separadas por vírgula).")
                break
    for nome, valor in (("EQUIPE_LIMITE_CONTA", s.equipe_limite_conta), ("EQUIPE_LIMITE_IP", s.equipe_limite_ip),
                        ("EQUIPE_JANELA_S", s.equipe_janela_s), ("EQUIPE_BLOQUEIO_S", s.equipe_bloqueio_s),
                        ("EQUIPE_RETENCAO_TENTATIVAS_DIAS", s.equipe_retencao_tentativas_dias)):
        if valor < 1:
            erros.append(f"{nome} precisa ser 1 ou mais.")
    if s.equipe_limite_fator < 1:  # ARES-SEC-047: tentativas com a senha certa e o segundo fator recusado, somando as redes
        erros.append("EQUIPE_LIMITE_FATOR precisa ser 1 ou mais.")
    if s.equipe_alerta_conta < 1:
        erros.append("EQUIPE_ALERTA_CONTA precisa ser 1 ou mais.")
    elif s.equipe_alerta_conta < s.equipe_limite_conta:
        erros.append("EQUIPE_ALERTA_CONTA precisa ser igual ou maior que EQUIPE_LIMITE_CONTA (o aviso soma as redes).")
    return erros


@lru_cache
def get_settings() -> Settings:
    return Settings()
