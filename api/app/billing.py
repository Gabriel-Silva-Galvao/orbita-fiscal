"""Cobrança da Órbita: assinatura, forma de pagamento, cancelamento, reembolso e o webhook do Asaas.

Regra de acesso (planejamento de 24/11/2026):
- libera (ativo) com PAYMENT_CONFIRMED (cartão) ou PAYMENT_RECEIVED (Pix e boleto), o que chegar primeiro;
- nunca libera com PAYMENT_CREATED;
- suspende com PAYMENT_OVERDUE, PAYMENT_CHARGEBACK_REQUESTED ou PAYMENT_REPROVED_BY_RISK_ANALYSIS;
- encerra com PAYMENT_REFUNDED (reembolsado) ou SUBSCRIPTION_DELETED (cancelado).
Etapa 7c: todas as rotas do assinante identificam a pessoa pela sessão (cookie orbita_sessao), nunca
por um id no endereço ou no corpo. Rotas: /billing/assinatura (POST cria, GET consulta, DELETE cancela),
/billing/assinatura/forma (PUT), /billing/assinatura/reembolso (POST), /billing/assinatura/reativar (POST) e,
só com a simulação ligada,
/billing/assinatura/simular-pagamento (POST), que faz o papel do banco confirmando Pix ou boleto.

Passo 2 da preparação (27/11/2026): as regras moram em app/servicos/assinaturas.py; aqui ficam só as rotas HTTP,
que identificam o cliente pela sessão e chamam o serviço com Ator.cliente. Os nomes reexportados abaixo continuam
disponíveis aqui para quem já os importava (alertas, plugin, testes).
"""
from __future__ import annotations

import hmac
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.asaas.client import AsaasClient
from app.auth import usuario_logado
from app.config import get_settings
from app.db import Banco
from app.servicos import acesso_plugin, assinaturas as servico, webhook_asaas
from app.servicos import demo as demo_servico
from app.servicos.assinaturas import (  # noqa: F401  (reexportados para quem importava de app.billing)
    FORMA_DE,
    FORMAS,
    LIBERA,
    OPERACAO_MAX_SEGUNDOS,
    ORDEM,
    PLANOS,
    PRAZO_REEMBOLSO_DIAS,
    STATUS_FINAIS,
    SUSPENDE,
    proxima_cobranca,
    tem_acesso,
    uma_operacao_por_vez,
)
from app.servicos.base import Ator


class Cartao(BaseModel):
    titular: str = Field(max_length=120)
    numero: str = Field(max_length=25)
    mes: str = Field(max_length=2)
    ano: str = Field(max_length=4)
    cvv: str = Field(max_length=4)
    cep: str = Field(default="00000000", max_length=9)
    numero_endereco: str = Field(default="S/N", max_length=20)
    telefone: str | None = Field(default=None, max_length=20)


class NovaAssinatura(BaseModel):
    # Nome ou razão social e CPF/CNPJ da nota fiscal; o e-mail vem da conta.
    nome: str = Field(max_length=160)
    cpf_cnpj: str = Field(max_length=20)
    plano: Literal["bronze", "prata", "ouro"]
    forma: Literal["cartao", "pix", "boleto"]
    cartao: Cartao | None = None


class AtivarDemo(BaseModel):
    """Corpo de POST /billing/demo: só o aceite dos Termos. Nada de prazo, plano ou aparelhos vindo de fora (mass assignment)."""
    model_config = ConfigDict(extra="forbid")
    aceite_termos: Literal[True]


class Nota(BaseModel):
    nome: str = Field(max_length=160)
    cpf_cnpj: str = Field(max_length=20)
    endereco: str | None = Field(default=None, max_length=300)


class TrocaPlano(BaseModel):
    plano: Literal["bronze", "prata", "ouro"]


class PedidoReembolso(BaseModel):
    """Questionário do reembolso: tudo opcional. O reembolso em 7 dias (CDC, art. 49) não depende de motivo."""
    motivo: Literal["caro", "nao_usei", "dificil", "resultado", "outra_ferramenta", "outro"] | None = None
    melhorar: str | None = Field(default=None, max_length=1000)


class TrocaForma(BaseModel):
    forma: Literal["pix", "boleto"]


def get_banco(request: Request) -> Banco:
    return request.app.state.banco


def get_asaas(request: Request) -> AsaasClient:
    return request.app.state.asaas


def _evento_invalido(mensagem: str) -> HTTPException:
    return HTTPException(400, detail={"codigo": "evento_invalido", "mensagem": mensagem})


async def _ler_evento(request: Request) -> tuple[dict, dict, dict]:
    """ARES-QA-013 / QA-020: o corpo vem de fora (Asaas ou quem tiver o token). Corpo que não é JSON, que não é objeto, ou com
    `id`/`event` que não são texto, `payment`/`subscription` que não são objetos (ausente ou null valem) ou
    `payment.subscription` que não é texto: 400, nunca 500. Devolve (evento, payment, subscription)."""
    try:
        evento = await request.json()
    except ValueError:  # JSONDecodeError e UnicodeDecodeError são subclasses
        raise _evento_invalido("O corpo não é um JSON válido.") from None
    if not isinstance(evento, dict):
        raise _evento_invalido("O corpo precisa ser um objeto JSON.")
    eid, nome = evento.get("id"), evento.get("event")
    if not eid or not nome:
        raise _evento_invalido("Evento sem id ou nome.")
    if not isinstance(eid, str) or not isinstance(nome, str):
        raise _evento_invalido("O id e o nome do evento precisam ser texto.")
    payment, subscription = evento.get("payment"), evento.get("subscription")
    payment = {} if payment is None else payment
    subscription = {} if subscription is None else subscription
    if not isinstance(payment, dict) or not isinstance(subscription, dict):
        raise _evento_invalido("payment e subscription precisam ser objetos.")
    for sid in (payment.get("subscription"), subscription.get("id")):
        if sid is not None and not isinstance(sid, str):
            raise _evento_invalido("O id da assinatura precisa ser texto.")
    pago_em = payment.get("paymentDate")  # vira primeira_paga_em; um valor que não é data quebraria o reembolso depois
    if pago_em is not None:
        try:
            if not isinstance(pago_em, str):
                raise ValueError
            date.fromisoformat(pago_em)
        except ValueError:
            raise _evento_invalido("paymentDate precisa ser uma data AAAA-MM-DD.") from None
    return evento, payment, subscription


def criar_router() -> APIRouter:
    router = APIRouter(tags=["Cobrança"])

    @router.get("/billing/plano")
    def plano_atual(u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco)):
        """Leve, para o header (item 24): só o plano e se dá acesso, sem consultar o Asaas.

        PLAN-009 §5.6 (aditivo): `demo` = `null` ou `{termina_em, encerrado}`. Quem só tem Demo vigente (e o Demo está ligado)
        recebe `plano` e `status_acesso` = "demo"; o plano pago com acesso prevalece sobre o Demo."""
        base = servico.plano_atual(banco, u["id"])
        efetivo = acesso_plugin.plano_efetivo(banco, u["id"])
        if efetivo is not None and efetivo.plano == "demo":
            base = {"plano": "demo", "status_acesso": "demo", "tem_acesso": True}
        return {**base, "demo": demo_servico.estado(banco, u["id"])}

    @router.post(
        "/billing/demo",
        status_code=201,
        responses={200: {"description": "Já havia um Demo vigente: devolve o mesmo (idempotente)."}},
    )
    def ativar_demo(
        dados: AtivarDemo, request: Request, response: Response,
        u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco),
    ):
        """Ativa o Demo de 7 dias (sem cartão, sem Asaas). 201 criado; 200 se já há Demo vigente. A `Origin` do site é
        conferida pelo middleware global (rota de cookie)."""
        ip = request.client.host if request.client else "127.0.0.1"
        dados_demo, criado = demo_servico.ativar(banco, Ator.cliente(u["id"]), u["id"], u["email"], ip)
        if not criado:
            response.status_code = 200
        return dados_demo

    @router.post("/billing/assinatura", status_code=201)
    def criar_assinatura(dados: NovaAssinatura, request: Request, u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.assinar(
            banco, asaas, Ator.cliente(u["id"]), u["id"], u["email"],
            nome=dados.nome, cpf_cnpj=dados.cpf_cnpj, plano=dados.plano, forma=dados.forma,
            cartao=dados.cartao.model_dump() if dados.cartao else None,
            ip=request.client.host if request.client else "127.0.0.1",
        )

    @router.get("/billing/assinatura")
    def obter(u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.resumo(banco, asaas, u["id"], consultar=True)  # PLAN-015 C7: consulta de reserva (no máx. uma por conta a cada 30 s)

    @router.get("/billing/nota")
    def nota(u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco)):
        """Item 9: dados da nota fiscal (vêm do checkout; null se ainda não houve compra)."""
        return servico.nota(banco, u["id"])

    @router.put("/billing/nota")
    def salvar_nota(dados: Nota, u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.salvar_nota(banco, asaas, Ator.cliente(u["id"]), u["id"], nome=dados.nome, cpf_cnpj=dados.cpf_cnpj, endereco=dados.endereco)

    @router.put("/billing/assinatura/plano")
    def trocar_plano(dados: TrocaPlano, u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.trocar_plano(banco, asaas, Ator.cliente(u["id"]), u["id"], dados.plano)

    @router.put("/billing/assinatura/forma")
    def trocar_forma(dados: TrocaForma, u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.trocar_forma(banco, asaas, Ator.cliente(u["id"]), u["id"], dados.forma)

    @router.delete("/billing/assinatura")
    def cancelar(u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.cancelar(banco, asaas, Ator.cliente(u["id"]), u["id"])

    @router.post("/billing/assinatura/reativar")
    def reativar(u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.reativar(banco, asaas, Ator.cliente(u["id"]), u["id"])

    @router.post("/billing/assinatura/reembolso", status_code=202)
    def reembolsar(pedido: PedidoReembolso | None = None, u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        return servico.reembolsar(
            banco, asaas, Ator.cliente(u["id"]), u["id"],
            motivo=pedido.motivo if pedido else None, melhorar=pedido.melhorar if pedido else None,
        )

    @router.post("/billing/assinatura/simular-pagamento")
    def simular_pagamento(u: dict = Depends(usuario_logado), banco: Banco = Depends(get_banco), asaas: AsaasClient = Depends(get_asaas)):
        """Só na simulação: a liberação segue pelo caminho real (a simulação dispara o webhook e o webhook libera)."""
        if not get_settings().asaas_sim_enabled:
            raise HTTPException(404, detail={"codigo": "indisponivel", "mensagem": "Disponível só na simulação."})
        return servico.simular_pagamento(banco, asaas, Ator.cliente(u["id"]), u["id"])

    @router.post("/webhooks/asaas", tags=["Webhooks"])
    async def webhook(request: Request, asaas_access_token: str | None = Header(default=None, alias="asaas-access-token"), banco: Banco = Depends(get_banco)):
        # Comparação em tempo constante (item 17, S2): não vaza quanto do token acertou.
        # ARES-QA-013: o cabeçalho chega como str (Starlette decodifica em latin-1); compare_digest de str só aceita ASCII
        # e levantava TypeError (500) com qualquer outro caractere. Comparar em bytes mantém o tempo constante.
        if not asaas_access_token or not hmac.compare_digest(
            asaas_access_token.encode("utf-8", "surrogateescape"), get_settings().asaas_webhook_token.encode("utf-8")
        ):
            raise HTTPException(401, detail={"codigo": "token_invalido", "mensagem": "Token do webhook inválido."})
        evento, _payment, _subscription = await _ler_evento(request)
        # Só depois de validar o formato: um evento recusado não pode "queimar" o id. O efeito (id gravado como `pendente`, leitura do Asaas,
        # situação) mora em `webhook_asaas.receber` (PLAN-015 C6, QA-046): o corpo só dispara a leitura.
        try:
            resposta = await run_in_threadpool(webhook_asaas.receber, banco, request.app.state.asaas, evento)
        except webhook_asaas.FalhaAoAplicar:
            raise HTTPException(500, detail={"codigo": "falha_ao_aplicar", "mensagem": "Não foi possível aplicar o evento agora. Reenvie."}) from None
        return {**resposta, "processado_em": datetime.now().isoformat(timespec="seconds")} if not resposta.get("duplicado") else resposta

    return router
