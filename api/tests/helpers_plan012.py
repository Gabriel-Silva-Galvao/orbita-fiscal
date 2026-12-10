"""Ajudantes dos testes do PLAN-012 (API Clientes da equipe): Asaas falso, banco com clientes fictícios e clientes HTTP por
papel e área. Tudo fictício (`@exemplo.com.br`, `@orbita.test`; documentos de exemplo com dígito inválido); nenhuma rede."""
from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field

from fastapi.testclient import TestClient

from app import auth
from app.asaas.client import AsaasError
from app.config import get_settings
from app.servicos import totp
from app.db import Banco
from app.equipe.main import create_equipe_app
from app.equipe.sessao import COOKIE, criar_sessao

S = get_settings()
ORIGEM = {"suporte": S.suporte_url, "admin": S.admin_url}
P = "/equipe/v1"
CELULAS = [("suporte", "suporte"), ("financeiro", "suporte"), ("admin", "suporte"), ("admin", "admin"),
           ("suporte", "admin"), ("financeiro", "admin")]


SENHA_CONFIRMACAO = "Cavalo-Bateria-Grampo-42"  # fictícia, só dos testes
_SENHA_HASH: str | None = None  # o scrypt roda uma vez por processo de teste
ROTAS_COM_CONFIRMACAO = ("/documento", "/sessoes/encerrar", "/decisao")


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
        self.sids: list[str] = []  # PLAN-012 C5: qual assinatura foi lida em cada chamada
        # PLAN-012 C6: contadores e falhas injetadas da decisão (estornar e cancelar).
        self.trava = threading.Lock()
        self.tentativas_estorno: list[str] = []  # toda chamada a `estornar`, aceita ou não
        self.estornos: list[str] = []  # só os estornos que o Asaas aceitou (a cobrança passou a REFUNDED)
        self.cancelamentos: list[str] = []  # toda chamada a `cancelar_assinatura`
        # Um item por chamada de `estornar`, na ordem; fila vazia = aceita. `("antes", erro)`: falha SEM efeito (o Asaas não fez);
        # `("depois", erro)`: o Asaas fez (a cobrança vira REFUNDED) e a resposta se perde (tempo esgotado depois de enviar).
        self.plano_estorno: list[tuple[str, AsaasError]] = []
        self.falha_cancelamento: AsaasError | None = None
        self.pausa_estorno = 0.0  # segundos: alarga a janela das corridas
        # PLAN-012 C6 (revisão): `ao_ler` roda UMA vez no meio da próxima leitura das cobranças (depois de tirada a foto, antes de devolver) e,
        # se devolver uma lista, ela é a resposta (leitura "atrasada" ou "adiantada"); `falha_por_sid` faz a leitura de uma assinatura
        # levantar um erro que não é do Asaas (corpo 200 com formato torto).
        self.ao_ler = None
        self.falha_por_sid: dict[str, BaseException] = {}

    def pagas(self, n: int) -> None:
        """Troca as cobranças por `n` pagas (`pay_1`..`pay_n`, RECEIVED) e uma pendente."""
        self.cobrancas = [{"id": f"pay_{i}", "status": "RECEIVED", "value": 59.9, "dueDate": "2026-11-05", "paymentDate": "2026-11-05",
                           "billingType": "PIX"} for i in range(1, n + 1)]
        self.cobrancas.append({"id": "pay_p", "status": "PENDING", "value": 59.9, "dueDate": "2026-12-05", "paymentDate": None, "billingType": "PIX"})

    def status_de(self, pid: str) -> str:
        return next(c["status"] for c in self.cobrancas if c["id"] == pid)

    def cobrancas_da_assinatura(self, sid: str, offset: int = 0, limit: int = 100) -> list[dict]:
        with self.trava:
            self.chamadas += 1
            self.sids.append(sid)
            if self.falha:
                raise self.falha
            erro_sid = self.falha_por_sid.get(sid)
            foto = [dict(c) if isinstance(c, dict) else c for c in self.cobrancas]  # itens tortos passam como estão (testes de lixo do Asaas)
        if erro_sid:
            raise erro_sid
        gancho, self.ao_ler = self.ao_ler, None
        if gancho:
            outra = gancho()
            if outra is not None:
                return outra
        return foto

    def estornar(self, pid: str, valor: float | None = None, descricao: str | None = None) -> dict:
        with self.trava:
            self.tentativas_estorno.append(pid)
            passo = self.plano_estorno.pop(0) if self.plano_estorno else None
        if self.pausa_estorno:
            time.sleep(self.pausa_estorno)
        if passo and passo[0] == "antes":
            raise passo[1]
        with self.trava:
            cob = next((c for c in self.cobrancas if c["id"] == pid), None)
            if cob is None or cob["status"] not in ("CONFIRMED", "RECEIVED"):
                raise AsaasError(400, [{"code": "invalid_action", "description": "Só é possível estornar cobranças pagas."}], ambiguo=False)
            cob["status"] = "REFUNDED"
            self.estornos.append(pid)
            saida = dict(cob)
        if passo and passo[0] == "depois":
            raise passo[1]
        return saida

    def cancelar_assinatura(self, sid: str) -> dict:
        with self.trava:
            self.cancelamentos.append(sid)
            if self.falha_cancelamento:
                raise self.falha_cancelamento
        return {"deleted": True, "id": sid}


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

    # ---- PLAN-014 C6 (D-15): confirmação por ação (senha + código do app no corpo da própria ação) ----

    def com_fator(self, http: TestClient) -> None:
        """Dá ao membro da sessão uma senha e um fator TOTP de verdade (sem isso a confirmação nunca poderia dar certo). Idempotente."""
        global _SENHA_HASH
        if _SENHA_HASH is None:
            _SENHA_HASH = auth.hash_senha(SENHA_CONFIRMACAO)
        self.banco.executar("UPDATE equipe SET senha_hash = ? WHERE id = ?", _SENHA_HASH, http.membro_id)
        if not self.banco.um("SELECT 1 AS x FROM equipe_fator WHERE equipe_id = ?", http.membro_id):
            self.banco.executar("INSERT INTO equipe_fator (equipe_id, versao, sal, ultimo_passo, ativado_em) VALUES (?, 1, ?, 0, ?)",
                                http.membro_id, totp.novo_sal(), 1.0)

    def codigo(self, http: TestClient, deslocamento: int = 0) -> str:
        """Código do app do passo `agora + deslocamento` (-1, 0 ou +1 valem na janela). Não mexe em nada no banco."""
        sal = self.banco.um("SELECT sal FROM equipe_fator WHERE equipe_id = ?", http.membro_id)["sal"]
        segredo = totp.derivar_segredo(get_settings().equipe_chave_totp, http.membro_id, sal)
        return totp.hotp(segredo, int(time.time() // totp.PASSO_PADRAO) + deslocamento)

    def liberar_passo(self, http: TestClient) -> None:
        """Volta o contador do TOTP e apaga as tentativas: os testes que confirmam muitas vezes não esbarram no uso único nem nos limites."""
        self.banco.executar("UPDATE equipe_fator SET ultimo_passo = ? WHERE equipe_id = ?",
                            int(time.time() // totp.PASSO_PADRAO) - 3, http.membro_id)
        self.banco.executar("DELETE FROM equipe_tentativas")

    def confirmacao(self, http: TestClient, *, deslocamento: int = 0, liberar: bool = True, **trocar) -> dict:
        """O objeto `confirmacao` certo para este membro (`senha`/`codigo` podem ser trocados)."""
        self.com_fator(http)
        if liberar:
            self.liberar_passo(http)
        c = {"senha": SENHA_CONFIRMACAO, "codigo": self.codigo(http, deslocamento)}
        c.update(trocar)
        return c

    def reautenticar(self, http: TestClient) -> None:
        """Faz esta sessão passar a mandar `confirmacao` certa em toda ação que a pede (documento, encerrar sessões, decisão), sem que o
        teste a escreva: o POST dessas rotas, sem `confirmacao` no corpo, ganha uma nova (passo liberado) antes de sair. Quem quer controlar a
        confirmação (ou provar a ausência dela) manda `confirmacao` no corpo ou não chama este método. A janela antiga (`reauth_ate`) não existe mais."""
        self.com_fator(http)
        if getattr(http, "_confirma_sozinho", False):
            return
        http._confirma_sozinho = True
        original = http.request

        def pedir(metodo, url, *a, **k):
            corpo = k.get("json")
            if (str(metodo).upper() == "POST" and isinstance(corpo, dict) and "confirmacao" not in corpo
                    and str(url).split("?", 1)[0].endswith(ROTAS_COM_CONFIRMACAO)):
                k["json"] = {**corpo, "confirmacao": self.confirmacao(http)}
            return original(metodo, url, *a, **k)

        http.request = pedir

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


# ------------------------------------------------------------------------------------------------ PLAN-012 C5: pedidos de reembolso

_PADRAO = object()
USO_PADRAO = {"baixou": True, "downloads": 2, "primeiro_download": "2026-12-01 10:00:00", "conectou": True,
              "primeira_conexao": 1_796_000_000.0, "ultima_conexao": 1_796_086_400.0, "dias_de_uso": 1.0, "perguntas": 14,
              "ias": [{"ia": "claude", "perguntas": 9, "primeira": 1_796_000_000.0, "ultima": 1_796_000_500.0},
                      {"ia": "chatgpt", "perguntas": 5, "primeira": 1_796_000_000.0, "ultima": 1_796_000_500.0}]}
DOCUMENTO_CHAVE = "CHAVE-DE-IDEMPOTENCIA-NAO-SAI"


def semear_membro(m: Mundo, id_: str = "m-carla-id", nome: str = "Carla Financeiro", email: str = "carla@orbita.test") -> str:
    """Pessoa da equipe fictícia que 'decidiu' pedidos (nome, id e e-mail distintos, para provar que só o nome sai)."""
    m.banco.executar("INSERT INTO equipe (id, nome, email, papel) VALUES (?, ?, ?, ?)", id_, nome, email, "financeiro")
    return id_


def semear_varios(m: Mundo, n: int, prefixo: str = "c") -> list[dict]:
    """`n` clientes fictícios com e-mail e documento distintos (o documento igual faria os pedidos aprovados virarem revisão)."""
    return [semear_cliente(m, f"{prefixo}{i}", email=f"{prefixo}{i}@exemplo.com.br", nome=f"Cliente {prefixo}{i}", doc=f"{1000 + i:011d}")
            for i in range(n)]


def semear_pedido(m: Mundo, cliente: dict, *, situacao: str = "em_analise", prazo: str = "2026-12-09", pedido_em: str = "2026-12-07 15:00:00",
                  origem: str = "cliente", revisao_manual: int = 0, decisao_pendente: str | None = None, decisao_estado: str | None = None,
                  decidido_em: str | None = None, decidido_por_tipo: str | None = None, decidido_por_id: str | None = None,
                  motivo_recusa: str | None = None, subscription_id: object = _PADRAO, feedback: object = _PADRAO, uso: object = _PADRAO) -> int:
    """Um pedido de reembolso fictício (e o questionário/foto de uso, salvo `feedback=None`). `subscription_id` padrão = a da assinatura
    do cliente. `uso`: dict/list vira JSON; texto vai cru (para blobs malformados); None = NULL."""
    sid = f"sub_{cliente['chave']}" if subscription_id is _PADRAO else subscription_id
    feedback_id = None
    if feedback is not None:
        motivo, melhorar = ("nao_usei", "Texto do cliente") if feedback is _PADRAO else feedback
        blob = USO_PADRAO if uso is _PADRAO else uso
        blob = blob if (blob is None or isinstance(blob, str)) else json.dumps(blob)
        with m.banco.trava, m.banco.con:
            feedback_id = m.banco.con.execute("INSERT INTO reembolso_feedback (usuario_id, motivo, melhorar, uso_plugin) VALUES (?,?,?,?)",
                                              (cliente["id"], motivo, melhorar, blob)).lastrowid
    em_curso = decisao_pendente is not None
    with m.banco.trava, m.banco.con:
        return m.banco.con.execute(
            "INSERT INTO pedidos_reembolso (usuario_id, situacao, status_anterior, pedido_em, prazo, feedback_id, decidido_em, decidido_por_tipo,"
            " decidido_por_id, motivo_recusa, subscription_id, origem, revisao_manual, decisao_pendente, decisao_chave, decisao_iniciada_em,"
            " decisao_por_equipe, decisao_estado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cliente["id"], situacao, "ativo", pedido_em, prazo, feedback_id, decidido_em, decidido_por_tipo, decidido_por_id, motivo_recusa,
             sid, origem, revisao_manual, decisao_pendente, DOCUMENTO_CHAVE if em_curso else None, 1_796_000_000.0 if em_curso else None,
             "m-quem-iniciou-id" if em_curso else None, decisao_estado)).lastrowid


def chaves_do_json(no: object):
    """Todas as chaves de objeto, em qualquer profundidade."""
    if isinstance(no, dict):
        for k, v in no.items():
            yield k
            yield from chaves_do_json(v)
    elif isinstance(no, list):
        for v in no:
            yield from chaves_do_json(v)
