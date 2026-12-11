"""App da API da equipe: `uvicorn app.equipe.main:create_equipe_app --factory --port 8001` (em `api/`).

Processo separado da API do cliente (decisão de 30/11/2026, por segurança): nenhuma rota da equipe existe no
processo que atende o site, e esta API só aceita as origens `SUPORTE_URL` e `ADMIN_URL`. Os dois processos usam o
mesmo banco SQLite (WAL e busy_timeout aguentam dois processos escrevendo pouco) e a mesma camada de serviços.
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import migracoes
from app.asaas.client import AsaasClient, criar_cliente_asaas
from app.config import get_settings, problemas_da_equipe
from app.db import Banco
from app.equipe.rotas import instalar_rotas
from app.equipe.rotas_auditoria import instalar_rotas_auditoria
from app.equipe.rotas_clientes import instalar_rotas_clientes
from app.equipe.rotas_reembolsos import instalar_rotas_reembolsos
from app.erros import instalar_handlers
from app.http_seguranca import CabecalhosDeSeguranca, ConfereOrigem, LimiteDeCorpo
from app.servicos.base import ErroDeNegocio


# PLAN-010 F0-T5; PLAN-014 C8 (D-12): o resgate do bilhete de troca de área é público por desenho (quem autentica é o bilhete no corpo).
ROTAS_PUBLICAS: frozenset[str] = frozenset(
    {"GET /saude", "POST /equipe/v1/sessao", "DELETE /equipe/v1/sessao", "POST /equipe/v1/sessao/area/resgate"})


def create_equipe_app(banco: Banco | None = None, asaas: AsaasClient | None = None) -> FastAPI:
    s = get_settings()
    erros = problemas_da_equipe(s)
    if erros:
        raise RuntimeError("Configuração insegura da API da equipe:\n- " + "\n- ".join(erros))
    # Sem /docs nem /openapi.json, nem no desenvolvimento: o mapa das rotas da equipe não fica exposto.
    app = FastAPI(title="API da equipe da Órbita", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.banco = banco or Banco(s.database_path)
    app.state.asaas = asaas or criar_cliente_asaas(s)  # PLAN-015 C4 (L-01): a mesma fábrica, que falha fechada com endereço fora da lista
    with app.state.banco.trava:
        migracoes.aplicar(app.state.banco.con)
    origens = [s.suporte_url, s.admin_url]
    app.add_middleware(LimiteDeCorpo, maximo=64 * 1024)
    app.add_middleware(ConfereOrigem, permitidas=set(origens), exigir_origem=True)  # só o navegador fala com a equipe (F1-T6)
    app.add_middleware(
        CORSMiddleware, allow_origins=origens, allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["content-type", "idempotency-key"],  # `x-motivo` saiu (D-08): o motivo vai no corpo; PLAN-012: chave da decisão
    )
    # Por último = mais por fora: os cabeçalhos de segurança valem até para o preflight do CORS, que o CORSMiddleware
    # responde sozinho (200 e 400 "Disallowed CORS origin") sem chamar o resto da pilha (ARES-QA-076).
    app.add_middleware(CabecalhosDeSeguranca, hsts=s.orbita_env == "production")

    @app.middleware("http")
    async def fora_dos_buscadores(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
        resp.headers["Cache-Control"] = "no-store"  # nada da equipe fica em cache (sessão, perfil, erros)
        return resp

    @app.exception_handler(ErroDeNegocio)
    async def erro_de_negocio(_: Request, e: ErroDeNegocio):
        return JSONResponse({"detail": {"codigo": e.codigo, "mensagem": e.mensagem}}, status_code=e.status)

    instalar_handlers(app)  # PLAN-010 F0-T3

    @app.get("/saude")
    def saude():
        return {"ok": True}

    instalar_rotas(app)  # /equipe/v1: sessão, reautenticar, eu (PLAN-010 F1-T6); `GET /equipe/eu` saiu (DN-08)

    instalar_rotas_clientes(app)  # PLAN-012 C3: /equipe/v1/clientes (busca, ficha, documento, encerrar sessões)

    instalar_rotas_reembolsos(app)  # PLAN-012 C5: /equipe/v1/reembolsos (fila e detalhe, só leitura)

    instalar_rotas_auditoria(app)  # PLAN-014 C4: /equipe/v1/auditoria (lista, opções e conferência da cadeia, só Admin no admin.)

    return app

