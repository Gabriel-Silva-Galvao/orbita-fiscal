"""Ajudantes dos testes do PLAN-012 (API Clientes da equipe): Asaas falso, banco com clientes fictícios e clientes HTTP por
papel e área. Tudo fictício (`@exemplo.com.br`, `@orbita.test`; documentos de exemplo com dígito inválido); nenhuma rede."""
from __future__ import annotations

import json
import secrets
import time
import uuid
from dataclasses import dataclass, field

from fastapi.testclient import TestClient

from app.asaas.client import AsaasError
from app.config import get_settings
from app.db import Banco
from app.equipe.main import create_equipe_app
from app.equipe.sessao import COOKIE, criar_sessao

S = get_settings()
ORIGEM = {"suporte": S.suporte_url, "admin": S.admin_url}
P = "/equipe/v1"
CELULAS = [("suporte", "suporte"), ("financeiro", "suporte"), ("admin", "suporte"), ("admin", "admin"),
           ("suporte", "admin"), ("financeiro", "admin")]


class AsaasFalso:
    """Só o que a ficha usa. `cobrancas` traz campos a mais de propósito (links, QR, descrição crua): o DTO não pode repassá-los."""

    def __init__(self) -> None:
        self.cobrancas: list[dict] = [
            {"id": "pay_1", "status": "CONFIRMED", "value": 59.9, "dueDate": "2026-11-05", "paymentDate": "2026-11-05",
             "billingType": "PIX", "description": "Assinatura Órbita Prata TEXTO-CRU-DO-ASAAS",
             "invoiceUrl": "https://asaas.example/i/1", "bankSlipUrl": "https://asaas.example/b/1",
             "identificationField": "34191.79001", "pixTransaction": "PIXTX", "customer": "cus_1", "nossoNumero": "9"},
            {"id": "pay_2", "status": "PENDING", "value": 59.9, "dueDate": "2026-12-05", "paymentDate": None,
             "billingType": "BOLETO", "invoiceUrl": "https://asaas.example/i/2", "bankSlipUrl": "https://asaas.example/b/2"},
            {"id": "pay_0", "status": "OVERDUE", "value": 59.9, "dueDate": "2026-10-05", "paymentDate": None, "billingType": "CREDIT_CARD"},
            {"id": "pay_x", "status": "REFUNDED", "value": 19.9, "dueDate": "2026-09-05", "paymentDate": "2026-09-05", "billingType": "PIX"},
        ]
        self.falha: AsaasError | None = None
        self.chamadas = 0

    def cobrancas_da_assinatura(self, sid: str, offset: int = 0, limit: int = 100) -> list[dict]:
        self.chamadas += 1
        if self.falha:
            raise self.falha
        return list(self.cobrancas)


@dataclass
class Mundo:
    banco: Banco
    app: object
    asaas: AsaasFalso
    clientes: dict[str, dict] = field(default_factory=dict)
    _http: dict = field(default_factory=dict)

    def http(self, papel: str, area: str, *, novo: bool = False, quieto: bool = False) -> TestClient:
        """Cliente HTTP com sessão fictícia de `papel` na `area` (a mesma pessoa nas chamadas repetidas, salvo `novo`).
        `quieto`: erro inesperado do servidor vira resposta 500 em vez de exceção no teste (para provar o 500 sem dado)."""
        chave = (papel, area, quieto)
        if novo or chave not in self._http:
            membro = "m" + secrets.token_hex(4)
            self.banco.executar("INSERT INTO equipe (id, nome, email, papel) VALUES (?, ?, ?, ?)", membro, f"Membro {papel}",
                                f"{membro}@orbita.test", papel)
            token = secrets.token_urlsafe(16)
            criar_sessao(self.banco, membro, area, token)
            c = TestClient(self.app, raise_server_exceptions=not quieto, headers={"Origin": ORIGEM[area], "Cookie": f"{COOKIE[area]}={token}"})
            c.membro_id, c.token = membro, token
            self._http[chave] = c
        return self._http[chave]

    def reautenticar(self, http: TestClient) -> None:
        self.banco.executar("UPDATE equipe_sessoes SET reauth_ate = ? WHERE equipe_id = ?", time.time() + 240, http.membro_id)

    def auditoria(self, acao: str | None = None, equipe_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM auditoria WHERE 1=1", []
        if acao:
            sql += " AND acao = ?"
            args.append(acao)
        if equipe_id:
            sql += " AND equipe_id = ?"
            args.append(equipe_id)
        return self.banco.todos(sql + " ORDER BY id", *args)


def novo_mundo(tmp_path) -> Mundo:
    banco = Banco(str(tmp_path / "clientes.db"))
    asaas = AsaasFalso()
    app = create_equipe_app(banco, asaas)  # type: ignore[arg-type]
    return Mundo(banco, app, asaas)


def semear_cliente(m: Mundo, chave: str = "ana", *, email: str | None = None, nome: str = "Ana Exemplo", doc: str | None = "12345678900",
                   plano: str | None = "prata", forma: str = "pix", status: str = "ativo", situacao: str = "ativa",
                   ultima_atividade: float | None = 1_800_000_000.0, id_: str | None = None) -> dict:
    """Um cliente fictício completo (usuário, comprador, assinatura, plugin, sessões, histórico)."""
    uid = id_ or str(uuid.uuid4())
    email = email or f"{chave}@exemplo.com.br"
    m.banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash, criado_em, situacao, ultima_atividade) VALUES (?,?,?,?,?,?,?)",
                     uid, email, nome, "SENHA-HASH-NAO-SAI", "2026-03-12 10:05:00", situacao, ultima_atividade)
    if doc is not None:
        m.banco.executar("INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?,?,?,?,?)",
                         uid, email, nome, doc, "cus_" + chave)
        if plano:
            m.banco.executar(
                "INSERT INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em,"
                " final_cartao) VALUES (?,?,?,?,?,?,?,?)",
                uid, "sub_" + chave, plano, forma, status, "2026-03-12", "2026-03-12", "4242" if forma == "cartao" else None)
    t = 1_790_000_000.0
    m.banco.executar("INSERT INTO plugin_conexoes (usuario_id, primeira, ultima, ia) VALUES (?,?,?,?)", uid, t, t + 86400 * 17, "claude")
    m.banco.executar("INSERT INTO plugin_uso_ia (usuario_id, ia, perguntas, primeira, ultima) VALUES (?,?,?,?,?)", uid, "claude", 9, t, t + 5)
    m.banco.executar("INSERT INTO plugin_uso_ia (usuario_id, ia, perguntas, primeira, ultima) VALUES (?,?,?,?,?)", uid, "chatgpt", 5, t, t + 5)
    m.banco.executar("INSERT INTO plugin_downloads_feitos (usuario_id, quando) VALUES (?,?)", uid, "2026-03-14 10:00:00")
    agora = time.time()
    for i, ap in enumerate(("Chrome no Windows", "Chrome no Android")):
        m.banco.executar("INSERT INTO sessoes (token_hash, usuario_id, expira, id, criada, ultimo_uso, aparelho) VALUES (?,?,?,?,?,?,?)",
                         f"th-{chave}-{i}", uid, agora + 3600, f"sid-{chave}-{i}", agora - 100, agora - 60 * (i + 1), ap)
    m.banco.executar("INSERT INTO sessoes (token_hash, usuario_id, expira, id, criada, ultimo_uso, aparelho) VALUES (?,?,?,?,?,?,?)",
                     f"th-{chave}-exp", uid, agora - 10, f"sid-{chave}-exp", agora - 9000, agora - 9000, "Sessão vencida")
    m.banco.executar("INSERT INTO historico_conta (usuario_id, quando, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?,?)",
                     uid, "2026-03-12 10:05:00", "cliente", uid, "assinou", json.dumps({"plano": plano, "senha": "DETALHE-BRUTO"}))
    m.banco.executar("INSERT INTO historico_conta (usuario_id, quando, ator_tipo, ator_id, acao, detalhe) VALUES (?,?,?,?,?,?)",
                     uid, "2026-04-01 09:00:00", "equipe", "m-secreto", "acao_que_nao_existe", json.dumps({"motivo": "DETALHE-BRUTO"}))
    c = {"id": uid, "email": email, "nome": nome, "doc": doc, "chave": chave}
    m.clientes[chave] = c
    return c
