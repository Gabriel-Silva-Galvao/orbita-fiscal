"""API da Órbita (Python/FastAPI).

- /auth: conta, login com código por e-mail e sessão (etapa 7a).
- /billing e /webhooks/asaas: cobrança da Órbita e liberação do acesso (etapa 4).
- /asaas-sim: simulação do Asaas, enquanto não há conta (etapa 3).
Rodar: uvicorn app.main:app --reload --port 8000 (dentro de api/).
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import alertas, auth, billing, contato, migracoes, plugin
from app.asaas.client import AsaasClient, criar_cliente_asaas
from app.asaas_sim.router import criar_router, erro
from app.asaas_sim.store import SimError, Store
from app.config import ambiente_asaas, get_settings, problemas_de_producao
from app.db import Banco
from app.http_seguranca import CabecalhosDeSeguranca, ConfereOrigem, LimiteDeCorpo
from app.erros import instalar_handlers
from app.servicos.base import ErroDeNegocio

# Eventos que a Órbita assina no webhook do Asaas.
EVENTOS_WEBHOOK = [
    "PAYMENT_CREATED",
    "PAYMENT_CONFIRMED",
    "PAYMENT_RECEIVED",
    "PAYMENT_OVERDUE",
    "PAYMENT_REFUNDED",
    "PAYMENT_PARTIALLY_REFUNDED",
    "PAYMENT_CHARGEBACK_REQUESTED",
    "PAYMENT_REPROVED_BY_RISK_ANALYSIS",
    "PAYMENT_DELETED",
    "SUBSCRIPTION_DELETED",
    "SUBSCRIPTION_INACTIVATED",
]



def create_app(store: Store | None = None, banco: Banco | None = None, asaas: AsaasClient | None = None) -> FastAPI:
    settings = get_settings()
    # Item 17: a API se recusa a subir com configuração perigosa (simulação em produção, segredos de exemplo).
    erros = problemas_de_producao(settings)
    if erros:
        raise RuntimeError("Configuração insegura da API:\n- " + "\n- ".join(erros))
    # ARES-QA-005 (S6): em produção, sem /docs, /redoc e /openapi.json (o mapa de todas as rotas fica só no desenvolvimento).
    dev = settings.orbita_env == "development"
    app = FastAPI(
        title="API da Órbita", version="0.2.0",
        docs_url="/docs" if dev else None, redoc_url="/redoc" if dev else None, openapi_url="/openapi.json" if dev else None,
    )
    app.state.banco = banco or Banco(settings.database_path)
    with app.state.banco.trava:
        migracoes.aplicar(app.state.banco.con)  # passo 1 da preparação: versões numeradas do esquema
    # Segurança (26/11/2026): nenhum pedido passa de 64 KB (os maiores, webhook do Asaas e contato, ficam bem abaixo).
    app.add_middleware(LimiteDeCorpo, maximo=64 * 1024)
    app.add_middleware(ConfereOrigem, permitidas={settings.site_url})
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.site_url],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )
    # Por último = mais por fora: os cabeçalhos de segurança valem até para o preflight do CORS, que o CORSMiddleware
    # responde sozinho (200 e 400 "Disallowed CORS origin") sem chamar o resto da pilha (ARES-QA-082).
    app.add_middleware(CabecalhosDeSeguranca, hsts=settings.cookie_secure)
    app.state.asaas = asaas or criar_cliente_asaas(settings)  # PLAN-015 C4: fábrica única, falha fechada

    # Passo 2 da preparação: erro das regras de negócio (app/servicos) vira a mesma resposta das HTTPException de antes.
    @app.exception_handler(ErroDeNegocio)
    async def _erro_de_negocio(_: Request, exc: ErroDeNegocio) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": {"codigo": exc.codigo, "mensagem": exc.mensagem}})

    @app.exception_handler(SimError)
    async def _sim_error(_: Request, exc: SimError) -> JSONResponse:
        return erro(exc.status, exc.code, exc.description)

    instalar_handlers(app)  # PLAN-010 F0-T3: 422 sem ecoar valores, HTTPException e 500 no formato {detail:{codigo,mensagem}}

    @app.get("/saude", tags=["Sistema"])
    def saude():
        return {"ok": True, "asaas": ambiente_asaas(settings)}  # só o tipo, nunca o endereço (PLAN-015 A4-7)

    if settings.asaas_sim_enabled:
        app.state.asaas_sim = store or Store()
        if store is None:
            # Uso local: a simulação sobrevive a reinícios da API, guardada ao lado do banco.
            arquivo_sim = str(Path(settings.database_path).with_suffix("")) + "-asaas-sim.json"
            app.state.asaas_sim.carregar(arquivo_sim)

            @app.middleware("http")
            async def _guardar_sim(request: Request, call_next):
                resposta = await call_next(request)
                if request.method != "GET" and request.url.path.startswith("/asaas-sim/"):
                    app.state.asaas_sim.salvar(arquivo_sim)
                return resposta
        # Na simulação, o webhook da Órbita já nasce cadastrado. No Asaas real, cadastre pelo painel
        # (Integrações > Webhooks) ou por POST /v3/webhooks, com a mesma URL, token e eventos.
        app.state.asaas_sim.cadastrar_webhook(
            {
                "name": "Órbita",
                "url": f"{settings.api_public_url}/webhooks/asaas",
                "email": "dev@orbita.local",
                "enabled": True,
                "interrupted": settings.asaas_sim_webhook_pausado,  # PLAN-015 C7 (P2): só desenvolvimento; padrão False
                "sendType": "SEQUENTIALLY",
                "events": EVENTOS_WEBHOOK,
                "authToken": settings.asaas_webhook_token,
            }
        )
        app.include_router(criar_router(app.state.asaas_sim))

    rotas_auth = auth.criar_router()
    app.state.limitador_login = rotas_auth.limitador
    app.include_router(rotas_auth)
    app.include_router(billing.criar_router())
    app.include_router(plugin.criar_router())
    app.include_router(contato.criar_router())
    app.include_router(alertas.criar_router())
    return app


app = create_app()
