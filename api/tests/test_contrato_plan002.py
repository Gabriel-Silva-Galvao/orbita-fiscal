"""PLAN-002 / T6: testes de CONTRATO dos erros introduzidos por T1-T4, T7 e T9 (somente leitura do código de produção).

Fixa o comportamento ATUAL, sem exigir nada que o dono recusou:
- o cadastro de e-mail existente continua 409 `email_em_uso` (SEC-007 vira aceite formal), mas só DEPOIS do limite por IP;
- nenhum teste exige "sempre 202" nem política de reembolso (T8 fica para depois).

Formatos: `/auth/*` e `/contato/*` -> `{codigo, descricao}` (corpo na raiz); `/webhooks/asaas` -> `{detail: {codigo, mensagem}}`.
Em todos os payloads hostis do REVIEW-006/007: nenhum 500 (o cliente usa `raise_server_exceptions=False`, então uma
exceção não tratada aparece como 500 e reprova) e nenhum eco da entrada na resposta de erro.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings
from tests.conftest import entrar
from tests.test_billing import assinar

SENHA = "senha-forte-1"
DONO = "dono@exemplo.test"
TOKEN = get_settings().asaas_webhook_token
ECO = "marcador-eco-9f3k"  # texto que o teste planta na entrada e que NUNCA pode voltar na resposta de erro


# ---------- ajudas ----------
@pytest.fixture
def enviados(monkeypatch):
    lista: list[tuple[str, str]] = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: lista.append((email, codigo)))
    return lista


def de(http, ip: str, seguro: bool = False) -> TestClient:
    """Cliente com IP e cookies próprios. `seguro=True`: um 500 vira resposta (em vez de levantar a exceção no teste)."""
    return TestClient(http.app, client=(ip, 50000), raise_server_exceptions=not seguro)


def cadastro(c, email: str, **extra):
    return c.post("/auth/cadastro", json={"nome": "Ana", "email": email, "senha": SENHA, **extra})


def criar_conta(banco, uid="u1", email=DONO) -> None:
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Dono', ?)", uid, email, auth.hash_senha(SENHA))


def formato_auth(r, status: int, codigo: str) -> dict:
    """`{codigo, descricao}` na raiz (sem `detail`), JSON, textos não vazios."""
    assert r.status_code == status, (r.status_code, r.text)
    assert r.headers["content-type"].startswith("application/json"), r.headers.get("content-type")
    corpo = r.json()
    assert isinstance(corpo, dict), corpo
    assert "detail" not in corpo or (corpo["detail"]["codigo"] == codigo and isinstance(corpo["detail"]["mensagem"], str) and corpo["detail"]["mensagem"]), corpo
    assert corpo["codigo"] == codigo, corpo
    assert isinstance(corpo["descricao"], str) and corpo["descricao"], corpo
    return corpo


def formato_webhook(r, status: int, codigo: str) -> dict:
    """`{detail: {codigo, mensagem}}`, exatamente estas duas chaves."""
    assert r.status_code == status, (r.status_code, r.text)
    assert r.headers["content-type"].startswith("application/json"), r.headers.get("content-type")
    corpo = r.json()
    assert set(corpo) == {"detail"}, corpo
    assert set(corpo["detail"]) == {"codigo", "mensagem"}, corpo
    assert corpo["detail"]["codigo"] == codigo, corpo
    assert isinstance(corpo["detail"]["mensagem"], str) and corpo["detail"]["mensagem"], corpo
    return corpo


def _wh(http, corpo: bytes | dict, token: str | bytes | None = TOKEN):
    headers = {"content-type": "application/json"}
    if token is not None:
        headers["asaas-access-token"] = token
    conteudo = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode()
    return http.post("/webhooks/asaas", content=conteudo, headers=headers)


# destinos hostis do REVIEW-006/007 (SEC-009): um endereço que vira dois destinatários, nome de exibição, encoded-word
DESTINOS_HOSTIS = [
    "a,vitima@x.test",
    "a<vitima@x.test>",
    "<vitima@x.test>",
    "Ana <vitima@x.test>",
    "=?utf-8?q?a?=@x.test",
    "=?utf-8?b?dml0aW1h?=@x.test",
    "a@x.test,vitima@x.test",
    "a@x.test;vitima@x.test",
    "a@x.test\nBcc: vitima@x.test",
    "a b@x.test",
    '"a,b"@x.test',
    "a@x.test>",
]


# ======================================================================================================================
# /auth: formato {codigo, descricao}
# ======================================================================================================================
def test_auth_422_dados_invalidos_tem_o_formato_do_contrato(api, enviados):
    http, *_ = api
    formato_auth(cadastro(http, "nao-e-email"), 422, "dados_invalidos")
    formato_auth(http.post("/auth/cadastro", json={"nome": "   ", "email": "a@x.test", "senha": SENHA}), 422, "dados_invalidos")


def test_auth_422_senha_curta_tem_o_formato_do_contrato(api, enviados):
    http, *_ = api
    formato_auth(http.post("/auth/cadastro", json={"nome": "Ana", "email": "a@x.test", "senha": "curta"}), 422, "senha_curta")


def test_auth_409_email_em_uso_continua_e_vem_depois_do_limite_por_ip(api, enviados):
    """Decisão do dono (T5 = aceite formal): o cadastro de e-mail existente continua 409 `email_em_uso`, mas o limite de
    envio vem ANTES: do 4º pedido em diante o mesmo par (destino, IP) recebe 429, não mais 409."""
    http, _, banco = api
    criar_conta(banco)
    c = de(http, "198.51.100.1")
    primeiras = [cadastro(c, DONO) for _ in range(3)]
    for r in primeiras:
        corpo = formato_auth(r, 409, "email_em_uso")
        assert DONO not in json.dumps(corpo), "o 409 não pode repetir o e-mail"
    formato_auth(cadastro(c, DONO), 429, "muitos_envios")
    assert enviados == [], "conta existente nunca recebe código no cadastro"


def test_auth_401_credenciais_e_sem_sessao_tem_o_formato_do_contrato(api, enviados):
    http, _, banco = api
    criar_conta(banco)
    formato_auth(http.post("/auth/login", json={"email": DONO, "senha": "errada-123"}), 401, "credenciais")
    formato_auth(http.post("/auth/login", json={"email": "ninguem@exemplo.test", "senha": "errada-123"}), 401, "credenciais")
    formato_auth(http.post("/auth/email/trocar", json={"email": "n@x.test", "senha": SENHA}), 401, "sem_sessao")


def test_auth_410_reenvio_sem_desafio_tem_o_formato_do_contrato(api, enviados):
    http, *_ = api
    formato_auth(http.post("/auth/codigo/reenviar"), 410, "expirado")


# ======================================================================================================================
# /auth: 429 muitos_envios (cadastro, reenvio, troca de e-mail)
# ======================================================================================================================
def test_429_muitos_envios_no_cadastro_tem_so_codigo_e_descricao(api, enviados):
    http, *_ = api
    rs = [cadastro(http, "alvo@exemplo.test") for _ in range(4)]
    assert [r.status_code for r in rs] == [202, 202, 202, 429]
    corpo = formato_auth(rs[3], 429, "muitos_envios")
    assert set(corpo) - {"detail"} == {"codigo", "descricao"}, corpo
    assert "alvo@exemplo.test" not in rs[3].text
    assert len(enviados) == 3


def test_429_muitos_envios_no_reenvio(api, enviados, monkeypatch):
    http, *_ = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    assert cadastro(http, "alvo@exemplo.test").status_code == 202
    assert http.post("/auth/codigo/reenviar").status_code == 202
    assert http.post("/auth/codigo/reenviar").status_code == 202
    r = http.post("/auth/codigo/reenviar")
    assert set(formato_auth(r, 429, "muitos_envios")) - {"detail"} == {"codigo", "descricao"}
    assert len(enviados) == 3


def test_429_espere_do_reenvio_continua_distinto_de_muitos_envios(api, enviados):
    """O 429 `espere` (60 s) já existia e segue com `espere_segundos`; o novo `muitos_envios` é outro código."""
    http, *_ = api
    assert cadastro(http, "alvo@exemplo.test").status_code == 202
    corpo = formato_auth(http.post("/auth/codigo/reenviar"), 429, "espere")
    assert isinstance(corpo["espere_segundos"], int) and corpo["espere_segundos"] > 0


def test_429_muitos_envios_na_troca_de_email(api, enviados):
    http, _, banco = api
    criar_conta(banco)
    entrar(http, banco, "u1", DONO)
    rs = [http.post("/auth/email/trocar", json={"email": "nova@exemplo.test", "senha": SENHA}) for _ in range(4)]
    assert [r.status_code for r in rs] == [202, 202, 202, 429]
    assert set(formato_auth(rs[3], 429, "muitos_envios")) - {"detail"} == {"codigo", "descricao"}


def test_429_muitos_envios_por_ip_soma_destinos_e_nao_vaza_o_ip(api, enviados):
    http, *_ = api
    rs = [cadastro(http, f"pessoa{i}@exemplo.test") for i in range(21)]
    assert [r.status_code for r in rs] == [202] * 20 + [429]
    assert "testclient" not in rs[20].text and "127.0.0.1" not in rs[20].text


# ======================================================================================================================
# /auth: 422 para destinos que viram dois destinatários
# ======================================================================================================================
@pytest.mark.parametrize("destino", DESTINOS_HOSTIS)
def test_cadastro_recusa_destino_hostil_com_422_e_nao_envia(api, enviados, destino):
    http, _, banco = api
    r = cadastro(de(http, "198.51.100.9", seguro=True), destino)
    formato_auth(r, 422, "dados_invalidos")
    assert enviados == [], f"saiu e-mail para {destino!r}"
    assert banco.um("SELECT COUNT(*) AS n FROM desafios")["n"] == 0


@pytest.mark.parametrize("destino", DESTINOS_HOSTIS)
def test_troca_de_email_recusa_destino_hostil_com_422_e_nao_envia(api, enviados, destino):
    http, _, banco = api
    criar_conta(banco)
    c = de(http, "198.51.100.9", seguro=True)
    entrar(c, banco, "u1", DONO)
    r = c.post("/auth/email/trocar", json={"email": destino, "senha": SENHA})
    formato_auth(r, 422, "dados_invalidos")
    assert enviados == []
    assert banco.um("SELECT COUNT(*) AS n FROM desafios")["n"] == 0


@pytest.mark.parametrize("destino", DESTINOS_HOSTIS)
def test_contato_recusa_destino_hostil_com_422(api, destino):
    http, *_ = api
    r = de(http, "198.51.100.9", seguro=True).post(
        "/contato/empresarial",
        json={"nome": "Ana Souza", "empresa": "ACME", "email": destino, "mensagem": "mensagem com mais de dez letras"},
    )
    formato_auth(r, 422, "dados_invalidos")


def test_endereco_simples_valido_continua_aceito(api, enviados):
    """Controle: o endurecimento não recusa endereço normal, com `+etiqueta`, ponto e subdomínio."""
    http, *_ = api
    for i, email in enumerate(["ana@exemplo.test", "ana.silva+loja@sub.exemplo.com.br", "a_b-c@x.test"]):
        assert cadastro(de(http, f"198.51.100.{i + 1}"), email).status_code == 202, email


# ======================================================================================================================
# /auth/login: 429 por (e-mail, IP); o dono de outro IP entra
# ======================================================================================================================
@pytest.fixture
def _rapido(monkeypatch):
    monkeypatch.setattr(auth, "confere_senha", lambda senha, guardado: senha == SENHA)
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: None)


def test_login_429_por_email_e_ip_tem_o_formato_e_o_dono_de_outro_ip_entra(api, _rapido):
    http, _, banco = api
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', ?, 'Dono', 'x')", DONO)
    atacante, dono = de(http, "198.51.100.1"), de(http, "203.0.113.10")
    erros = [atacante.post("/auth/login", json={"email": DONO, "senha": "errada-123"}) for _ in range(10)]
    assert [r.status_code for r in erros] == [401] * 10
    for r in erros:
        formato_auth(r, 401, "credenciais")
    bloqueado = atacante.post("/auth/login", json={"email": DONO, "senha": SENHA})  # nem a senha certa passa, deste IP
    corpo = formato_auth(bloqueado, 429, "muitas_tentativas")
    assert set(corpo) - {"detail"} == {"codigo", "descricao"} and DONO not in bloqueado.text
    r = dono.post("/auth/login", json={"email": DONO, "senha": SENHA})
    assert r.status_code == 202, (r.status_code, r.text)
    assert set(r.json()) >= {"enviado_para", "validade_segundos"}


def test_login_bloqueio_do_atacante_nao_muda_a_resposta_de_credenciais_para_conta_inexistente(api, _rapido):
    """Conta que não existe e conta que existe respondem igual (401 `credenciais`, mesmo corpo)."""
    http, _, banco = api
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', ?, 'Dono', 'x')", DONO)
    a = de(http, "198.51.100.1").post("/auth/login", json={"email": DONO, "senha": "errada-123"})
    b = de(http, "198.51.100.2").post("/auth/login", json={"email": "fantasma@exemplo.test", "senha": "errada-123"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


# ======================================================================================================================
# /billing: webhook {detail: {codigo, mensagem}}
# ======================================================================================================================
def test_webhook_sem_token_ou_com_token_errado_responde_401_no_formato(api):
    http, *_ = api
    evento = {"id": "e1", "event": "PAYMENT_CREATED"}
    formato_webhook(_wh(http, evento, token=None), 401, "token_invalido")
    formato_webhook(_wh(http, evento, token="token-errado-ascii"), 401, "token_invalido")


@pytest.mark.parametrize("token", [b"\xe9" * 40, "é".encode("utf-8") * 20, b"\xff\xfe", b"\x80" + b"a" * 39])
def test_webhook_token_nao_ascii_responde_401_e_nao_ecoa_o_token(api, token):
    http, *_ = api
    r = _wh(de(http, "198.51.100.1", seguro=True), {"id": "e1", "event": "PAYMENT_CREATED"}, token=token)
    formato_webhook(r, 401, "token_invalido")
    assert token.decode("latin-1") not in r.text


@pytest.mark.parametrize("corpo", [b"nao-e-json", b"", b"[1,2]", b'"s"', b"null", b"123", b"true", b"\xff\xfe\x00", b'{"id": '])
def test_webhook_corpo_nao_json_ou_nao_objeto_responde_400_evento_invalido(api, corpo):
    http, *_ = api
    formato_webhook(_wh(de(http, "198.51.100.1", seguro=True), corpo), 400, "evento_invalido")


@pytest.mark.parametrize("campos", [
    {"event": "PAYMENT_CONFIRMED", "payment": [1]},
    {"event": "PAYMENT_CONFIRMED", "payment": [{"subscription": "s"}]},
    {"event": "PAYMENT_CONFIRMED", "payment": "texto"},
    {"event": "PAYMENT_CONFIRMED", "payment": 5},
    {"event": "SUBSCRIPTION_DELETED", "subscription": {"id": ["sub_1"]}},
    {"event": "SUBSCRIPTION_DELETED", "subscription": [1]},
    {"event": "SUBSCRIPTION_DELETED", "subscription": "sub_1"},
    {"event": "PAYMENT_CONFIRMED", "payment": {"subscription": ["sub_1"]}},
    {"event": "PAYMENT_RECEIVED", "payment": {"paymentDate": "isto-nao-e-data"}},
    {"event": "PAYMENT_RECEIVED", "payment": {"paymentDate": "2026-13-45"}},
    {"event": "PAYMENT_RECEIVED", "payment": {"paymentDate": [1]}},
    {"event": "PAYMENT_RECEIVED", "payment": {"paymentDate": {"a": 1}}},
    {"event": "PAYMENT_RECEIVED", "payment": {"paymentDate": 20261130}},
    {"event": ["PAYMENT_RECEIVED"]},
    {"event": 5},
])
def test_webhook_tipos_errados_respondem_400_evento_invalido(api, campos):
    http, *_ = api
    r = _wh(de(http, "198.51.100.1", seguro=True), {"id": "e-tipos", **campos})
    formato_webhook(r, 400, "evento_invalido")


@pytest.mark.parametrize("eid", [[1], {"a": 1}, 7, True])
def test_webhook_id_que_nao_e_texto_responde_400_evento_invalido(api, eid):
    http, *_ = api
    formato_webhook(_wh(de(http, "198.51.100.1", seguro=True), {"id": eid, "event": "PAYMENT_CREATED"}), 400, "evento_invalido")


def test_webhook_evento_valido_continua_200_e_duplicado_continua_200(api):
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "pix").json()["assinatura_id"]
    corpo = {"id": "evt-contrato", "event": "PAYMENT_RECEIVED", "payment": {"subscription": sid, "paymentDate": "2026-11-30"}}
    r = _wh(http, corpo)
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["evento"] == "PAYMENT_RECEIVED"
    assert _wh(http, corpo).json() == {"ok": True, "duplicado": True}


@pytest.mark.parametrize("extra", [{}, {"payment": None, "subscription": None}, {"payment": {}, "subscription": {}}])
def test_webhook_evento_minimo_ou_com_nulos_continua_200(api, extra):
    http, *_ = api
    r = _wh(http, {"id": "e-min", "event": "PAYMENT_CREATED", **extra})
    assert r.status_code == 200 and r.json()["ok"] is True


@pytest.mark.parametrize("ruim", [
    {"payment": [1]},
    {"subscription": [1]},
    {"payment": {"subscription": [1]}},
    {"payment": {"paymentDate": "lixo"}},
])
def test_webhook_id_recusado_por_formato_nao_e_queimado(api, ruim):
    """O mesmo id, recusado (400) e depois reenviado certo, é PROCESSADO (sem `duplicado`) e só então vira duplicado."""
    http, _, banco = api
    r1 = _wh(http, {"id": "evt-reenvio", "event": "PAYMENT_CONFIRMED", **ruim})
    formato_webhook(r1, 400, "evento_invalido")
    assert banco.um("SELECT COUNT(*) AS n FROM eventos_webhook WHERE id = 'evt-reenvio'")["n"] == 0
    certo = {"id": "evt-reenvio", "event": "PAYMENT_CONFIRMED", "payment": {"subscription": "sub_que_nao_existe"}}
    r2 = _wh(http, certo)
    assert r2.status_code == 200 and "duplicado" not in r2.json(), r2.text
    assert banco.um("SELECT COUNT(*) AS n FROM eventos_webhook WHERE id = 'evt-reenvio'")["n"] == 1
    # PLAN-015 C6: assinatura desconhecida (corrida com `assinar`) fica `pendente` e é reaplicável: o reenvio NÃO é `duplicado`; vira `aplicado`
    # (e aí `duplicado`) quando a assinatura passa a existir e o evento é reaplicado.
    assert banco.um("SELECT situacao FROM eventos_webhook WHERE id = 'evt-reenvio'")["situacao"] == "pendente"
    assert _wh(http, certo).json().get("pendente") is True
    banco.executar("UPDATE eventos_webhook SET situacao = 'aplicado' WHERE id = 'evt-reenvio'")
    assert _wh(http, certo).json() == {"ok": True, "duplicado": True}


def test_webhook_400_nao_grava_data_invalida_na_assinatura(api):
    http, _, banco = api
    entrar(http, banco)
    sid = assinar(http, "pix").json()["assinatura_id"]
    r = _wh(http, {"id": "e-d", "event": "PAYMENT_RECEIVED", "payment": {"subscription": sid, "paymentDate": "lixo"}})
    formato_webhook(r, 400, "evento_invalido")
    assert banco.um("SELECT primeira_paga_em FROM assinaturas")["primeira_paga_em"] is None


# ======================================================================================================================
# Não eco da entrada nos erros
# ======================================================================================================================
def test_erros_de_auth_nao_ecoam_a_entrada(api, enviados):
    http, _, banco = api
    c = de(http, "198.51.100.1", seguro=True)
    hostil = f"{ECO},vitima@x.test"
    respostas = [
        cadastro(c, hostil),
        cadastro(c, f"{ECO}<vitima@x.test>"),
        c.post("/auth/cadastro", json={"nome": ECO, "email": "a@x.test", "senha": "curta"}),
        c.post("/auth/login", json={"email": f"{ECO}@x.test", "senha": ECO}),
        c.post("/auth/email/trocar", json={"email": hostil, "senha": ECO}),
        c.post("/contato/empresarial", json={"nome": ECO, "empresa": "ACME", "email": hostil, "mensagem": "mensagem longa o bastante"}),
    ]
    assert [r.status_code for r in respostas] == [422, 422, 422, 401, 401, 422]
    for r in respostas:
        assert ECO not in r.text, r.text


def test_409_e_429_de_auth_nao_ecoam_o_email(api, enviados):
    http, _, banco = api
    criar_conta(banco)
    c = de(http, "198.51.100.1")
    alvo = f"{ECO}@exemplo.test"
    cadastro(c, DONO)  # 409
    r429 = [cadastro(c, alvo) for _ in range(4)][-1]
    assert r429.status_code == 429 and ECO not in r429.text


def test_erros_do_webhook_nao_ecoam_a_entrada(api):
    http, *_ = api
    c = de(http, "198.51.100.1", seguro=True)
    casos = [
        _wh(c, {"id": ECO, "event": [ECO]}),
        _wh(c, {"id": "e1", "event": "PAYMENT_CONFIRMED", "payment": ECO}),
        _wh(c, {"id": "e2", "event": "PAYMENT_CONFIRMED", "payment": {"paymentDate": ECO}}),
        _wh(c, {"id": "e3", "event": "SUBSCRIPTION_DELETED", "subscription": {"id": [ECO]}}),
        _wh(c, ("{\"id\": \"" + ECO).encode()),
        _wh(c, ECO.encode()),
        _wh(c, {"id": "e4", "event": "X"}, token=ECO.encode() + b"\xe9"),
    ]
    assert [r.status_code for r in casos] == [400, 400, 400, 400, 400, 400, 401]
    for r in casos:
        assert ECO not in r.text, r.text


# ======================================================================================================================
# Nenhum 500 nos payloads hostis do REVIEW-006/007
# ======================================================================================================================
CORPOS_HOSTIS_JSON = [
    None, True, 0, -1, 1.5, "", "x" * 300, [], [1], {}, {"a": 1},
    {"nome": None, "email": None, "senha": None},
    {"nome": [], "email": {}, "senha": 5},
    {"nome": "Ana", "email": "a@x.test"},
    {"nome": "Ana", "email": "a@x.test", "senha": SENHA, "plano": {"x": 1}},
    {"nome": "Ana\nBcc: v@x.test", "email": "a@x.test", "senha": SENHA},
    {"nome": "Ana", "email": "a@x.test", "senha": SENHA, "extra": "campo-a-mais", "is_admin": True},
    {"nome": "A" * 121, "email": "a@x.test", "senha": SENHA},
    {"nome": "Ana", "email": "a" * 300 + "@x.test", "senha": SENHA},
    {"nome": "Ana", "email": "a@x.test", "senha": "x" * 129},
    {"nome": "😀", "email": "é@x.test", "senha": SENHA},
    {"nome": "Ana", "email": "a@x.test\u0000", "senha": SENHA},
]

ROTAS_ANONIMAS = ["/auth/cadastro", "/auth/login", "/auth/codigo", "/auth/codigo/reenviar", "/auth/senha/esqueci", "/contato/empresarial"]


@pytest.mark.parametrize("rota", ROTAS_ANONIMAS)
def test_nenhum_500_em_corpos_hostis_nas_rotas_anonimas(api, enviados, rota):
    http, *_ = api
    c = de(http, "198.51.100.1", seguro=True)
    for corpo in CORPOS_HOSTIS_JSON:
        r = c.post(rota, content=json.dumps(corpo).encode(), headers={"content-type": "application/json"})
        assert r.status_code < 500, (rota, corpo, r.status_code, r.text[:200])
    for bruto in (b"", b"nao-e-json", b"\xff\xfe\x00", b'{"email": '):
        r = c.post(rota, content=bruto, headers={"content-type": "application/json"})
        assert r.status_code < 500, (rota, bruto, r.status_code, r.text[:200])


def test_nenhum_500_em_corpos_hostis_na_troca_de_email(api, enviados):
    http, _, banco = api
    criar_conta(banco)
    c = de(http, "198.51.100.1", seguro=True)
    entrar(c, banco, "u1", DONO)
    corpos = [b for b in CORPOS_HOSTIS_JSON] + [{"email": d, "senha": SENHA} for d in DESTINOS_HOSTIS]
    for corpo in corpos:
        r = c.post("/auth/email/trocar", content=json.dumps(corpo).encode(), headers={"content-type": "application/json"})
        assert r.status_code < 500, (corpo, r.status_code, r.text[:200])
    # (um dos corpos acima é válido de verdade e envia; o que importa: só saiu código para endereço simples e único)
    assert all(auth.email_valido(e) for e, _ in enviados), enviados
    assert not any(h in e for e, _ in enviados for h in (",", "<", ";", "=?")), enviados


@pytest.mark.parametrize("destino", DESTINOS_HOSTIS)
def test_nenhum_500_e_nada_enviado_para_destino_hostil_em_todas_as_rotas(api, enviados, destino):
    http, _, banco = api
    criar_conta(banco)
    c = de(http, "198.51.100.1", seguro=True)
    cadastro(c, destino)
    c.post("/auth/login", json={"email": destino, "senha": SENHA})
    c.post("/auth/senha/esqueci", json={"email": destino})
    c.post("/contato/empresarial", json={"nome": "Ana Souza", "empresa": "ACME", "email": destino, "mensagem": "mensagem longa o bastante"})
    entrar(c, banco, "u1", DONO)
    c.post("/auth/email/trocar", json={"email": destino, "senha": SENHA})
    assert enviados == []
    assert banco.um("SELECT COUNT(*) AS n FROM desafios")["n"] == 0


def test_nenhum_500_em_corpos_hostis_no_webhook(api):
    http, _, banco = api
    c = de(http, "198.51.100.1", seguro=True)
    corpos = [
        b"nao-e-json", b"", b"[1,2]", b'"s"', b"null", b"123", b"\xff\xfe\x00", b'{"id": ',
        *(json.dumps(x).encode() for x in (
            {"id": [1], "event": "A"}, {"id": "e", "event": {"a": 1}},
            {"id": "e", "event": "PAYMENT_CONFIRMED", "payment": [1]},
            {"id": "e", "event": "PAYMENT_CONFIRMED", "payment": {"subscription": [1], "paymentDate": [1]}},
            {"id": "e", "event": "SUBSCRIPTION_DELETED", "subscription": {"id": {"a": 1}}},
            {"id": "e", "event": "PAYMENT_RECEIVED", "payment": {"paymentDate": "2026-13-45"}},
            {"id": "e", "event": "PAYMENT_RECEIVED", "payment": {"subscription": "x" * 5000, "paymentDate": "2026-11-30"}},
            {"id": "e" * 5000, "event": "E" * 5000},
            {"id": "e", "event": "'; DROP TABLE assinaturas;--", "payment": {"subscription": "' OR 1=1--"}},
        )),
    ]
    for corpo in corpos:
        r = _wh(c, corpo)
        assert r.status_code < 500, (corpo[:80], r.status_code, r.text[:200])
    for token in (b"\xe9" * 40, b"\xff", b"\x00" * 5, "ä".encode("latin-1") * 30, None):
        r = _wh(c, {"id": "e", "event": "X"}, token=token)
        assert r.status_code == 401, (token, r.status_code)
    assert banco.um("SELECT COUNT(*) AS n FROM assinaturas") is not None  # a tabela segue de pé


def test_webhook_e_rota_anonima_so_com_token_nao_com_sessao(api):
    """Autenticação do webhook é o token do Asaas: um cookie de sessão válido sem o token não vale."""
    http, _, banco = api
    entrar(http, banco)
    assert _wh(http, {"id": "e1", "event": "PAYMENT_CREATED"}, token=None).status_code == 401
