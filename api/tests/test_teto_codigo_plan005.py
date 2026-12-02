"""PLAN-005 C1 (ARES-SEC-032, fecha o que restava do ARES-SEC-028; ARES-SEC-031).

O teto de códigos errados (ARES-SEC-002) usava a chave `codigo:{email}`: só o e-mail, somando todas as finalidades e todos
os IPs. Um anônimo criava dois desafios de cadastro com o e-mail da vítima (que ainda não tem conta), errava 10 códigos e
trancava o código certo da vítima (e, para quem já tem conta, o login). Agora a chave é por finalidade e por (e-mail, IP),
e o teto por e-mail (50) só recusa um IP que já errou para aquele e-mail: mesmo desenho do ARES-SEC-020.

PLAN-006 D1 (FINAL-REVIEW-3, B1): esse desenho vale SÓ para `cadastro`. Em login, senha e email o teto voltou a ser ABSOLUTO por
(finalidade, e-mail), de qualquer IP (o C1 o tinha enfraquecido: cada IP novo dava 10 chutes novos). Ver a seção PLAN-006 D1.

ARES-SEC-031: a leitura "este IP já falhou?" e a reserva da tentativa eram duas seções críticas; agora `tentar_e_ver` faz as
duas numa só. Os testes de rajada alargam a janela da leitura (sleep em `Limitador.bloqueado`) para provar isso."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import auth

SENHA = "senha-forte-1"
DONO = "dono@exemplo.test"
VITIMA = "vitima@exemplo.test"
IP_ATACANTE, IP_VITIMA = "198.51.100.1", "203.0.113.200"


@pytest.fixture
def enviados(monkeypatch):
    lista: list[tuple[str, str]] = []
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: lista.append((email, codigo)))
    return lista


def de(http, ip: str) -> TestClient:
    """Cliente com IP e cookies próprios."""
    return TestClient(http.app, client=(ip, 50000))


def cadastro(cliente, email: str):
    return cliente.post("/auth/cadastro", json={"nome": "Ana", "email": email, "senha": SENHA})


def login(cliente, email: str = DONO):
    return cliente.post("/auth/login", json={"email": email, "senha": SENHA})


def errado(certo: str) -> str:
    return "000000" if certo != "000000" else "111111"


def chutar(cliente, codigo: str, vezes: int = 1) -> list[int]:
    return [cliente.post("/auth/codigo", json={"codigo": codigo}).status_code for _ in range(vezes)]


def criar_conta(banco, uid: str = "u1", email: str = DONO) -> None:
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Dono', ?)", uid, email, auth.hash_senha(SENHA))


def semear(banco, cliente, email: str, finalidade: str = "cadastro", usuario_id: str | None = None) -> str:
    """Grava um desafio direto no banco (sem passar pelo limite de envio) e põe o cookie dele no cliente. Devolve o código certo."""
    token, codigo = f"tok-{time.time_ns()}", f"{time.time_ns() % 10**6:06d}"
    agora = time.time()
    banco.executar(
        "INSERT INTO desafios (token_hash, finalidade, email, nome, senha_hash, codigo_hash, expira, tentativas, enviado_em, usuario_id)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        auth._sha(token), finalidade, email, "Ana", auth.hash_senha(SENHA) if finalidade in ("cadastro", "senha") else None,
        auth._sha(codigo), agora + auth.CODIGO_VALIDADE, auth.CODIGO_TENTATIVAS, agora, usuario_id,
    )
    cliente.cookies.set(auth.COOKIE_DESAFIO, token)
    return codigo


def _rajada(fn, n: int) -> list:
    largada = threading.Barrier(n)

    def corre(i):
        largada.wait()
        return fn(i)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(corre, range(n)))


# ---------- ARES-SEC-032: a vítima confirma o cadastro ----------

def test_vitima_confirma_o_cadastro_mesmo_depois_que_o_atacante_satura_o_teto(api, enviados):
    """O atacante cria 2 desafios de cadastro com o e-mail da vítima e erra 10 códigos, de um IP. A vítima, de um IP novo,
    pede o cadastro e confirma o código certo: 200 e conta criada."""
    http, _, banco = api
    for _ in range(2):
        atacante = de(http, IP_ATACANTE)
        assert cadastro(atacante, VITIMA).status_code == 202
        chutar(atacante, errado(enviados[-1][1]), 5)  # os 5 chutes do desafio; 10 no total
    vitima = de(http, IP_VITIMA)
    assert cadastro(vitima, VITIMA).status_code == 202
    r = chutar(vitima, enviados[-1][1])
    assert r == [200], r
    assert banco.um("SELECT 1 FROM usuarios WHERE email=?", VITIMA)


def test_o_ip_do_atacante_continua_limitado_depois_de_10_erros(api, enviados):
    """Controle (o limite do SEC-002 não some): o IP que errou 10 vezes não confirma nem o código certo de um desafio novo."""
    http, *_ = api
    for _ in range(2):
        atacante = de(http, IP_ATACANTE)
        assert cadastro(atacante, VITIMA).status_code == 202
        chutar(atacante, errado(enviados[-1][1]), 5)
    terceiro = de(http, IP_ATACANTE)
    assert cadastro(terceiro, VITIMA).status_code == 202
    assert chutar(terceiro, enviados[-1][1]) == [429]


def test_teto_por_email_de_codigos_so_recusa_ip_que_ja_errou(api):
    """Como no SEC-020: 50 códigos errados de outros IPs enchem o teto por e-mail. O IP que já tinha errado para esse e-mail
    é recusado (mesmo longe dos 10 do par); um IP limpo ainda confirma o código certo."""
    http, _, banco = api
    sujo = de(http, "203.0.113.99")
    certo_do_sujo = semear(banco, sujo, VITIMA)
    assert chutar(sujo, errado(certo_do_sujo)) == [400]  # 1 erro: longe dos 10 do par (e-mail, IP)
    for n in range(5):  # + 50 erros de 5 outros IPs: o teto por e-mail (50) fica cheio
        atacante = de(http, f"198.51.100.{n + 1}")
        for _ in range(2):
            chutar(atacante, errado(semear(banco, atacante, VITIMA)), 5)
    assert chutar(sujo, certo_do_sujo) == [429]  # IP que já errou: recusado pelo teto por e-mail
    limpo = de(http, IP_VITIMA)
    assert chutar(limpo, semear(banco, limpo, VITIMA)) == [200]  # IP limpo, mesmo acima do teto


# ---------- ARES-SEC-032: finalidades separadas (cadastro x login) ----------

def test_codigos_errados_de_desafio_de_cadastro_nao_gastam_o_teto_do_login(api, enviados):
    """Quem já tem conta pode ter, de antes da conta, desafios de cadastro velhos. Erros neles não podem trancar o login do dono."""
    http, _, banco = api
    criar_conta(banco)
    atacante = de(http, IP_ATACANTE)
    for _ in range(2):
        chutar(atacante, errado(semear(banco, atacante, DONO, "cadastro")), 5)
    dono = de(http, IP_VITIMA)
    r = login(dono)
    assert r.status_code == 202, (r.status_code, r.json())
    assert chutar(dono, enviados[-1][1]) == [200]


def test_dez_codigos_errados_de_login_de_qualquer_ip_travam_o_login_de_todos_os_ips(api, enviados):
    """PLAN-006 D1 (ARES-SEC-002), SUBSTITUI `test_codigos_errados_de_um_ip_no_login_nao_impedem_o_dono_de_outro_ip`.

    O teste antigo exigia que o dono, de outro IP, ainda ganhasse desafio depois de 10 códigos de login errados do atacante.
    Isso é justamente o enfraquecimento do SEC-002 que o PLAN-005 C1 introduziu (FINAL-REVIEW-3, B1): o atacante que já tem
    a senha troca de IP e ganha 10 chutes novos a cada IP. O teto de códigos de LOGIN é absoluto por e-mail: 10 códigos
    errados na janela, de qualquer IP, e ninguém mais recebe desafio de login (nem o dono, de outro IP) até a janela passar.
    Quem chega aqui já passou da senha, então o teto não é enchível por anônimo (e não toca no limite de senhas do SEC-020,
    coberto em test_bloqueio_login.py)."""
    http, _, banco = api
    criar_conta(banco)
    for _ in range(2):
        atacante = de(http, IP_ATACANTE)
        assert login(atacante).status_code == 202
        chutar(atacante, errado(enviados[-1][1]), 5)
    for ip in (IP_VITIMA, IP_ATACANTE):  # o dono, de outro IP, e o próprio atacante
        r = login(de(http, ip))
        assert r.status_code == 429 and r.json()["codigo"] == "muitas_tentativas", (ip, r.status_code, r.json())


def test_o_dono_continua_entrando_de_outro_ip_enquanto_o_teto_de_codigos_nao_enche(api, enviados):
    """Controle (SEC-020 não reabre; o teto não é agressivo demais): com 9 códigos errados do atacante, o dono, de outro IP,
    entra com a senha e o código certos."""
    http, _, banco = api
    criar_conta(banco)
    atacante = de(http, IP_ATACANTE)
    assert login(atacante).status_code == 202
    chutar(atacante, errado(enviados[-1][1]), 5)
    atacante2 = de(http, IP_ATACANTE)
    assert login(atacante2).status_code == 202
    chutar(atacante2, errado(enviados[-1][1]), 4)  # 9 no total
    dono = de(http, IP_VITIMA)
    r = login(dono)
    assert r.status_code == 202, (r.status_code, r.json())
    assert chutar(dono, enviados[-1][1]) == [200]


# ---------- PLAN-006 D1 (ARES-SEC-002): teto ABSOLUTO por (finalidade, e-mail) em login, senha e e-mail ----------

TETO = 10  # auth.CODIGO_TETO_ABSOLUTO; o teste fixa o valor do contrato (o teto antigo do SEC-002 era 10 no total)


def test_codigos_de_login_tem_teto_absoluto_mesmo_com_ips_novos(api, enviados):
    """Atacante com a senha certa e 60 IPs: cada IP faz login (desafio novo) e dá 1 chute errado. Antes do C1 o teto era 10 no
    total; com o desenho por (e-mail, IP) cada IP novo era "limpo" e os 60 chutes eram avaliados. Agora só 10 podem ser avaliados
    (400); o resto é recusado (429), seja no login (sem desafio novo) seja no código."""
    http, _, banco = api
    criar_conta(banco)
    avaliados = recusados_no_login = 0
    for n in range(60):
        cliente = de(http, f"198.51.100.{n + 1}")
        if login(cliente).status_code != 202:
            recusados_no_login += 1
            continue
        status = chutar(cliente, errado(enviados[-1][1]))[0]
        assert status in (400, 429), status
        avaliados += status == 400
    assert avaliados <= TETO, f"{avaliados} códigos errados avaliados de 60 IPs (teto absoluto: {TETO}); {recusados_no_login} logins recusados"


def test_desafios_de_login_abertos_antes_do_teto_tambem_obedecem_a_ele(api, enviados):
    """O atacante abre 12 desafios (com a senha certa) ANTES de errar qualquer código e só então chuta, 1 por IP. O teto vale no
    ponto de conferência: os 10 primeiros chutes são avaliados e o 11º é recusado mesmo com o código certo."""
    http, _, banco = api
    criar_conta(banco)
    abertos = []
    for n in range(12):
        cliente = de(http, f"198.51.100.{n + 1}")
        assert login(cliente).status_code == 202
        abertos.append((cliente, enviados[-1][1]))
    resultados = [chutar(cliente, errado(certo))[0] for cliente, certo in abertos[:10]]
    assert resultados == [400] * TETO, resultados
    cliente, certo = abertos[10]
    assert chutar(cliente, certo) == [429]  # o código CERTO de um desafio aberto também é recusado: o teto está cheio


def test_o_sucesso_do_dono_nao_zera_os_erros_do_atacante(api, enviados):
    """9 erros do atacante e um login certo do dono, de outro IP: o acerto devolve a própria reserva, mas não apaga os erros
    dos outros. O atacante ainda tem 1 chute; o seguinte é recusado."""
    http, _, banco = api
    criar_conta(banco)
    for restantes in (5, 4):
        atacante = de(http, IP_ATACANTE)
        assert login(atacante).status_code == 202
        chutar(atacante, errado(enviados[-1][1]), restantes)
    dono = de(http, IP_VITIMA)
    assert login(dono).status_code == 202
    assert chutar(dono, enviados[-1][1]) == [200]
    novo = de(http, "198.51.100.77")
    assert login(novo).status_code == 202  # 9 erros: o teto ainda não encheu
    assert chutar(novo, errado(enviados[-1][1])) == [400]  # o 10º
    assert chutar(novo, errado(enviados[-1][1])) == [429]  # o 11º, mesmo no mesmo desafio com tentativas sobrando


@pytest.mark.parametrize("finalidade", ["senha", "email"])
def test_codigos_de_troca_de_senha_e_de_email_tem_teto_absoluto_mesmo_com_ips_novos(api, finalidade):
    """Mesma garantia na troca de senha e de e-mail (`/auth/confirmar`, exige sessão): uma sessão roubada usada de 30 IPs, cada
    um com 1 chute errado em desafios diferentes da mesma finalidade, não passa do teto por e-mail."""
    http, _, banco = api
    criar_conta(banco)
    banco.executar(
        "INSERT INTO sessoes (token_hash, usuario_id, expira, id, criada, ultimo_uso, aparelho, manter) VALUES (?,?,?,?,?,?,?,?)",
        auth._sha("sessao-roubada"), "u1", time.time() + 3600, "s1", time.time(), time.time(), "teste", 0,
    )
    destino = DONO if finalidade == "senha" else "novo@exemplo.test"
    avaliados = 0
    for n in range(30):
        cliente = de(http, f"198.51.100.{n + 1}")
        cliente.cookies.set(auth.COOKIE_SESSAO, "sessao-roubada")
        certo = semear(banco, cliente, destino, finalidade, usuario_id="u1")
        r = cliente.post("/auth/confirmar", json={"codigo": errado(certo)})
        assert r.status_code in (400, 429), (r.status_code, r.json())
        avaliados += r.status_code == 400
    assert avaliados <= TETO, f"{avaliados} códigos errados de {finalidade} avaliados de 30 IPs (teto absoluto: {TETO})"


def test_cadastro_continua_por_email_e_ip_e_nao_tem_teto_absoluto(api):
    """Controle (SEC-032): o desenho de cadastro NÃO muda. 20 IPs anônimos erram 1 código cada para o e-mail da vítima (20 > 10) e a
    vítima, de outro IP, ainda confirma o código certo."""
    http, _, banco = api
    for n in range(20):
        atacante = de(http, f"198.51.100.{n + 1}")
        assert chutar(atacante, errado(semear(banco, atacante, VITIMA))) == [400]
    vitima = de(http, IP_VITIMA)
    assert chutar(vitima, semear(banco, vitima, VITIMA)) == [200]


# ---------- ARES-SEC-032: criar a conta apaga os desafios de cadastro; reenviar recusa cadastro de e-mail com conta ----------

def test_criar_a_conta_apaga_os_desafios_de_cadastro_do_email(api, enviados):
    http, _, banco = api
    for _ in range(2):
        assert cadastro(de(http, IP_ATACANTE), VITIMA).status_code == 202
    vitima = de(http, IP_VITIMA)
    assert cadastro(vitima, VITIMA).status_code == 202
    assert chutar(vitima, enviados[-1][1]) == [200]
    restantes = banco.um("SELECT COUNT(*) AS n FROM desafios WHERE email=? AND finalidade='cadastro'", VITIMA)["n"]
    assert restantes == 0, f"sobraram {restantes} desafios de cadastro do e-mail que já tem conta"


def test_desafio_de_cadastro_do_atacante_nao_serve_depois_que_a_conta_existe(api, enviados):
    http, *_ = api
    atacante = de(http, IP_ATACANTE)
    assert cadastro(atacante, VITIMA).status_code == 202
    codigo_do_atacante = enviados[-1][1]
    vitima = de(http, IP_VITIMA)
    assert cadastro(vitima, VITIMA).status_code == 202
    assert chutar(vitima, enviados[-1][1]) == [200]
    assert chutar(atacante, codigo_do_atacante) == [410]  # o desafio sumiu: nada de 409 depois de gastar tentativa


def test_reenviar_recusa_desafio_de_cadastro_se_o_email_ja_tem_conta(api, enviados, monkeypatch):
    http, _, banco = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    c = de(http, IP_ATACANTE)
    assert cadastro(c, VITIMA).status_code == 202
    criar_conta(banco, "u9", VITIMA)  # a conta passou a existir depois do desafio
    antes = len(enviados)
    r = c.post("/auth/codigo/reenviar")
    assert r.status_code == 410 and r.json()["codigo"] == "expirado", (r.status_code, r.json())
    assert len(enviados) == antes, "o reenvio mandou código para um e-mail que já tem conta"
    assert banco.um("SELECT COUNT(*) AS n FROM desafios WHERE email=?", VITIMA)["n"] == 0


def test_reenviar_desafio_de_login_continua_funcionando(api, enviados, monkeypatch):
    """Controle: a recusa vale só para desafio de CADASTRO; o de login de quem tem conta continua sendo reenviado."""
    http, _, banco = api
    monkeypatch.setattr(auth, "REENVIO_ESPERA", 0)
    criar_conta(banco)
    c = de(http, IP_VITIMA)
    assert login(c).status_code == 202
    assert c.post("/auth/codigo/reenviar").status_code == 202
    assert chutar(c, enviados[-1][1]) == [200]


# ---------- ARES-SEC-031: ler "sujo/conhecido" e reservar numa seção crítica só ----------

def test_tentar_e_ver_devolve_o_estado_anterior_na_mesma_secao():
    lim = auth.Limitador(60)
    resultados = _rajada(lambda _i: lim.tentar_e_ver("k", 10), 30)
    assert sum(ok for ok, _ in resultados) == 10
    assert [r for r in resultados if r == (True, False)] == [(True, False)], "só uma requisição pode ter visto a chave vazia"
    assert lim.tentar_e_ver("k", 10) == (False, True)  # no teto: recusa e diz que já havia
    assert len(next(iter(lim.filas.values()))) == 10


@pytest.fixture
def leitura_lenta(monkeypatch):
    """Alarga a janela entre ler a fila e registrar a falha (como fez o verificador do REVIEW-008)."""
    original = auth.Limitador.bloqueado

    def lenta(self, chave, maximo):
        resposta = original(self, chave, maximo)
        time.sleep(0.05)
        return resposta

    monkeypatch.setattr(auth.Limitador, "bloqueado", lenta)


def test_rajada_de_ip_novo_com_teto_por_email_cheio_avalia_uma_senha_so(api, monkeypatch, enviados, leitura_lenta):
    """O teto por e-mail (50) enche com 5 IPs; uma rajada de 10 senhas de um 6º IP novo avalia 1 senha, não 10."""
    http, _, banco = api
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', ?, 'Dono', 'x')", DONO)
    chamadas: list[int] = []

    def confere(senha, _guardado):
        chamadas.append(1)
        return senha == SENHA

    monkeypatch.setattr(auth, "confere_senha", confere)
    for n in range(5):  # 50 senhas erradas de 5 IPs (sequencial)
        cliente = de(http, f"198.51.100.{n + 1}")
        for _ in range(10):
            cliente.post("/auth/login", json={"email": DONO, "senha": "errada-123"})
    chamadas.clear()
    _rajada(lambda _i: de(http, "203.0.113.50").post("/auth/login", json={"email": DONO, "senha": "errada-123"}).status_code, 10)
    assert len(chamadas) <= 1, f"{len(chamadas)} senhas avaliadas de um IP novo com o teto por e-mail cheio (desenho: 1)"


def test_rajada_de_ip_novo_com_teto_por_destino_cheio_envia_um_codigo_so(api, enviados, leitura_lenta):
    """O teto por destino (10/h) enche com 10 IPs; uma rajada de um 11º IP novo não pode mandar 3 códigos (desenho: 1)."""
    http, *_ = api
    for n in range(10):
        assert cadastro(de(http, f"198.51.100.{n + 1}"), VITIMA).status_code == 202
    antes = len(enviados)
    _rajada(lambda _i: cadastro(de(http, "203.0.113.50"), VITIMA).status_code, 6)
    assert len(enviados) - antes <= 1, f"{len(enviados) - antes} códigos enviados por uma rajada de um IP novo com o teto por destino cheio"
