"""PLAN-009 / B1: testes de CONTRATO da API (seção 6 do plano), escritos ANTES do código (vermelho esperado).

Só toca a superfície HTTP e a configuração; não implementa nada. Cobre, por rota:
formato e códigos de sucesso e de erro, 401 sem sessão, 422 (campo gigante e campo extra, `extra="forbid"`),
413 (corpo acima de 64 KB), 403 com `Origin` estrangeira e a regra "Demo só com demo_habilitado".

Formatos de erro (PLAN-009 §2.5, "o formato do módulo"):
- `billing` (inclusive `ErroDeNegocio`): `{"detail": {"codigo", "mensagem"}}`;
- `plugin`: `{"codigo", "descricao"}` na raiz.

Observações de leitura (para quem implementa):
- `LimiteDeCorpo` e `ConfereOrigem` são middlewares globais: 413 e 403 de `Origin` valem para qualquer caminho, até para rota
  inexistente. Por isso esses casos já nascem verdes; os testes conferem também o efeito colateral (nada foi criado, o aparelho
  continua vivo) e a seção 0 confere que a rota existe no OpenAPI.
- `elevar_instante`: os campos de data (`ativado_em`, `termina_em`, `expira_em`, `conectado_em`) aceitam epoch (número) ou
  ISO 8601; o plano não fixa o tipo. Recomendação: epoch, como `primeira`/`ultima` de `/plugin/status`.
- Credencial: nenhuma rota pública a emite nesta rodada (DN-16); os testes a obtêm pelo serviço
  `acesso_plugin.emitir_credencial(banco, ator, usuario_id, *, ia, agora)` (PLAN-009 §5.1).
- Só e-mails @exemplo.com; nenhuma chave real (a chave anti-abuso abaixo é um valor fictício só de teste).
"""
from __future__ import annotations

import io
import itertools
import re
import time
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from tests.conftest import entrar
from tests.test_billing import assinar

SEGREDO = "segredo-do-servidor-mcp-com-mais-de-32-caracteres"
CAB = {"X-Orbita-Servidor": SEGREDO}
ANTIABUSO_TESTE = "chave-antiabuso-ficticia-so-de-teste-0001"  # >= 32 caracteres; nunca a de produção
ESTRANGEIRA = "https://evil.example"
ORIGENS_ESTRANGEIRAS = [ESTRANGEIRA, "null", "http://localhost:9999"]
ACEITE = {"aceite_termos": True}
MENSAGEM_DEMO_INDISPONIVEL = "O Demo não está disponível para esta conta. Escolha um plano para continuar."
MENSAGEM_LIMITE_2 = "Você já tem 2 aparelhos conectados. Desconecte um para conectar este."
MENSAGEM_DESCONEXOES = "Você já desconectou 3 aparelhos nos últimos 30 dias. Fale com o suporte para liberar outro."
SETE_DIAS = 7 * 24 * 3600
HEX_ID = re.compile(r"^[0-9a-f]{1,32}$")
GRANDE = b"a" * 70_000  # passa de 64 KB (LimiteDeCorpo)
JSON = {"content-type": "application/json"}
_ips = itertools.count(1)


# ---------- ajudas ----------
def definir(monkeypatch, nome: str, valor) -> None:
    """Põe um valor na configuração; se o campo ainda não existe (PLAN-009 §5.5), o teste falha com a razão clara."""
    s = get_settings()
    if not hasattr(s, nome):
        pytest.fail(f"Settings ainda não tem o campo '{nome}' (PLAN-009 §5.5 não implementado)", pytrace=False)
    monkeypatch.setattr(s, nome, valor)


def ligar_demo(monkeypatch) -> None:
    definir(monkeypatch, "antiabuso_chave", ANTIABUSO_TESTE)
    definir(monkeypatch, "demo_habilitado", True)


@pytest.fixture
def mcp(monkeypatch):
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", SEGREDO)


def cliente(http) -> TestClient:
    """Cliente novo, com IP próprio (a ativação do Demo tem limite por IP) e cookies próprios."""
    n = next(_ips)
    return TestClient(http.app, client=(f"10.77.{n // 250}.{n % 250 + 1}", 50000), raise_server_exceptions=False)


def conta(http, banco, uid: str = "u1") -> TestClient:
    c = cliente(http)
    entrar(c, banco, uid, f"{uid}@exemplo.com")
    return c


def pagar(c, plano: str = "bronze") -> None:
    r = assinar(c, "pix", plano)
    assert r.status_code == 201, r.text
    c.post("/billing/assinatura/simular-pagamento")
    assert c.get("/billing/plano").json()["tem_acesso"] is True


def ativar_demo(c) -> dict:
    r = c.post("/billing/demo", json=ACEITE)
    assert r.status_code == 201, (r.status_code, r.text)
    return r.json()


def emitir(banco, uid: str, ia: str = "claude") -> tuple[str, str]:
    """Credencial pelo serviço (nenhuma rota pública emite nesta rodada; DN-16). Devolve (token, aparelho_id)."""
    from app.servicos.acesso_plugin import emitir_credencial
    from app.servicos.base import Ator

    token, aparelho_id = emitir_credencial(banco, Ator.cliente(uid), uid, ia=ia, agora=time.time())
    return token, aparelho_id


def vencer_demo(banco, uid: str, ha: int = 86400) -> float:
    """Faz o Demo (e a credencial dele) vencer há `ha` segundos, SEM marcar `encerrado_em`: a rotina ainda não rodou,
    e o acesso tem de parar na hora (RF-B05). Devolve o instante do vencimento."""
    agora = time.time()
    fim = agora - ha
    banco.executar("UPDATE demos SET ativado_em = ?, termina_em = ? WHERE usuario_id = ?", fim - SETE_DIAS, fim, uid)
    banco.executar("UPDATE plugin_credenciais SET emitida_em = ?, expira_em = ? WHERE usuario_id = ?", fim - SETE_DIAS, fim, uid)
    return fim


def elevar_instante(v) -> float:
    """Aceita epoch (número) ou ISO 8601 e devolve epoch; qualquer outra coisa reprova o teste."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    assert isinstance(v, str) and v, f"instante inválido: {v!r}"
    return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()


def erro_billing(r, status: int, codigo: str) -> dict:
    """`{"detail": {"codigo", "mensagem"}}` (formato do módulo billing)."""
    assert r.status_code == status, (r.status_code, r.text)
    corpo = r.json()
    assert isinstance(corpo, dict) and isinstance(corpo.get("detail"), dict), corpo
    assert corpo["detail"]["codigo"] == codigo, corpo
    assert isinstance(corpo["detail"]["mensagem"], str) and corpo["detail"]["mensagem"], corpo
    return corpo["detail"]


def erro_plugin(r, status: int, codigo: str) -> dict:
    """`{"codigo", "descricao"}` na raiz (formato do módulo plugin)."""
    assert r.status_code == status, (r.status_code, r.text)
    corpo = r.json()
    assert isinstance(corpo, dict), corpo
    assert "detail" not in corpo or (corpo["detail"]["codigo"] == codigo and isinstance(corpo["detail"]["mensagem"], str) and corpo["detail"]["mensagem"]), corpo
    assert corpo["codigo"] == codigo, corpo
    assert isinstance(corpo["descricao"], str) and corpo["descricao"], corpo
    return corpo


def datas_possiveis(instante: float) -> set[str]:
    """dd/mm/aaaa em UTC e em Brasília (UTC-3): a mensagem usa o horário de Brasília; aceita os dois para não depender da hora do dia."""
    utc = datetime.fromtimestamp(instante, tz=timezone.utc)
    return {utc.strftime("%d/%m/%Y"), (utc - timedelta(hours=3)).strftime("%d/%m/%Y")}


def caminho(url: str) -> str:
    return url[url.index("/plugin/") :]


# =====================================================================================================================
# 0. Inventário (OWASP API9): as rotas novas existem no OpenAPI; /plugin/uso fica documentada como obsoleta
# =====================================================================================================================
NOVAS = [
    ("/billing/demo", "post"),
    ("/plugin/aparelhos", "get"),
    ("/plugin/aparelhos/{id}", "delete"),
    ("/plugin/acesso", "post"),
    ("/plugin/credenciais/renovar", "post"),
]


@pytest.mark.parametrize("rota,metodo", NOVAS)
def test_openapi_lista_a_rota_nova(api, rota, metodo):
    http, *_ = api
    spec = http.get("/openapi.json").json()
    assert metodo in spec["paths"].get(rota, {}), f"{metodo.upper()} {rota} ausente do OpenAPI"


def test_plugin_uso_esta_marcada_como_obsoleta_na_documentacao(api):
    http, *_ = api
    descricao = http.get("/openapi.json").json()["paths"]["/plugin/uso"]["post"].get("description", "")
    assert "obsolet" in descricao.lower(), "PLAN-009 §5.6: /plugin/uso marcada como obsoleta no docstring"


# =====================================================================================================================
# 1. Configuração: Demo só com demo_habilitado (DN-15) e chave anti-abuso conferida em produção (§5.5)
# =====================================================================================================================
def test_config_demo_nasce_desligado_e_sem_chave():
    from app.config import Settings

    s = Settings(_env_file=None)
    assert hasattr(s, "demo_habilitado"), "Settings sem demo_habilitado (§5.5)"
    assert hasattr(s, "antiabuso_chave"), "Settings sem antiabuso_chave (§5.5)"
    assert s.demo_habilitado is False and s.antiabuso_chave == ""


def _producao(**extra):
    from app.config import Settings

    base = dict(
        _env_file=None, orbita_env="production", asaas_sim_enabled=False, cookie_secure=True, smtp_host="smtp.exemplo.com",
        asaas_webhook_token="t" * 40, asaas_api_key="chave-de-teste-nao-e-da-simulacao", auth_codigo_na_resposta=False,
        plugin_servidor_token=SEGREDO,
    )
    return Settings(**{**base, **extra})


@pytest.mark.parametrize("chave", ["", "curta-demais"])
def test_producao_com_demo_ligado_exige_chave_de_32_caracteres(chave):
    from app.config import problemas_de_producao

    assert hasattr(_producao(), "demo_habilitado"), "Settings sem demo_habilitado (§5.5)"
    erros = problemas_de_producao(_producao(demo_habilitado=True, antiabuso_chave=chave))
    assert any("ANTIABUSO_CHAVE" in e for e in erros), erros


def test_producao_aceita_demo_ligado_com_chave_longa_e_demo_desligado_sem_chave():
    from app.config import problemas_de_producao

    assert hasattr(_producao(), "demo_habilitado"), "Settings sem demo_habilitado (§5.5)"
    assert not any("ANTIABUSO_CHAVE" in e for e in problemas_de_producao(_producao(demo_habilitado=True, antiabuso_chave=ANTIABUSO_TESTE)))
    assert not any("ANTIABUSO_CHAVE" in e for e in problemas_de_producao(_producao(demo_habilitado=False, antiabuso_chave="")))


# =====================================================================================================================
# 2. POST /billing/demo
# =====================================================================================================================
def test_demo_sem_sessao_401(api):
    http, *_ = api
    erro_billing(http.post("/billing/demo", json=ACEITE), 401, "sem_sessao")


def test_demo_desligado_responde_404_indisponivel(api):
    """Padrão de produção (DN-15): sem demo_habilitado a ativação é recusada, com o formato do módulo."""
    http, _, banco = api
    c = conta(http, banco)
    erro_billing(c.post("/billing/demo", json=ACEITE), 404, "indisponivel")
    assert c.get("/billing/plano").json().get("plano") is None


def test_demo_ativa_201_com_o_formato_do_contrato(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    antes = time.time()
    r = c.post("/billing/demo", json=ACEITE)
    depois = time.time()
    assert r.status_code == 201, (r.status_code, r.text)
    d = r.json()
    assert set(d) == {"plano", "ativado_em", "termina_em", "aparelhos_max"}, d
    assert d["plano"] == "demo"
    ativado, termina = elevar_instante(d["ativado_em"]), elevar_instante(d["termina_em"])
    assert antes - 5 <= ativado <= depois + 5  # relógio do servidor (T-04)
    assert abs((termina - ativado) - SETE_DIAS) <= 1  # 7 x 24 h exatas (DN-08)
    assert d["aparelhos_max"] == 1  # DN-06, padrão provisório
    assert r.headers["content-type"].startswith("application/json")


def test_demo_repetido_com_demo_vigente_responde_200_com_o_mesmo_demo(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    primeiro = ativar_demo(c)
    r = c.post("/billing/demo", json=ACEITE)
    assert r.status_code == 200, (r.status_code, r.text)
    assert r.json() == primeiro  # idempotente por conta: clique duplo não cria outro Demo


def test_demo_nao_e_assinatura_nem_cria_cliente_no_asaas(api, monkeypatch):
    """RF-B07 / DN-09: sem cartão, sem Asaas; o Demo não aparece como assinatura."""
    ligar_demo(monkeypatch)
    http, store, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    erro_billing(c.get("/billing/assinatura"), 404, "sem_assinatura")
    assert banco.um("SELECT 1 FROM assinaturas WHERE usuario_id = 'u1'") is None
    assert banco.um("SELECT 1 FROM assinantes WHERE usuario_id = 'u1'") is None


def test_demo_recusas_409_tem_sempre_a_mesma_mensagem(api, monkeypatch):
    """T-19: a recusa não diz por que (Demo usado, assinante, ex-assinante, assinatura pendente)."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    mensagens = []

    # (a) assinante com acesso
    a = conta(http, banco, "u1")
    pagar(a, "bronze")
    mensagens.append(erro_billing(a.post("/billing/demo", json=ACEITE), 409, "demo_indisponivel")["mensagem"])
    # (b) ex-assinante (já pagou, hoje sem acesso)
    banco.executar("UPDATE assinaturas SET status_acesso = 'cancelado' WHERE usuario_id = 'u1'")
    mensagens.append(erro_billing(a.post("/billing/demo", json=ACEITE), 409, "demo_indisponivel")["mensagem"])
    # (c) assinatura pendente (Pix ainda não pago)
    b = conta(http, banco, "u2")
    assert assinar(b, "pix", "prata").status_code == 201
    mensagens.append(erro_billing(b.post("/billing/demo", json=ACEITE), 409, "demo_indisponivel")["mensagem"])
    # (d) a conta já teve Demo (vencido e encerrado)
    c = conta(http, banco, "u3")
    ativar_demo(c)
    fim = vencer_demo(banco, "u3")
    banco.executar("UPDATE demos SET encerrado_em = ?, motivo_fim = 'prazo' WHERE usuario_id = 'u3'", fim)
    mensagens.append(erro_billing(c.post("/billing/demo", json=ACEITE), 409, "demo_indisponivel")["mensagem"])

    assert set(mensagens) == {MENSAGEM_DEMO_INDISPONIVEL}, mensagens


def test_demo_com_operacao_de_cobranca_em_andamento_responde_409_em_andamento(api, monkeypatch):
    """A ativação usa a mesma reserva `uma_operacao_por_vez` do `assinar` (T-18)."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    banco.executar("INSERT INTO operacoes_cobranca (usuario_id, iniciada) VALUES ('u1', ?)", time.time())
    erro_billing(c.post("/billing/demo", json=ACEITE), 409, "em_andamento")
    assert c.get("/billing/plano").json().get("plano") != "demo"


def test_demo_limite_brando_por_ip_responde_429(api, monkeypatch):
    """DN-10 (padrão provisório): 3 ativações por IP em 24 h; a 4ª, de outra conta no mesmo IP, recebe 429."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = cliente(http)
    for i in range(1, 4):
        entrar(c, banco, f"d{i}", f"d{i}@exemplo.com")
        ativar_demo(c)
    entrar(c, banco, "d4", "d4@exemplo.com")
    erro_billing(c.post("/billing/demo", json=ACEITE), 429, "muitas_ativacoes")
    assert c.get("/billing/plano").json().get("plano") != "demo"


def test_demo_conta_suspensa_nao_ativa(api, monkeypatch):
    """O contrato lista 403 `conta_suspensa`; hoje a sessão de conta suspensa já morre (auth.py:234), então 401 também vale.
    O que não pode acontecer é ativar."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    r = c.post("/billing/demo", json=ACEITE)
    assert r.status_code in (401, 403), (r.status_code, r.text)
    assert isinstance(r.json().get("detail"), dict), r.json()  # formato do módulo, não o 404 "Not Found" de rota ausente
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'u1'") is None


@pytest.mark.parametrize(
    "corpo",
    [
        None,  # sem corpo
        {},  # sem aceite
        {"aceite_termos": False},
        {"aceite_termos": None},
        {"aceite_termos": "sim"},
        {"aceite_termos": "a" * 50_000},  # campo gigante, abaixo do limite de 64 KB
        {"aceite_termos": True, "dias": 365},  # atribuição em massa (T-06)
        {"aceite_termos": True, "termina_em": 9999999999},
        {"aceite_termos": True, "aparelhos": 50},
        {"aceite_termos": True, "plano": "ouro"},
        {"aceite_termos": True, "x": "a" * 50_000},  # extra gigante
    ],
)
def test_demo_corpo_invalido_ou_com_campo_extra_422(api, corpo):
    http, _, banco = api
    c = conta(http, banco)
    r = c.post("/billing/demo") if corpo is None else c.post("/billing/demo", json=corpo)
    assert r.status_code == 422, (r.status_code, r.text[:200])
    assert c.get("/billing/plano").json().get("plano") != "demo"


def test_demo_corpo_gigante_413_e_nada_e_criado(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    r = c.post("/billing/demo", content=b'{"aceite_termos":true,"x":"' + GRANDE + b'"}', headers=JSON)
    assert r.status_code == 413 and r.json()["codigo"] == "pedido_grande"
    assert c.get("/billing/plano").json().get("plano") != "demo"


@pytest.mark.parametrize("origem", ORIGENS_ESTRANGEIRAS)
def test_demo_origin_estrangeira_403_e_nada_e_criado(api, monkeypatch, origem):
    """T-14 (CSRF): Origin de outro site recusada; o próprio site passa."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    r = c.post("/billing/demo", json=ACEITE, headers={"Origin": origem})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada", (r.status_code, r.text)
    assert c.get("/billing/plano").json().get("plano") != "demo"
    ok = c.post("/billing/demo", json=ACEITE, headers={"Origin": get_settings().site_url})
    assert ok.status_code == 201, (ok.status_code, ok.text)


# =====================================================================================================================
# 3. GET /billing/plano (aditivo)
# =====================================================================================================================
def test_plano_sem_sessao_401(api):
    http, *_ = api
    erro_billing(http.get("/billing/plano"), 401, "sem_sessao")


def test_plano_chaves_antigas_continuam_iguais(api):
    """Compatibilidade (Hyrum): plano, status_acesso e tem_acesso não mudam de nome nem de valor para quem não tem Demo."""
    http, _, banco = api
    c = conta(http, banco)
    r = c.get("/billing/plano")
    assert r.status_code == 200
    d = r.json()
    assert d["plano"] is None and d["status_acesso"] is None and d["tem_acesso"] is False
    pagar(c, "prata")
    d = c.get("/billing/plano").json()
    assert d["plano"] == "prata" and d["status_acesso"] == "ativo" and d["tem_acesso"] is True


def test_plano_ganha_a_chave_demo_sem_perder_as_antigas(api):
    http, _, banco = api
    c = conta(http, banco)
    d = c.get("/billing/plano").json()
    assert set(d) == {"plano", "status_acesso", "tem_acesso", "demo"}, d
    assert d["demo"] is None


def test_plano_com_demo_vigente(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    demo = ativar_demo(c)
    d = c.get("/billing/plano").json()
    assert set(d) == {"plano", "status_acesso", "tem_acesso", "demo"}, d
    assert d["plano"] == "demo" and d["status_acesso"] == "demo" and d["tem_acesso"] is True
    assert set(d["demo"]) == {"termina_em", "encerrado"}
    assert d["demo"]["encerrado"] is False
    assert elevar_instante(d["demo"]["termina_em"]) == pytest.approx(elevar_instante(demo["termina_em"]), abs=1)


def test_plano_com_demo_encerrado_nao_da_acesso(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    fim = vencer_demo(banco, "u1")
    banco.executar("UPDATE demos SET encerrado_em = ?, motivo_fim = 'prazo' WHERE usuario_id = 'u1'", fim)
    d = c.get("/billing/plano").json()
    assert d["tem_acesso"] is False and d["plano"] != "demo"
    assert d["demo"]["encerrado"] is True


def test_plano_pago_prevalece_sobre_o_demo_e_guarda_o_historico(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    pagar(c, "bronze")
    d = c.get("/billing/plano").json()
    assert d["plano"] == "bronze" and d["status_acesso"] == "ativo" and d["tem_acesso"] is True
    assert set(d["demo"]) == {"termina_em", "encerrado"} and isinstance(d["demo"]["encerrado"], bool)


# =====================================================================================================================
# 4. POST /billing/assinatura e PUT /billing/assinatura/plano: Demo não é cobrável nem trocável (RF-B07, T-06)
# =====================================================================================================================
@pytest.mark.parametrize("plano", ["demo", "Demo", "DEMO"])
def test_assinar_com_plano_demo_422_e_nada_e_criado(api, plano):
    http, store, banco = api
    c = conta(http, banco)
    r = assinar(c, "pix", plano)
    assert r.status_code == 422, (r.status_code, r.text[:200])
    erro_billing(c.get("/billing/assinatura"), 404, "sem_assinatura")


@pytest.mark.parametrize("plano", ["demo", "Demo"])
def test_trocar_para_plano_demo_422_e_o_plano_continua(api, plano):
    http, _, banco = api
    c = conta(http, banco)
    r = c.put("/billing/assinatura/plano", json={"plano": plano})
    assert r.status_code == 422, (r.status_code, r.text[:200])  # 422 vem antes do 404 de "sem assinatura"
    pagar(c, "bronze")
    r = c.put("/billing/assinatura/plano", json={"plano": plano})
    assert r.status_code == 422, (r.status_code, r.text[:200])
    assert c.get("/billing/plano").json()["plano"] == "bronze"


# =====================================================================================================================
# 5. GET /plugin/aparelhos
# =====================================================================================================================
def test_aparelhos_sem_sessao_401_e_o_segredo_do_servidor_nao_serve(api, mcp):
    http, *_ = api
    assert http.get("/plugin/aparelhos").status_code == 401
    assert http.get("/plugin/aparelhos", headers=CAB).status_code == 401  # função: rota do cliente, não do servidor MCP


def test_aparelhos_pago_sem_conexoes(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    r = c.get("/plugin/aparelhos")
    assert r.status_code == 200, (r.status_code, r.text)
    assert r.json() == {"limite": 2, "usados": 0, "aparelhos": []}


def test_aparelhos_formato_e_sem_token_nem_hash(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "prata")
    token, aparelho_id = emitir(banco, "u1")
    assert c.post("/plugin/simular-conexao").status_code == 204
    r = c.get("/plugin/aparelhos")
    assert r.status_code == 200, (r.status_code, r.text)
    d = r.json()
    assert set(d) == {"limite", "usados", "aparelhos"}
    assert d["limite"] == 2 and d["usados"] == 2 and len(d["aparelhos"]) == 2
    for a in d["aparelhos"]:
        assert set(a) == {"id", "nome", "ia", "conectado_em", "ultimo_uso"}, a
        assert HEX_ID.match(a["id"]), a["id"]
        assert isinstance(a["nome"], str) and a["nome"]
        elevar_instante(a["conectado_em"])
        assert a["ultimo_uso"] is None or elevar_instante(a["ultimo_uso"])
    assert aparelho_id in {a["id"] for a in d["aparelhos"]}
    assert token not in r.text  # T-09: nunca o token
    assert "hash" not in r.text.lower() and "token" not in r.text.lower()  # nem o campo, nem o hash


def test_aparelhos_demo_tem_limite_1(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    r = c.get("/plugin/aparelhos")
    assert r.status_code == 200, (r.status_code, r.text)
    assert r.json() == {"limite": 1, "usados": 0, "aparelhos": []}


def test_aparelhos_so_lista_os_da_propria_conta(api, monkeypatch):
    """API1 (BOLA): a outra conta não vê os aparelhos da primeira."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    dona = conta(http, banco, "u1")
    pagar(dona, "bronze")
    _, aparelho_id = emitir(banco, "u1")
    outra = conta(http, banco, "u2")
    ativar_demo(outra)
    r = outra.get("/plugin/aparelhos")
    assert r.status_code == 200 and r.json()["aparelhos"] == [] and r.json()["usados"] == 0
    assert [a["id"] for a in dona.get("/plugin/aparelhos").json()["aparelhos"]] == [aparelho_id]


# =====================================================================================================================
# 6. DELETE /plugin/aparelhos/{id}
# =====================================================================================================================
def test_desconectar_sem_sessao_401(api, mcp):
    http, *_ = api
    assert http.delete("/plugin/aparelhos/" + "a" * 16).status_code == 401
    assert http.delete("/plugin/aparelhos/" + "a" * 16, headers=CAB).status_code == 401


def test_desconectar_o_proprio_aparelho_204_libera_a_vaga_e_revoga_a_credencial(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    t1, a1 = emitir(banco, "u1")
    t2, a2 = emitir(banco, "u1")
    r = c.delete(f"/plugin/aparelhos/{a1}")
    assert r.status_code == 204 and r.content == b"", (r.status_code, r.text)
    d = c.get("/plugin/aparelhos").json()
    assert d["usados"] == 1 and [a["id"] for a in d["aparelhos"]] == [a2]
    erro_plugin(http.post("/plugin/acesso", json={"token": t1}, headers=CAB), 401, "token_invalido")  # credencial morreu junto
    assert http.post("/plugin/acesso", json={"token": t2}, headers=CAB).status_code == 200  # a outra segue valendo
    assert c.post("/plugin/simular-conexao").status_code == 204  # a vaga voltou


def test_desconectar_aparelho_de_outra_conta_404_igual_ao_inexistente(api, monkeypatch):
    """T-03 / T-07: mesma resposta para "não é seu" e "não existe"; o aparelho da vítima continua vivo."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    vitima = conta(http, banco, "u1")
    pagar(vitima, "bronze")
    _, alvo = emitir(banco, "u1")
    atacante = conta(http, banco, "u2")
    ativar_demo(atacante)
    alheio = atacante.delete(f"/plugin/aparelhos/{alvo}")
    inexistente = atacante.delete("/plugin/aparelhos/" + "0" * 16)
    assert alheio.status_code == 404 and inexistente.status_code == 404, (alheio.status_code, inexistente.status_code)
    assert alheio.json() == inexistente.json()
    assert [a["id"] for a in vitima.get("/plugin/aparelhos").json()["aparelhos"]] == [alvo]


def test_repetir_o_delete_de_aparelho_ja_liberado_404(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    _, a1 = emitir(banco, "u1")
    assert c.delete(f"/plugin/aparelhos/{a1}").status_code == 204
    assert c.delete(f"/plugin/aparelhos/{a1}").status_code == 404  # documentado: não é idempotente


@pytest.mark.parametrize("id_", ["g" * 16, "A" * 16, "a" * 33, "a" * 5000, "..%2f..%2fetc"])
def test_desconectar_com_id_fora_do_formato_422(api, id_):
    """`id` max_length=32 e só [0-9a-f]."""
    http, _, banco = api
    c = conta(http, banco)
    assert c.delete(f"/plugin/aparelhos/{id_}").status_code == 422


def test_desconectar_em_excesso_429_muitas_desconexoes(api):
    """DN-04 (padrão provisório): 3 desconexões em 30 dias; a 4ª é recusada e o aparelho continua conectado."""
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    for _ in range(3):
        _, a = emitir(banco, "u1")
        assert c.delete(f"/plugin/aparelhos/{a}").status_code == 204
    _, quarto = emitir(banco, "u1")
    e = erro_plugin(c.delete(f"/plugin/aparelhos/{quarto}"), 429, "muitas_desconexoes")
    assert e["descricao"] == MENSAGEM_DESCONEXOES
    assert [a["id"] for a in c.get("/plugin/aparelhos").json()["aparelhos"]] == [quarto]


def test_desconectar_corpo_gigante_413_e_o_aparelho_continua(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    _, a1 = emitir(banco, "u1")
    r = c.request("DELETE", f"/plugin/aparelhos/{a1}", content=GRANDE, headers=JSON)
    assert r.status_code == 413 and r.json()["codigo"] == "pedido_grande"
    assert [a["id"] for a in c.get("/plugin/aparelhos").json()["aparelhos"]] == [a1]


@pytest.mark.parametrize("origem", ORIGENS_ESTRANGEIRAS)
def test_desconectar_origin_estrangeira_403_e_o_aparelho_continua(api, origem):
    """T-14 (CSRF)."""
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    _, a1 = emitir(banco, "u1")
    r = c.delete(f"/plugin/aparelhos/{a1}", headers={"Origin": origem})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada", (r.status_code, r.text)
    assert [a["id"] for a in c.get("/plugin/aparelhos").json()["aparelhos"]] == [a1]
    assert c.delete(f"/plugin/aparelhos/{a1}", headers={"Origin": get_settings().site_url}).status_code == 204


# =====================================================================================================================
# 7. POST /plugin/acesso (servidor MCP)
# =====================================================================================================================
def acessar(http, token, headers=CAB, **extra):
    return http.post("/plugin/acesso", json={"token": token, **extra}, headers=headers)


def test_acesso_desligado_sem_segredo_configurado_503(api, monkeypatch):
    http, *_ = api
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", "")
    erro_plugin(http.post("/plugin/acesso", json={"token": "x"}, headers={"X-Orbita-Servidor": ""}), 503, "desligada")


def test_acesso_sem_segredo_ou_com_segredo_errado_401_nao_autorizado(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    token, _ = emitir(banco, "u1")
    erro_plugin(http.post("/plugin/acesso", json={"token": token}), 401, "nao_autorizado")
    erro_plugin(acessar(http, token, headers={"X-Orbita-Servidor": "errado"}), 401, "nao_autorizado")
    # cabeçalho fora do ASCII (o httpx só aceita `str` ASCII; em bytes a requisição sai como um cliente real a mandaria)
    erro_plugin(acessar(http, token, headers={"X-Orbita-Servidor": "é-não-ascii-ñ".encode("utf-8")}), 401, "nao_autorizado")
    # o cookie da sessão do cliente não serve nesta rota (função: só o servidor MCP)
    erro_plugin(c.post("/plugin/acesso", json={"token": token}), 401, "nao_autorizado")


def test_acesso_200_formato_para_plano_pago(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "prata")
    token, aparelho_id = emitir(banco, "u1")
    r = acessar(http, token, ia="claude")
    assert r.status_code == 200, (r.status_code, r.text)
    d = r.json()
    assert set(d) == {"plano", "recursos", "expira_em", "aparelho_id"}, d  # sem e-mail, sem nome
    assert d["plano"] == "prata" and d["aparelho_id"] == aparelho_id
    assert d["recursos"] is not None
    assert elevar_instante(d["expira_em"]) > time.time()
    assert "u1@exemplo.com" not in r.text and "Teste Silva" not in r.text


def test_acesso_200_para_demo_vigente_e_expira_com_o_demo(api, mcp, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    demo = ativar_demo(c)
    token, _ = emitir(banco, "u1")
    r = acessar(http, token)
    assert r.status_code == 200, (r.status_code, r.text)
    assert r.json()["plano"] == "demo"
    assert elevar_instante(r.json()["expira_em"]) == pytest.approx(elevar_instante(demo["termina_em"]), abs=1)


def test_token_tem_o_mesmo_formato_em_todos_os_planos_e_cabe_no_limite_da_rota(api, mcp, monkeypatch):
    """RF-B08: opaco, sem prefixo que revele o plano; e cabe nos 64 caracteres aceitos por /plugin/acesso."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    pago = conta(http, banco, "u1")
    pagar(pago, "ouro")
    demo = conta(http, banco, "u2")
    ativar_demo(demo)
    tokens = [emitir(banco, "u1")[0], emitir(banco, "u2")[0]]
    for t in tokens:
        assert re.fullmatch(r"[A-Za-z0-9_-]+", t) and len(t) <= 64, t
    assert len(tokens[0]) == len(tokens[1])
    assert not any(t.lower().startswith(p) for t in tokens for p in ("demo", "bronze", "prata", "ouro"))


def test_acesso_token_inexistente_revogado_e_vencido_tem_a_mesma_resposta_401(api, mcp):
    """T-03: sem oráculo entre "nunca existiu", "revogado" e "vencido" (plano pago)."""
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    t_revogado, a_revogado = emitir(banco, "u1")
    t_vencido, a_vencido = emitir(banco, "u1")
    assert c.delete(f"/plugin/aparelhos/{a_revogado}").status_code == 204
    banco.executar(
        "UPDATE plugin_credenciais SET emitida_em = ?, expira_em = ? WHERE aparelho_id = ?",
        time.time() - 40 * 86400, time.time() - 10 * 86400, a_vencido,
    )
    respostas = [acessar(http, t) for t in ("nunca-existiu-" + "x" * 20, t_revogado, t_vencido)]
    for r in respostas:
        erro_plugin(r, 401, "token_invalido")
    assert respostas[0].json() == respostas[1].json() == respostas[2].json()


def test_acesso_conta_suspensa_403(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    token, _ = emitir(banco, "u1")
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    erro_plugin(acessar(http, token), 403, "conta_suspensa")


def test_acesso_plano_pago_sem_acesso_403_sem_acesso(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    token, _ = emitir(banco, "u1")
    banco.executar("UPDATE assinaturas SET status_acesso = 'atrasado' WHERE usuario_id = 'u1'")
    erro_plugin(acessar(http, token), 403, "sem_acesso")


def test_acesso_demo_vencido_403_demo_encerrado_na_hora_com_a_data(api, mcp, monkeypatch):
    """RF-B05: o acesso para na hora do vencimento, sem esperar a rotina; a mensagem traz a data."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    token, _ = emitir(banco, "u1")
    fim = vencer_demo(banco, "u1")
    e = erro_plugin(acessar(http, token), 403, "demo_encerrado")
    assert e["descricao"].startswith("Seu Demo da Órbita terminou em ")
    assert any(d in e["descricao"] for d in datas_possiveis(fim)), e["descricao"]
    assert "orbitafiscal.com.br/planos" in e["descricao"]


def test_acesso_com_demo_desligado_nega_mesmo_com_credencial_viva(api, mcp, monkeypatch):
    """Demo só vale com demo_habilitado (DN-15): desligar corta o acesso de quem está no Demo."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    token, _ = emitir(banco, "u1")
    assert acessar(http, token).status_code == 200
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    r = acessar(http, token)
    assert r.status_code == 403, (r.status_code, r.text)
    assert r.json()["codigo"] in {"demo_encerrado", "sem_acesso"}, r.json()


def test_acesso_troca_de_plano_invalida_a_credencial_antiga_401_token_desatualizado(api, mcp, monkeypatch):
    """RF-B11 / T-11: credencial do Demo depois de virar Bronze."""
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    token, _ = emitir(banco, "u1")
    assert acessar(http, token).status_code == 200
    pagar(c, "bronze")
    erro_plugin(acessar(http, token), 401, "token_desatualizado")


@pytest.mark.parametrize(
    "corpo",
    [
        {},  # sem token
        {"token": 123},
        {"token": None},
        {"token": "a" * 65},  # max 64
        {"token": "a" * 50_000},  # gigante, abaixo de 64 KB
        {"token": "a" * 20, "ia": "i" * 21},  # ia max 20
        {"token": "a" * 20, "ia": "i" * 50_000},
        {"token": "a" * 20, "email": "alguem@exemplo.com"},  # extra="forbid"
        {"token": "a" * 20, "hora": 1},  # T-04: hora vinda de fora é recusada
        {"token": "a" * 20, "plano": "ouro"},
        {"token": "a" * 20, "x": "a" * 50_000},
    ],
)
def test_acesso_corpo_invalido_ou_com_campo_extra_422(api, mcp, corpo):
    http, *_ = api
    r = http.post("/plugin/acesso", json=corpo, headers=CAB)
    assert r.status_code == 422, (r.status_code, r.text[:200])


def test_acesso_corpo_gigante_413(api, mcp):
    http, *_ = api
    r = http.post("/plugin/acesso", content=b'{"token":"' + GRANDE + b'"}', headers={**JSON, **CAB})
    assert r.status_code == 413 and r.json()["codigo"] == "pedido_grande"


@pytest.mark.parametrize("origem", ORIGENS_ESTRANGEIRAS)
def test_acesso_origin_estrangeira_403(api, mcp, origem):
    """Middleware global: chamada de navegador com Origin de outro site nunca chega à rota (servidor MCP não manda Origin)."""
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    token, _ = emitir(banco, "u1")
    r = acessar(http, token, headers={**CAB, "Origin": origem})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada", (r.status_code, r.text)
    assert acessar(http, token).status_code == 200  # sem Origin (servidor MCP) segue normalmente


# =====================================================================================================================
# 8. POST /plugin/credenciais/renovar (servidor MCP)
# =====================================================================================================================
def renovar(http, token, headers=CAB, **extra):
    return http.post("/plugin/credenciais/renovar", json={"token": token, **extra}, headers=headers)


def test_renovar_desligado_503_e_segredo_ausente_ou_errado_401(api, monkeypatch):
    http, *_ = api
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", "")
    erro_plugin(renovar(http, "x", headers={"X-Orbita-Servidor": ""}), 503, "desligada")
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", SEGREDO)
    erro_plugin(http.post("/plugin/credenciais/renovar", json={"token": "x"}), 401, "nao_autorizado")
    erro_plugin(renovar(http, "x", headers={"X-Orbita-Servidor": "errado"}), 401, "nao_autorizado")


def test_renovar_cookie_do_cliente_nao_serve(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    token, _ = emitir(banco, "u1")
    erro_plugin(c.post("/plugin/credenciais/renovar", json={"token": token}), 401, "nao_autorizado")


def test_renovar_200_devolve_token_novo_uma_vez_e_a_antiga_morre(api, mcp):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    antigo, aparelho_id = emitir(banco, "u1")
    r = renovar(http, antigo)
    assert r.status_code == 200, (r.status_code, r.text)
    d = r.json()
    assert set(d) == {"token", "expira_em"}, d
    assert isinstance(d["token"], str) and d["token"] != antigo and len(d["token"]) <= 64
    assert elevar_instante(d["expira_em"]) > time.time()
    ok = acessar(http, d["token"])
    assert ok.status_code == 200 and ok.json()["aparelho_id"] == aparelho_id  # mesmo aparelho, credencial nova
    erro_plugin(acessar(http, antigo), 401, "token_invalido")  # dentro da graça: 401 sem efeito colateral
    assert acessar(http, d["token"]).status_code == 200  # e a nova continua viva (a graça não revoga o aparelho)
    # renovar de novo com a antiga: não é seguro repetir (a resposta perdida exige nova autorização)
    erro_plugin(renovar(http, antigo), 401, "token_invalido")
    assert [a["id"] for a in c.get("/plugin/aparelhos").json()["aparelhos"]] == [aparelho_id]


def test_renovar_token_desconhecido_401(api, mcp):
    http, *_ = api
    erro_plugin(renovar(http, "nunca-existiu-" + "x" * 20), 401, "token_invalido")


def test_renovar_com_troca_de_plano_401_token_desatualizado(api, mcp, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    token, _ = emitir(banco, "u1")
    pagar(c, "bronze")
    erro_plugin(renovar(http, token), 401, "token_desatualizado")


def test_renovar_conta_suspensa_403_e_demo_vencido_403(api, mcp, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    a = conta(http, banco, "u1")
    pagar(a, "bronze")
    t_pago, _ = emitir(banco, "u1")
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    erro_plugin(renovar(http, t_pago), 403, "conta_suspensa")
    b = conta(http, banco, "u2")
    ativar_demo(b)
    t_demo, _ = emitir(banco, "u2")
    vencer_demo(banco, "u2")
    erro_plugin(renovar(http, t_demo), 403, "demo_encerrado")


@pytest.mark.parametrize(
    "corpo",
    [{}, {"token": 1}, {"token": "a" * 65}, {"token": "a" * 50_000}, {"token": "a" * 20, "ia": "claude"},
     {"token": "a" * 20, "expira_em": 1}, {"token": "a" * 20, "x": "a" * 50_000}],
)
def test_renovar_corpo_invalido_ou_com_campo_extra_422(api, mcp, corpo):
    http, *_ = api
    r = http.post("/plugin/credenciais/renovar", json=corpo, headers=CAB)
    assert r.status_code == 422, (r.status_code, r.text[:200])


def test_renovar_corpo_gigante_413(api, mcp):
    http, *_ = api
    r = http.post("/plugin/credenciais/renovar", content=b'{"token":"' + GRANDE + b'"}', headers={**JSON, **CAB})
    assert r.status_code == 413 and r.json()["codigo"] == "pedido_grande"


@pytest.mark.parametrize("origem", ORIGENS_ESTRANGEIRAS)
def test_renovar_origin_estrangeira_403_e_a_credencial_nao_gira(api, mcp, origem):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    token, _ = emitir(banco, "u1")
    r = renovar(http, token, headers={**CAB, "Origin": origem})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada", (r.status_code, r.text)
    assert acessar(http, token).status_code == 200  # a credencial original segue viva


# =====================================================================================================================
# 9. GET /plugin/status (aparelhos usados/limite; plano efetivo)
# =====================================================================================================================
def test_status_sem_sessao_401(api):
    http, *_ = api
    assert http.get("/plugin/status").status_code == 401


def test_status_pago_traz_aparelhos_usados_e_limite_sem_perder_as_chaves_antigas(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    d = c.get("/plugin/status").json()
    for k in ("ativo", "plano_ativo", "conectado", "primeira", "ultima", "ia"):
        assert k in d, k
    assert d["plano_ativo"] is True
    assert d["aparelhos"] == {"usados": 0, "limite": 2}, d
    emitir(banco, "u1")
    assert c.get("/plugin/status").json()["aparelhos"] == {"usados": 1, "limite": 2}


def test_status_com_demo_vigente_plano_ativo_e_limite_1(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    d = c.get("/plugin/status").json()
    assert d["plano_ativo"] is True
    assert d["aparelhos"] == {"usados": 0, "limite": 1}, d


def test_status_demo_vencido_ou_desligado_nao_e_plano_ativo(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    assert c.get("/plugin/status").json()["plano_ativo"] is True
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    assert c.get("/plugin/status").json()["plano_ativo"] is False  # Demo só com demo_habilitado
    monkeypatch.setattr(get_settings(), "demo_habilitado", True)
    vencer_demo(banco, "u1")
    assert c.get("/plugin/status").json()["plano_ativo"] is False


# =====================================================================================================================
# 10. POST /plugin/link (o Demo vale)
# =====================================================================================================================
def test_link_sem_sessao_401_e_sem_plano_403_sem_acesso(api):
    http, _, banco = api
    assert http.post("/plugin/link").status_code == 401
    c = conta(http, banco)
    erro_plugin(c.post("/plugin/link"), 403, "sem_acesso")


def test_link_com_plano_pago_201_como_hoje(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    r = c.post("/plugin/link")
    assert r.status_code == 201
    assert set(r.json()) == {"url", "expira_em", "arquivo", "demonstracao"}


def test_link_com_demo_vigente_201_e_o_zip_baixa(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    r = c.post("/plugin/link")
    assert r.status_code == 201, (r.status_code, r.text)
    d = r.json()
    assert set(d) == {"url", "expira_em", "arquivo", "demonstracao"} and d["demonstracao"] is True
    z = c.get(caminho(d["url"]))
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(z.content)) as arq:
        assert "orbita/.claude-plugin/plugin.json" in arq.namelist()


def test_link_com_demo_vencido_ou_desligado_403_sem_acesso(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    assert c.post("/plugin/link").status_code == 201
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    erro_plugin(c.post("/plugin/link"), 403, "sem_acesso")  # Demo só com demo_habilitado
    monkeypatch.setattr(get_settings(), "demo_habilitado", True)
    vencer_demo(banco, "u1")
    erro_plugin(c.post("/plugin/link"), 403, "sem_acesso")


def test_link_corpo_gigante_413_e_origin_estrangeira_403(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    r = c.post("/plugin/link", content=GRANDE, headers=JSON)
    assert r.status_code == 413
    r = c.post("/plugin/link", headers={"Origin": ESTRANGEIRA})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada"
    assert banco.um("SELECT 1 FROM downloads") is None  # nenhum link foi gerado
    assert c.post("/plugin/link").status_code == 201  # e a rota funciona com o Demo vigente


# =====================================================================================================================
# 11. POST /plugin/simular-conexao (só na simulação; cria a conexão pelo serviço, sem devolver token)
# =====================================================================================================================
def test_simular_conexao_sem_sessao_401(api):
    http, *_ = api
    assert http.post("/plugin/simular-conexao").status_code == 401


def test_simular_conexao_204_cria_aparelho_e_nao_devolve_token(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    r = c.post("/plugin/simular-conexao")
    assert r.status_code == 204 and r.content == b""
    d = c.get("/plugin/aparelhos").json()
    assert d["usados"] == 1 and d["aparelhos"][0]["ia"] == "claude"
    assert c.get("/plugin/status").json()["conectado"] is True


def test_simular_conexao_terceiro_aparelho_409_limite_de_aparelhos_com_a_lista(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    assert c.post("/plugin/simular-conexao").status_code == 204
    assert c.post("/plugin/simular-conexao").status_code == 204
    r = c.post("/plugin/simular-conexao")
    e = erro_plugin(r, 409, "limite_de_aparelhos")
    assert e["descricao"] == MENSAGEM_LIMITE_2  # DN-03
    lista = r.json()["aparelhos"]  # decisão do B1: a lista vem na chave `aparelhos`, como em GET /plugin/aparelhos
    assert len(lista) == 2
    for a in lista:
        assert {"nome", "ia", "conectado_em", "ultimo_uso"} <= set(a), a
    assert c.get("/plugin/aparelhos").json()["usados"] == 2  # nada passou do limite


def test_simular_conexao_demo_tem_so_uma_vaga(api, monkeypatch):
    ligar_demo(monkeypatch)
    http, _, banco = api
    c = conta(http, banco)
    ativar_demo(c)
    assert c.post("/plugin/simular-conexao").status_code == 204
    r = c.post("/plugin/simular-conexao")
    e = erro_plugin(r, 409, "limite_de_aparelhos")
    assert e["descricao"].startswith("Você já tem ") and e["descricao"].endswith("Desconecte um para conectar este.")
    assert len(r.json()["aparelhos"]) == 1


def test_simular_conexao_fora_da_simulacao_404(api, monkeypatch):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    monkeypatch.setattr(get_settings(), "asaas_sim_enabled", False)
    erro_plugin(c.post("/plugin/simular-conexao"), 404, "indisponivel")
    assert c.get("/plugin/aparelhos").json()["usados"] == 0


def test_simular_conexao_corpo_gigante_413_e_origin_estrangeira_403_sem_criar_aparelho(api):
    http, _, banco = api
    c = conta(http, banco)
    pagar(c, "bronze")
    assert c.post("/plugin/simular-conexao", content=GRANDE, headers=JSON).status_code == 413
    r = c.post("/plugin/simular-conexao", headers={"Origin": ESTRANGEIRA})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada"
    assert c.get("/plugin/aparelhos").json()["usados"] == 0


# =====================================================================================================================
# 12. POST /plugin/uso: sem mudança (obsoleta, mas igual ao de hoje)
# =====================================================================================================================
def test_uso_continua_igual_por_email_com_o_segredo(api, mcp):
    http, _, banco = api
    conta(http, banco)
    corpo = {"email": "u1@exemplo.com", "ia": "claude"}
    erro_plugin(http.post("/plugin/uso", json=corpo), 401, "nao_autorizado")
    erro_plugin(http.post("/plugin/uso", json=corpo, headers={"X-Orbita-Servidor": "errado"}), 401, "nao_autorizado")
    erro_plugin(http.post("/plugin/uso", json={"email": "ninguem@exemplo.com"}, headers=CAB), 404, "conta_desconhecida")
    r = http.post("/plugin/uso", json=corpo, headers=CAB)
    assert r.status_code == 204 and r.content == b""
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    erro_plugin(http.post("/plugin/uso", json=corpo, headers=CAB), 403, "conta_suspensa")


def test_uso_desligado_503_e_campos_gigantes_422(api, monkeypatch):
    http, *_ = api
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", "")
    erro_plugin(http.post("/plugin/uso", json={"email": "a@exemplo.com"}, headers={"X-Orbita-Servidor": ""}), 503, "desligada")
    monkeypatch.setattr(get_settings(), "plugin_servidor_token", SEGREDO)
    assert http.post("/plugin/uso", json={"email": "a" * 300}, headers=CAB).status_code == 422
    assert http.post("/plugin/uso", json={"email": "a@exemplo.com", "ia": "i" * 21}, headers=CAB).status_code == 422
    assert http.post("/plugin/uso", content=GRANDE, headers={**JSON, **CAB}).status_code == 413
    r = http.post("/plugin/uso", json={"email": "a@exemplo.com"}, headers={**CAB, "Origin": ESTRANGEIRA})
    assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada"
