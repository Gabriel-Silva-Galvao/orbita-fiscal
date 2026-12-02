"""Segurança (26/11/2026): a API travou com um e-mail montado para o regex antigo voltar atrás (ReDoS).
Estes testes garantem que o regex é linear, que texto grande é recusado antes de ser processado e que
o corpo do pedido tem limite."""
from __future__ import annotations

import time

from app.auth import EMAIL_RE


def test_regex_de_email_nao_volta_atras():
    for ataque in ("a@" + "." * 200_000 + " ", "a@" + "a." * 100_000 + " ", "a" * 200_000 + "@"):
        t = time.perf_counter()
        assert EMAIL_RE.match(ataque) is None
        assert time.perf_counter() - t < 0.05


def test_regex_aceita_e_recusa_o_que_deve():
    for ok in ("ana@exemplo.com", "a.b+c@sub.dominio.com.br", "x@y.io"):
        assert EMAIL_RE.match(ok), ok
    for ruim in ("ana@exemplo", "ana@@exemplo.com", "ana @exemplo.com", "ana@.com", "ana@exemplo..com", "@exemplo.com"):
        assert not EMAIL_RE.match(ruim), ruim


def test_regex_recusa_lista_de_destinatarios_e_encoded_word():
    """PLAN-002 T2 (ARES-SEC-009): o regex só aceita um endereço ASCII simples."""
    for ruim in ("a,vitima@x.test", "a<vitima@x.test>", '"a"@x.test', "a;b@x.test", "a1@=?utf-8?q?x=2ecom=2cvitima=40y?=.com",
                 "=?utf-8?q?vitima=40y=2ecom?=@x.com", "ana@exemplo.com\n", "ana@exemplo.çom", "ana@-x.com"):
        assert not EMAIL_RE.match(ruim), ruim
    for ok in ("nome.sobrenome+tag@dominio.com.br", "a@xn--80ak6aa92e.com", "a@exemplo.xn--p1ai", "O'Brien@exemplo.test"):
        assert EMAIL_RE.match(ok), ok


def test_regex_de_email_nao_volta_atras_com_os_casos_novos():
    """Entradas adversariais de até 254 caracteres (o limite de EMAIL_MAX) e as gigantes: sempre rápido (< 50 ms)."""
    ataques = [
        "a@" + "a." * 126 + "a",  # 254: muitos rótulos curtos
        "a@" + ("a" * 62 + ".") * 3 + "a" * 59 + "_",  # rótulos no limite, com um caractere proibido no fim
        "a@" + "a" * 61 + "-" * 100 + "." + "a" * 60,  # hífens em sequência dentro do rótulo
        "a" * 64 + "@" + "-" * 189,
        "=?" * 32 + "@x.com",
        "a." * 100 + "@x.com",  # parte local com muitos pontos
        "a@" + "a-" * 120 + "!",
        "a@" + "a." * 100_000 + " ",
        "a" * 200_000 + "@",
        "a@" + "-" * 200_000,
        ("a." * 100_000) + "@x.com",
    ]
    for ataque in ataques:
        t = time.perf_counter()
        assert EMAIL_RE.match(ataque) is None, ataque[:40]
        assert time.perf_counter() - t < 0.05, ataque[:40]


def test_email_gigante_volta_422_sem_travar(api):
    http, *_ = api
    t = time.perf_counter()
    r = http.post("/auth/cadastro", json={"nome": "Ana", "email": "a@" + "." * 50_000, "senha": "senha-forte-1"})
    assert r.status_code == 422 and time.perf_counter() - t < 1
    assert http.post("/auth/email/trocar", json={"email": "a" * 300}).status_code in (401, 422)


def test_corpo_acima_de_64kb_volta_413(api):
    http, *_ = api
    r = http.post("/auth/login", content=b'{"email":"' + b"a" * 70_000 + b'"}', headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert http.post("/auth/login", json={"email": "ana@exemplo.com", "senha": "x"}).status_code in (401, 404, 422)


def test_cabecalhos_de_seguranca_em_toda_resposta(api):
    """Regressão ARES-QA-004 (S7): a API não mandava nosniff, anti-clickjacking nem CSP (o ZAP apontou o nosniff)."""
    http, *_ = api
    for r in (http.get("/saude"), http.get("/auth/sessao"), http.post("/auth/login", content=b"x" * (70 * 1024),
                                                                      headers={"content-type": "application/json"})):
        assert r.headers["x-content-type-options"] == "nosniff", r.status_code
        assert r.headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "strict-transport-security" not in http.get("/saude").headers  # sem HTTPS (desenvolvimento), sem HSTS
    assert "content-security-policy" not in http.get("/docs").headers  # o Swagger do desenvolvimento precisa do CDN


def test_pedido_de_outra_origem_que_muda_estado_e_recusado(api):
    """Regressão do risco S8 (CSRF por subdomínio, parte da ARES-QA-004): a API aceitava POST com Origin de outro site
    (só o SameSite=Lax protegia). Agora Origin diferente do SITE_URL recebe 403 nos pedidos que mudam estado."""
    from app.config import get_settings

    http, *_ = api
    site = get_settings().site_url
    corpo = {"email": "ninguem@exemplo.test", "senha": "qualquer-1"}
    for origem in ("https://evil.orbitafiscal.com.br", "null", "http://localhost:9999"):
        r = http.post("/auth/login", json=corpo, headers={"Origin": origem})
        assert r.status_code == 403 and r.json()["codigo"] == "origem_recusada", origem
        assert http.delete("/auth/conta", headers={"Origin": origem}).status_code == 403
    # O próprio site, e chamadas sem Origin (servidor, webhook), seguem normalmente.
    assert http.post("/auth/login", json=corpo, headers={"Origin": site}).status_code == 401
    assert http.post("/auth/login", json=corpo).status_code == 401
    # GET não muda estado: não é barrado.
    assert http.get("/saude", headers={"Origin": "https://evil.example"}).status_code == 200
    # O preflight do CORS do site continua funcionando.
    r = http.options("/auth/login", headers={"Origin": site, "Access-Control-Request-Method": "POST"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == site
