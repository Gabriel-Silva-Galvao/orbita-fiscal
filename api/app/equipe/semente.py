"""Semente de exemplo para ver as telas reais da equipe no desenvolvimento (PLAN-012, C1, Q-11).

    python -m app.equipe.comando semente-exemplo

Só dados FICTÍCIOS: 6 clientes `@exemplo.com.br` (sem senha utilizável), CPF/CNPJ com dígito verificador INVÁLIDO de propósito
(a API real recusaria estes documentos; assim nunca coincidem com uma pessoa de verdade), assinaturas e a primeira cobrança no
`asaas_sim` e 6 pedidos de reembolso: comum, vencido, revisão manual da mesma conta, revisão manual do mesmo documento, já
decidido e externo. Os ids dos clientes têm o formato real (uuid4, como em `auth.py`); o que os marca como exemplo é o domínio do
e-mail.

Recusas (nenhum dado de exemplo é gravado): `ORBITA_ENV=production`; simulação do Asaas desligada; banco com usuário FORA do
domínio de exemplo; semente já aplicada (os e-mails de exemplo já existem). `ORBITA_ENV=production` e a simulação desligada são
recusados ANTES de abrir o banco. As duas conferências do banco (usuário de fora, semente já aplicada) rodam DENTRO da mesma
transação `BEGIN IMMEDIATE` dos INSERTs, então nada entra entre a conferência e a gravação. Atenção: para chegar a elas o comando
abre o banco e aplica as migrações que faltarem; uma recusa por usuário de fora ou por semente já aplicada PODE, portanto, ter
migrado o esquema (só o esquema, nunca dados). O domínio de exemplo é comparado de forma exata e sensível a maiúsculas
(`GLOB '*@exemplo.com.br'`): `X@EXEMPLO.COM.BR`, `x@sub.exemplo.com.br`, `x@exemplo.com.br.evil.test`, com espaço no fim ou com
letra parecida de outro alfabeto contam como usuário de fora. Rode com a API parada (a simulação guarda o estado em arquivo).
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Callable

from app.asaas_sim.store import Store
from app.db import Banco, transacao
from app.documentos import cnpj_valido, cpf_valido
from app.servicos.assinaturas import EM_ANALISE, PLANOS

DOMINIO = "@exemplo.com.br"


class Recusa(Exception):
    """Recusa com mensagem curta em português (vira código de saída 1)."""


def _documento_invalido(base: str) -> str:
    """Completa `base` (9 dígitos = CPF, 12 = CNPJ) com dois dígitos que NÃO fecham o dígito verificador."""
    valido = cpf_valido if len(base) == 9 else cnpj_valido
    for fim in range(100):
        doc = f"{base}{fim:02d}"
        if not valido(doc):
            return doc
    raise AssertionError("inalcançável")  # pragma: no cover


# (chave, nome, plano, base do documento, ou chave de quem compartilha o documento)
_CLIENTES = [
    ("comum", "Ana Exemplo", "bronze", "123456789"),
    ("vencido", "Bruno Exemplo", "prata", "234567891"),
    ("mesma_conta", "Carla Exemplo", "ouro", "345678912"),
    ("mesmo_documento", "Diego Exemplo", "prata", "345678912"),  # mesmo documento da Carla
    ("externo", "Exemplo Comercio Ltda", "bronze", "112223330001"),
    ("sem_pedido", "Fabio Exemplo", "prata", "456789123"),
]


def _quando(d: date) -> str:
    return datetime(d.year, d.month, d.day, 10, 0, 0).strftime("%Y-%m-%d %H:%M:%S")


def aplicar(banco: Banco, store: Store, hoje: date | None = None,
            salvar_sim: Callable[[], None] | None = None) -> list[dict]:
    """Cria a semente. Devolve `[{chave, id, email, nome}]`. Levanta `Recusa` sem gravar nada."""
    hoje = hoje or date.today()
    with transacao(banco) as con:
        # Conferências DENTRO da transação (BEGIN IMMEDIATE já pegou o bloqueio de escrita): nada entra até o COMMIT.
        # GLOB é sensível a maiúsculas e não tem curingas além de `*`; qualquer coisa fora do sufixo exato é "de fora".
        fora = con.execute("SELECT COUNT(*) FROM usuarios WHERE email NOT GLOB '*@exemplo.com.br'").fetchone()[0]
        if fora:
            raise Recusa("O banco já tem usuários fora do domínio de exemplo; a semente só roda em banco de exemplo ou vazio.")
        if con.execute("SELECT COUNT(*) FROM usuarios WHERE email GLOB '*@exemplo.com.br'").fetchone()[0]:
            raise Recusa("A semente de exemplo já foi aplicada neste banco. Nada foi alterado.")
        contas = _gravar(con, store, hoje)
    if salvar_sim is not None:
        salvar_sim()
    return [{k: c[k] for k in ("chave", "id", "email", "nome")} for c in contas]


def _gravar(con, store: Store, hoje: date) -> list[dict]:
    contas: list[dict] = []
    for chave, nome, plano, base in _CLIENTES:
        doc = _documento_invalido(base)
        email = f"{chave.replace('_', '.')}{DOMINIO}"
        cli = store.criar_cliente({"name": nome, "email": email, "cpfCnpj": doc})
        sub = store.criar_assinatura({
            "customer": cli["id"], "billingType": "PIX", "value": PLANOS[plano]["valor"], "cycle": "MONTHLY",
            "nextDueDate": hoje.isoformat(), "description": f"Assinatura Órbita {PLANOS[plano]['nome']}",
        })
        for cob in store.cobrancas_da_assinatura(sub["id"]):
            store.confirmar_no_sandbox(cob["id"])
        contas.append({"chave": chave, "id": str(uuid.uuid4()), "email": email, "nome": nome, "plano": plano,
                       "doc": doc, "customer": cli["id"], "sub": sub["id"]})
    por = {c["chave"]: c for c in contas}

    # dias desde a primeira cobrança paga (todos dentro dos 7 dias do CDC)
    paga_ha = {"comum": 1, "vencido": 5, "mesma_conta": 3, "mesmo_documento": 2, "externo": 4, "sem_pedido": 10}
    if True:  # mesma transação do chamador
        for c in contas:
            c["pago"] = (hoje - timedelta(days=paga_ha[c["chave"]])).isoformat()
            con.execute("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?,?,?,?)",
                        (c["id"], c["email"], c["nome"], "!exemplo-sem-login"))
            con.execute("INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?,?,?,?,?)",
                        (c["id"], c["email"], c["nome"], c["doc"], c["customer"]))
            con.execute("INSERT INTO historico_conta (usuario_id, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?)",
                        (c["id"], "sistema", "semente", "assinou", json.dumps({"plano": c["plano"], "forma": "pix"})))
        status = {c["chave"]: ("ativo" if c["chave"] == "sem_pedido" else EM_ANALISE) for c in contas}
        status["externo"] = "reembolsado"
        for c in contas:
            con.execute(
                "INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em)"
                " VALUES (?,?,?,?,?,?,?)",
                (c["id"], c["sub"], c["plano"], "pix", status[c["chave"]], c["pago"], c["pago"]))

        # Carla: assinatura anterior já reembolsada (é o que faz o pedido novo dela cair em revisão manual).
        anterior = "sub_exemplo_anterior"
        con.execute(
            "INSERT INTO assinaturas_anteriores (usuario_id, subscription_id, plano, forma, status_acesso, criada_em,"
            " primeira_paga_em, reembolso_em) VALUES (?,?,?,?,?,?,?,?)",
            (por["mesma_conta"]["id"], anterior, "bronze", "pix", "reembolsado",
             (hoje - timedelta(days=60)).isoformat(), (hoje - timedelta(days=59)).isoformat(), (hoje - timedelta(days=55)).isoformat()))

        def feedback(chave: str, motivo: str, melhorar: str) -> int:
            return con.execute("INSERT INTO reembolso_feedback (usuario_id, motivo, melhorar, uso_plugin) VALUES (?,?,?,?)",
                               (por[chave]["id"], motivo, melhorar, json.dumps({"exemplo": True}))).lastrowid

        def aberto(chave: str, pedido_ha: int, prazo: date, revisao: int, motivo: str, melhorar: str) -> None:
            con.execute(
                "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, pedido_em, prazo, feedback_id,"
                " subscription_id, revisao_manual, origem) VALUES (?,?,?,?,?,?,?,?,?)",
                (por[chave]["id"], "em_analise", "ativo", _quando(hoje - timedelta(days=pedido_ha)), prazo.isoformat(),
                 feedback(chave, motivo, melhorar), por[chave]["sub"], revisao, "cliente"))

        # Carla: o pedido já decidido (anterior) entra primeiro; o índice parcial permite, pois não está aberto.
        con.execute(
            "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, pedido_em, prazo, subscription_id,"
            " decidido_em, decidido_por_tipo, decidido_por_id, revisao_manual, origem) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (por["mesma_conta"]["id"], "aprovado", "ativo", _quando(hoje - timedelta(days=57)),
             (hoje - timedelta(days=55)).isoformat(), anterior, _quando(hoje - timedelta(days=55)), "sistema",
             "aprovado por prazo", 0, "cliente"))
        aberto("comum", 1, hoje + timedelta(days=1), 0, "nao_era_o_que_eu_esperava", "Mais exemplos de uso.")
        aberto("vencido", 4, hoje - timedelta(days=2), 0, "preco", "Um plano mais barato.")
        aberto("mesma_conta", 2, hoje, 1, "nao_uso", "")
        aberto("mesmo_documento", 1, hoje + timedelta(days=1), 1, "outro", "")
        con.execute(
            "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, pedido_em, prazo, subscription_id,"
            " decidido_em, decidido_por_tipo, decidido_por_id, revisao_manual, origem) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (por["externo"]["id"], "aprovado", "ativo", _quando(hoje - timedelta(days=1)), hoje.isoformat(),
             por["externo"]["sub"], _quando(hoje - timedelta(days=1)), "sistema", "asaas", 0, "externo"))
    return contas
