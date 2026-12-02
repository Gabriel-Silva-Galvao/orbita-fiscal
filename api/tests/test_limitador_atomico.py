"""PLAN-002 T1 (ARES-SEC-022): o limitador era "conferir e depois registrar" em dois passos, sem trava. Uma rajada
paralela passava toda pela conferência antes de a primeira falha ser registrada, e o teto de 10 virava 25+.
Agora `Limitador.tentar` confere e registra numa seção crítica só, e o login e o código usam a reserva."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app import auth

RAJADA = 30


def _rajada(fn, n: int = RAJADA) -> list:
    """Roda `fn(i)` em `n` threads que largam juntas (barreira), para abrir a janela da corrida."""
    largada = threading.Barrier(n)

    def corre(i):
        largada.wait()
        return fn(i)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(corre, range(n)))


def test_limitador_tentar_e_atomico():
    lim = auth.Limitador(60)
    resultados = _rajada(lambda _i: lim.tentar("alvo@exemplo.test", 10))
    assert resultados.count(True) == 10 and resultados.count(False) == RAJADA - 10
    # Depois do teto, continua recusando e não cria fila nova nem cresce a existente.
    assert lim.tentar("alvo@exemplo.test", 10) is False
    assert len(lim.filas) == 1 and len(next(iter(lim.filas.values()))) == 10


def test_tentar_recusado_nao_cria_chave_e_zerar_libera():
    lim = auth.Limitador(60)
    assert lim.tentar("a", 0) is False and lim.filas == {}  # teto zero: nada é registrado
    assert [lim.tentar("b", 2) for _ in range(3)] == [True, True, False]
    lim.zerar("b")
    assert lim.tentar("b", 2) is True


def test_tentar_respeita_a_janela(monkeypatch):
    lim = auth.Limitador(60)
    agora = time.time()
    assert lim.tentar("c", 1) is True and lim.tentar("c", 1) is False
    monkeypatch.setattr(auth.time, "time", lambda: agora + 61)
    assert lim.tentar("c", 1) is True  # a falha antiga saiu da janela


def test_rajada_paralela_de_senhas_erradas_nao_passa_do_teto(api, monkeypatch):
    """O scrypt só pode rodar para quem conseguiu reservar uma tentativa: no máximo LOGIN_MAX_FALHAS."""
    http, _, banco = api
    banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES ('u1', 'ana@exemplo.test', 'Ana', ?)",
                   auth.hash_senha("senha-forte-1"))
    chamadas = []

    def confere_lento(_senha, _guardado):
        chamadas.append(1)
        time.sleep(0.05)  # alarga a janela entre "conferir" e "registrar" do código antigo
        return False

    monkeypatch.setattr(auth, "confere_senha", confere_lento)

    def tenta(_i):
        c = TestClient(http.app)
        return c.post("/auth/login", json={"email": "ana@exemplo.test", "senha": "errada-123"}).status_code

    codigos = _rajada(tenta)
    assert len(chamadas) <= auth.LOGIN_MAX_FALHAS, f"scrypt rodou {len(chamadas)}x para um teto de {auth.LOGIN_MAX_FALHAS}"
    assert codigos.count(401) <= auth.LOGIN_MAX_FALHAS and codigos.count(429) >= RAJADA - auth.LOGIN_MAX_FALHAS


def test_rajada_paralela_de_codigos_errados_respeita_as_5_tentativas_do_desafio(api, monkeypatch):
    """Cada chute precisa reservar uma das 5 tentativas do desafio antes de ser comparado."""
    http, _, banco = api
    enviados: dict[str, str] = {}
    monkeypatch.setattr(auth, "enviar_codigo", lambda email, codigo: enviados.__setitem__(email, codigo))
    r = http.post("/auth/cadastro", json={"nome": "Ana", "email": "ana@exemplo.test", "senha": "senha-forte-1"})
    assert r.status_code == 202
    token = http.cookies.get(auth.COOKIE_DESAFIO)
    certo = enviados["ana@exemplo.test"]
    errado = "000000" if certo != "000000" else "111111"

    original = auth.hmac.compare_digest

    def compara_lento(a, b):
        time.sleep(0.05)  # alarga a janela entre ler as tentativas e gravar o decremento (código antigo)
        return original(a, b)

    monkeypatch.setattr(auth.hmac, "compare_digest", compara_lento)

    def chuta(_i):
        c = TestClient(http.app)
        c.cookies.set(auth.COOKIE_DESAFIO, token)
        resp = c.post("/auth/codigo", json={"codigo": errado})
        return resp.status_code, resp.json().get("codigo")

    resultados = _rajada(chuta)
    avaliados = [r for r in resultados if r == (400, "codigo_errado")]
    assert len(avaliados) <= auth.CODIGO_TENTATIVAS, f"{len(avaliados)} chutes avaliados para {auth.CODIGO_TENTATIVAS} tentativas"
    # O contador do desafio nunca fica negativo.
    assert banco.um("SELECT tentativas FROM desafios")["tentativas"] == 0
