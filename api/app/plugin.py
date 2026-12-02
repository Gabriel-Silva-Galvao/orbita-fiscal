"""Download do plugin (item 6 da rodada de testes, 25/11/2026).

O plugin real ainda não existe: depende do servidor MCP e do formato aceito pela loja do Claude
(docs/planejamento.md). Até lá, a API entrega um zip de DEMONSTRAÇÃO com o mesmo fluxo que o real vai ter:

  POST /plugin/link            (sessão + assinatura com acesso) -> 201 {url, expira_em, arquivo}
                                                                  | 401 sem sessão | 403 sem_acesso
  GET  /plugin/baixar/{token}  -> 200 application/zip (attachment) | 404 link desconhecido | 410 link expirado

Item 40 (26/11/2026): status do plugin, "Ativo" = plano com acesso e plugin já conectado ao menos uma vez.

  POST /plugin/uso               (servidor MCP; cabeçalho X-Orbita-Servidor = PLUGIN_SERVIDOR_TOKEN)
                                 {email, ia?} -> 204 | 401 segredo errado | 404 conta desconhecida | 503 rota desligada
  GET  /plugin/status            (sessão) -> 200 {ativo, plano_ativo, conectado, primeira, ultima, ia}
  POST /plugin/simular-conexao   (sessão; só com ASAAS_SIM_ENABLED=true) -> 204, para testar sem o servidor MCP

PLAN-009 (credencial por plano e limite de aparelhos; formato de erro `{codigo, descricao}`):
  POST /plugin/acesso                (servidor MCP) {token, ia?} -> 200 {plano, recursos, expira_em, aparelho_id}
  POST /plugin/credenciais/renovar   (servidor MCP) {token} -> 200 {token, expira_em}
  GET  /plugin/aparelhos             (sessão) -> 200 {limite, usados, aparelhos}
  DELETE /plugin/aparelhos/{id}      (sessão) -> 204 | 404 | 429 muitas_desconexoes
  /plugin/link e /plugin/status valem para plano pago com acesso OU Demo vigente (acesso_plugin.plano_efetivo).
  /plugin/uso está OBSOLETA (só conta perguntas; o acesso é decidido por /plugin/acesso).

O link vale 15 minutos e pode ser usado mais de uma vez nesse prazo (um download interrompido pode ser
retomado). O token é aleatório e guardado só como SHA-256. Quando o plugin real existir, troque `montar_zip`
pelo arquivo publicado; o resto do fluxo continua igual.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import secrets
import time
import zipfile
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import JSONResponse, Response

from app.auth import usuario_logado
from app.billing import tem_acesso  # noqa: F401  (reexportado para quem importava de app.plugin)
from app.config import get_settings
from app.servicos import acesso_plugin
from app.servicos.acesso_plugin import ErroLimiteDeAparelhos
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.plugin import IAS, registrar_conexao, resumo_de_uso  # noqa: F401  (passo 3: as regras moram no serviço)

VALIDADE = 15 * 60
VERSAO = "0.0.0-demo"
ARQUIVO = f"orbita-plugin-{VERSAO}.zip"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS plugin_conexoes (
    usuario_id  TEXT PRIMARY KEY,
    primeira    REAL NOT NULL,
    ultima      REAL NOT NULL,
    ia          TEXT
);
-- Uso por IA: cada pergunta que o servidor MCP registra soma aqui (para o suporte e o pedido de reembolso).
CREATE TABLE IF NOT EXISTS plugin_uso_ia (
    usuario_id  TEXT NOT NULL,
    ia          TEXT NOT NULL,
    perguntas   INTEGER NOT NULL DEFAULT 0,
    primeira    REAL NOT NULL,
    ultima      REAL NOT NULL,
    PRIMARY KEY (usuario_id, ia)
);
-- Histórico de downloads do plugin (a tabela de links é limpa quando eles vencem).
CREATE TABLE IF NOT EXISTS plugin_downloads_feitos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id  TEXT NOT NULL,
    quando      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS downloads (
    token_hash  TEXT PRIMARY KEY,
    usuario_id  TEXT NOT NULL,
    expira      REAL NOT NULL,
    criado      REAL NOT NULL
);
"""

README = """# Órbita: plugin de demonstração

Este arquivo é uma DEMONSTRAÇÃO. Ele não instala nada no Claude e não consulta nenhuma base.

O plugin real da Órbita liga o Claude à base de legislação e jurisprudência brasileira, pelo servidor MCP
da Órbita. Ele será publicado quando o servidor estiver no ar; a página Instalar avisa quando a versão
real estiver disponível.

Conteúdo deste pacote:
- .claude-plugin/plugin.json: exemplo do manifesto que o plugin real terá;
- skills/orbita-pesquisa/SKILL.md: exemplo de como a skill de pesquisa será descrita.

Dúvidas: https://orbitafiscal.com.br/ajuda
"""

MANIFESTO = {
    "name": "orbita",
    "displayName": "Órbita",
    "version": VERSAO,
    "description": "DEMONSTRAÇÃO. Pesquisa de legislação e jurisprudência brasileira, com a fonte, no Claude.",
    "author": {"name": "Órbita"},
}

SKILL = """---
name: orbita-pesquisa
description: DEMONSTRAÇÃO do formato. No plugin real, pesquisa leis, súmulas e julgados na base da Órbita.
---

# Pesquisa na base da Órbita (demonstração)

Este é um exemplo do formato. A versão real chama o servidor MCP da Órbita e devolve cada resposta com a
norma, a súmula ou o julgado de onde saiu.
"""


def _sha(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def montar_zip() -> bytes:
    """Zip de demonstração, montado na memória (não grava nada em disco)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("orbita/README.md", README)
        z.writestr("orbita/.claude-plugin/plugin.json", json.dumps(MANIFESTO, ensure_ascii=False, indent=2))
        z.writestr("orbita/skills/orbita-pesquisa/SKILL.md", SKILL)
    return buf.getvalue()


class Uso(BaseModel):
    email: str = Field(max_length=254)
    ia: str | None = Field(default=None, max_length=20)


class Acesso(BaseModel):
    """Corpo de POST /plugin/acesso (servidor MCP). Só a credencial e a IA; nada de hora, plano ou e-mail vindo de fora."""
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=64)
    ia: str | None = Field(default=None, max_length=20)


class Renovacao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=64)


def _erro_de_negocio(e: ErroDeNegocio) -> JSONResponse:
    """Formato do módulo plugin: `{codigo, descricao}` na raiz (o handler global devolveria `{detail: ...}`). O 409 de
    limite de aparelhos leva a lista na chave `aparelhos`."""
    corpo: dict = {"codigo": e.codigo, "descricao": e.mensagem}
    if isinstance(e, ErroLimiteDeAparelhos):
        corpo["aparelhos"] = e.aparelhos
    return JSONResponse(corpo, status_code=e.status)


def _conferir_servidor(x_orbita_servidor: str | None) -> JSONResponse | None:
    """Função: só o servidor MCP. 503 sem segredo configurado; 401 com segredo ausente ou errado (comparação em bytes, em
    tempo constante: um cabeçalho com caractere fora do ASCII não pode virar 500)."""
    segredo = get_settings().plugin_servidor_token
    if not segredo:
        return JSONResponse({"codigo": "desligada", "descricao": "Rota do servidor MCP desligada."}, status_code=503)
    if not x_orbita_servidor or not hmac.compare_digest(
        x_orbita_servidor.encode("utf-8", "surrogateescape"), segredo.encode("utf-8")
    ):
        return JSONResponse({"codigo": "nao_autorizado", "descricao": "Segredo do servidor inválido."}, status_code=401)
    return None


def criar_router() -> APIRouter:
    r = APIRouter(prefix="/plugin", tags=["Plugin"])

    @r.post("/link", status_code=201)
    def gerar_link(req: Request, u: dict = Depends(usuario_logado)):
        banco = req.app.state.banco
        # PLAN-009: a regra única de acesso (assinatura com acesso OU Demo vigente), não só `tem_acesso`.
        if acesso_plugin.plano_efetivo(banco, u["id"]) is None:
            return JSONResponse(
                {"codigo": "sem_acesso", "descricao": "O download fica disponível com a assinatura ativa."}, status_code=403
            )
        token, agora = secrets.token_urlsafe(32), time.time()
        banco.executar("DELETE FROM downloads WHERE expira < ?", agora)  # limpa links vencidos
        banco.executar("INSERT INTO downloads VALUES (?,?,?,?)", _sha(token), u["id"], agora + VALIDADE, agora)
        expira = datetime.fromtimestamp(agora + VALIDADE, tz=timezone.utc).isoformat()
        return {"url": f"{get_settings().api_public_url}/plugin/baixar/{token}", "expira_em": expira, "arquivo": ARQUIVO, "demonstracao": True}

    @r.get("/baixar/{token}")
    def baixar(token: str, req: Request):
        d = req.app.state.banco.um("SELECT expira, usuario_id FROM downloads WHERE token_hash = ?", _sha(token))
        if not d:
            return JSONResponse({"codigo": "link_invalido", "descricao": "Link de download desconhecido."}, status_code=404)
        if d["expira"] < time.time():
            return JSONResponse({"codigo": "link_expirado", "descricao": "O link expirou. Gere outro na página Instalar."}, status_code=410)
        req.app.state.banco.executar("INSERT INTO plugin_downloads_feitos (usuario_id, quando) VALUES (?, ?)", d["usuario_id"], time.time())
        return Response(
            montar_zip(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{ARQUIVO}"', "Cache-Control": "no-store"},
        )

    @r.post("/uso", status_code=204)
    def uso(dados: Uso, req: Request, x_orbita_servidor: str | None = Header(None)):
        """OBSOLETA (PLAN-009 §5.6): só conta perguntas por e-mail e não dá acesso. A fonte de verdade de acesso é
        `POST /plugin/acesso` (credencial por plano). Sai quando o servidor MCP migrar."""
        recusa = _conferir_servidor(x_orbita_servidor)
        if recusa:
            return recusa
        banco = req.app.state.banco
        u = banco.um("SELECT id, situacao FROM usuarios WHERE email = ?", dados.email.strip().lower())
        if not u:
            return JSONResponse({"codigo": "conta_desconhecida", "descricao": "Conta não encontrada."}, status_code=404)
        if u["situacao"] != "ativa":  # passo 3: o servidor MCP recusa a pergunta de conta suspensa
            return JSONResponse({"codigo": "conta_suspensa", "descricao": "Conta suspensa."}, status_code=403)
        registrar_conexao(banco, u["id"], dados.ia)
        return Response(status_code=204)

    @r.post("/acesso")
    def acesso(dados: Acesso, req: Request, x_orbita_servidor: str | None = Header(None)):
        """Servidor MCP: confere a credencial a cada pergunta (conta ativa, plano efetivo, plano da credencial) e conta a
        pergunta. 200 `{plano, recursos, expira_em, aparelho_id}`; erros no formato `{codigo, descricao}`."""
        recusa = _conferir_servidor(x_orbita_servidor)
        if recusa:
            return recusa
        try:
            return acesso_plugin.validar(req.app.state.banco, dados.token, dados.ia)
        except ErroDeNegocio as e:
            return _erro_de_negocio(e)

    @r.post("/credenciais/renovar")
    def renovar_credencial(dados: Renovacao, req: Request, x_orbita_servidor: str | None = Header(None)):
        """Servidor MCP: rotação da credencial (a antiga morre, nasce outra no mesmo aparelho). O token novo sai uma única
        vez: se a resposta se perder, é preciso nova autorização (não é seguro repetir)."""
        recusa = _conferir_servidor(x_orbita_servidor)
        if recusa:
            return recusa
        try:
            return acesso_plugin.renovar(req.app.state.banco, dados.token)
        except ErroDeNegocio as e:
            return _erro_de_negocio(e)

    @r.get("/aparelhos")
    def aparelhos(req: Request, u: dict = Depends(usuario_logado)):
        """Aparelhos (conexões do plugin) da PRÓPRIA conta; nunca token nem hash."""
        return acesso_plugin.listar_aparelhos(req.app.state.banco, u["id"])

    # `{id:path}`: o roteador casa QUALQUER coisa (inclusive com "/" ou "..") e a validação do Path decide, então um id fora de
    # `[0-9a-f]{1,32}` é sempre 422, nunca um 404 de rota. O OpenAPI continua `/plugin/aparelhos/{id}`.
    @r.delete("/aparelhos/{id:path}", status_code=204)
    def desconectar_aparelho(req: Request, id: str = Path(max_length=32, pattern="^[0-9a-f]+$"), u: dict = Depends(usuario_logado)):
        """Desconecta um aparelho da própria conta. 404 igual para "de outra conta" e "inexistente"; repetir o DELETE de um
        aparelho já liberado também dá 404; 429 depois de 3 desconexões em 30 dias."""
        try:
            acesso_plugin.liberar_aparelho(req.app.state.banco, Ator.cliente(u["id"]), u["id"], id)
        except ErroDeNegocio as e:
            return _erro_de_negocio(e)
        return Response(status_code=204)

    @r.get("/status")
    def status(req: Request, u: dict = Depends(usuario_logado)):
        banco = req.app.state.banco
        efetivo = acesso_plugin.plano_efetivo(banco, u["id"])
        c = banco.um("SELECT primeira, ultima, ia FROM plugin_conexoes WHERE usuario_id = ?", u["id"])
        plano_ativo = efetivo is not None
        corpo = {
            "ativo": plano_ativo and bool(c),
            "plano_ativo": plano_ativo,
            "conectado": bool(c),
            "primeira": c["primeira"] if c else None,
            "ultima": c["ultima"] if c else None,
            "ia": c["ia"] if c else None,
        }
        if plano_ativo:  # aditivo: só quem tem plano efetivo tem vagas de aparelho (limite 0 não faz sentido para quem não tem)
            corpo["aparelhos"] = acesso_plugin.contagem(banco, u["id"])
        return corpo

    @r.post("/simular-conexao", status_code=204)
    def simular_conexao(req: Request, u: dict = Depends(usuario_logado)):
        if not get_settings().asaas_sim_enabled:
            return JSONResponse({"codigo": "indisponivel", "descricao": "Só no ambiente de desenvolvimento."}, status_code=404)
        banco = req.app.state.banco
        if acesso_plugin.plano_efetivo(banco, u["id"]) is not None:
            # Com plano efetivo a conexão nasce como aparelho (o limite vale); o token não sai desta rota (DN-16).
            try:
                acesso_plugin.emitir_credencial(banco, Ator.cliente(u["id"]), u["id"], ia="claude")
            except ErroDeNegocio as e:
                return _erro_de_negocio(e)
        # Sem plano efetivo: comportamento antigo (só a contagem em plugin_conexoes), para a simulação continuar testando
        # o "conectado sem plano ativo".
        registrar_conexao(banco, u["id"], "claude")
        return Response(status_code=204)

    return r
