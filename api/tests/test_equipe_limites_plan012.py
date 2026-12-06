"""PLAN-012 C2: limites por pessoa da equipe (`app/equipe/limites.py`, tabela `equipe_uso`), limpeza de 2 dias e CORS com
`Idempotency-Key`. Pessoas e e-mails fictícios (`@orbita.test`)."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import rotinas
from app.config import get_settings
from app.db import Banco
from app.equipe import limites
from app.equipe.main import create_equipe_app
from app.servicos.base import ErroDeNegocio

S = get_settings()
T0 = 1_800_000_000.0


@pytest.fixture
def banco(tmp_path):
    b = Banco(str(tmp_path / "limites.db"))
    create_equipe_app(b)  # aplica as migrações (tabela equipe_uso, migração 12)
    return b


def _usos(banco, equipe_id="m1", acao="buscar_cliente") -> int:
    return banco.um("SELECT COUNT(*) AS n FROM equipe_uso WHERE equipe_id = ? AND acao = ?", equipe_id, acao)["n"]


# ---------------------------------------------------------------- tabela de limites (Q-05)

def test_limites_do_plano():
    assert limites.LIMITES == {
        "buscar_cliente": (60, 600),
        "ver_ficha": (120, 600),
        "ver_documento_inteiro": (10, 3600),
        "decidir_reembolso": (20, 3600),
    }
    assert limites.RETENCAO_SEGUNDOS == 2 * 86400
    # A janela mais longa precisa caber na guarda, senão a limpeza apagaria uso ainda contado.
    assert max(j for _, j in limites.LIMITES.values()) < limites.RETENCAO_SEGUNDOS


# ---------------------------------------------------------------- consumir

@pytest.mark.parametrize("acao", sorted(limites.LIMITES))
def test_aceita_ate_o_teto_e_recusa_o_seguinte_com_429_generico(banco, acao):
    maximo, _ = limites.LIMITES[acao]
    for i in range(maximo):
        limites.consumir(banco, "m1", acao, agora=T0 + i * 0.001)
    with pytest.raises(ErroDeNegocio) as e:
        limites.consumir(banco, "m1", acao, agora=T0 + 1)
    assert e.value.status == 429 and e.value.codigo == "limite_excedido"
    # Mensagem genérica: não diz a ação, o teto nem quando libera.
    assert acao not in e.value.mensagem and str(maximo) not in e.value.mensagem
    assert _usos(banco, "m1", acao) == maximo  # a tentativa recusada não é gravada


def test_janela_deslizante_libera_depois_do_tempo(banco):
    maximo, janela = limites.LIMITES["ver_documento_inteiro"]
    for _ in range(maximo):
        limites.consumir(banco, "m1", "ver_documento_inteiro", agora=T0)
    with pytest.raises(ErroDeNegocio):
        limites.consumir(banco, "m1", "ver_documento_inteiro", agora=T0 + janela - 1)
    limites.consumir(banco, "m1", "ver_documento_inteiro", agora=T0 + janela + 1)  # janela passou


def test_limite_e_por_pessoa_e_por_acao(banco):
    maximo, _ = limites.LIMITES["ver_documento_inteiro"]
    for _ in range(maximo):
        limites.consumir(banco, "m1", "ver_documento_inteiro", agora=T0)
    limites.consumir(banco, "m2", "ver_documento_inteiro", agora=T0)  # outra pessoa
    limites.consumir(banco, "m1", "buscar_cliente", agora=T0)  # outra ação
    with pytest.raises(ErroDeNegocio):
        limites.consumir(banco, "m1", "ver_documento_inteiro", agora=T0)


def test_acao_desconhecida_falha_fechada(banco):
    with pytest.raises(ValueError):
        limites.consumir(banco, "m1", "acao_inventada", agora=T0)
    assert banco.um("SELECT COUNT(*) AS n FROM equipe_uso")["n"] == 0


def test_a_linha_guarda_so_pessoa_acao_e_hora(banco):
    limites.consumir(banco, "m1", "buscar_cliente", agora=T0)
    cols = [c["name"] for c in banco.todos("PRAGMA table_info(equipe_uso)")]
    assert cols == ["id", "equipe_id", "acao", "quando"]
    assert banco.um("SELECT equipe_id, acao, quando FROM equipe_uso") == {"equipe_id": "m1", "acao": "buscar_cliente", "quando": T0}


def test_consumo_e_atomico_em_rajada(banco):
    """30 pedidos juntos para um teto de 10: exatamente 10 passam (a conferência e o registro são uma transação só)."""
    maximo, _ = limites.LIMITES["ver_documento_inteiro"]
    largada = threading.Barrier(30)

    def corre(_):
        largada.wait()
        try:
            limites.consumir(banco, "m1", "ver_documento_inteiro", agora=T0)
            return True
        except ErroDeNegocio:
            return False

    with ThreadPoolExecutor(max_workers=30) as pool:
        r = list(pool.map(corre, range(30)))
    assert r.count(True) == maximo and r.count(False) == 30 - maximo
    assert _usos(banco, "m1", "ver_documento_inteiro") == maximo


def test_consumo_e_atomico_entre_conexoes_do_mesmo_arquivo(tmp_path):
    """Dois `Banco` (duas conexões, travas de processo separadas) no mesmo arquivo, threads largando juntas: o `BEGIN IMMEDIATE`
    do SQLite é que segura o teto, não o lock do processo."""
    caminho = str(tmp_path / "duas_conexoes.db")
    a, b = Banco(caminho), Banco(caminho)
    create_equipe_app(a)
    maximo, _ = limites.LIMITES["ver_documento_inteiro"]
    largada = threading.Barrier(24)

    def corre(i):
        largada.wait()
        try:
            limites.consumir(a if i % 2 else b, "m1", "ver_documento_inteiro", agora=T0)
            return True
        except ErroDeNegocio:
            return False

    with ThreadPoolExecutor(max_workers=24) as pool:
        r = list(pool.map(corre, range(24)))
    assert r.count(True) == maximo and r.count(False) == 24 - maximo
    assert _usos(a, "m1", "ver_documento_inteiro") == maximo


# ---------------------------------------------------------------- limpeza (guarda de 2 dias)

def test_limpar_apaga_so_o_que_passou_de_2_dias(banco):
    banco.executar("INSERT INTO equipe_uso (equipe_id, acao, quando) VALUES ('m1', 'buscar_cliente', ?)", T0 - 2 * 86400 - 1)
    banco.executar("INSERT INTO equipe_uso (equipe_id, acao, quando) VALUES ('m1', 'buscar_cliente', ?)", T0 - 2 * 86400 + 60)
    assert limites.limpar(banco, T0) == 1
    assert _usos(banco) == 1


def test_a_rotina_limpeza_chama_a_limpeza_do_uso(banco):
    banco.executar("INSERT INTO equipe_uso (equipe_id, acao, quando) VALUES ('m1', 'ver_ficha', ?)", T0 - 3 * 86400)
    feito = rotinas.limpeza(banco, T0)
    assert feito["equipe_uso"] == 1
    assert banco.um("SELECT COUNT(*) AS n FROM equipe_uso")["n"] == 0


# ---------------------------------------------------------------- CORS: Idempotency-Key

@pytest.fixture
def equipe(tmp_path):
    return TestClient(create_equipe_app(Banco(str(tmp_path / "equipe.db"))))


def _preflight(http, origem, cabecalhos, metodo="POST", caminho="/equipe/v1/sessao"):
    return http.options(caminho, headers={
        "Origin": origem, "Access-Control-Request-Method": metodo, "Access-Control-Request-Headers": cabecalhos,
    })


@pytest.mark.parametrize("origem", [S.suporte_url, S.admin_url])
def test_preflight_aceita_idempotency_key(equipe, origem):
    r = _preflight(equipe, origem, "content-type, idempotency-key")
    assert r.status_code == 200, (r.status_code, r.text)
    permitidos = {h.strip().lower() for h in r.headers["access-control-allow-headers"].split(",")}
    # O Starlette soma sozinho os cabeçalhos "seguros" (accept, accept-language, content-language); fora eles, só o que o plano diz.
    assert {"content-type", "idempotency-key"} <= permitidos
    assert permitidos - {"accept", "accept-language", "content-language", "content-type", "idempotency-key"} == set()
    assert "*" not in permitidos
    assert r.headers["access-control-allow-origin"] == origem
    assert r.headers["access-control-allow-credentials"] == "true"


@pytest.mark.parametrize("extra", ["x-motivo", "authorization", "x-requested-with", "*"])
def test_preflight_continua_recusando_outros_cabecalhos(equipe, extra):
    r = _preflight(equipe, S.suporte_url, f"content-type, idempotency-key, {extra}")
    assert r.status_code == 400


def test_preflight_com_origem_estranha_continua_recusado(equipe):
    r = _preflight(equipe, "https://evil.example", "content-type, idempotency-key")
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers
