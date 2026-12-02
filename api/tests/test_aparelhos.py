"""PLAN-009 / B3: limite de aparelhos do plugin (`app/servicos/acesso_plugin.py`), no nível de serviço (rotas = B4).

Escritos ANTES do código (vermelho esperado). Cobrem a §9.2: limite 2 (pago) e 1 (Demo), 3º aparelho -> 409 com a lista,
corrida com threads e com vários `Banco` no mesmo arquivo (vivas <= limite), listar sem token nem hash, desconectar o
próprio, BOLA (de outra conta -> 404), limite de desconexões, aparelho parado liberado, exclusão da conta revoga tudo e
limpeza. A liberação do cliente passa por `plugin_liberacoes` (decisão do orquestrador).
"""
from __future__ import annotations

import hashlib
import threading
from datetime import datetime

import pytest

from app import migracoes
from app.config import get_settings
from app.db import Banco
from app.servicos import acesso_plugin, contas, demo
from app.servicos.base import Ator, ErroDeNegocio

ANTIABUSO = "chave-antiabuso-ficticia-so-de-teste-0001"
DIA = 86400
SETE_DIAS = 7 * DIA
T0 = 1_800_000_000.0
MSG_LIMITE_2 = "Você já tem 2 aparelhos conectados. Desconecte um para conectar este."
MSG_LIMITE_1 = "Você já tem 1 aparelho conectado. Desconecte um para conectar este."
MSG_DESCONEXOES = "Você já desconectou 3 aparelhos nos últimos 30 dias. Fale com o suporte para liberar outro."


# ---------- ajudas ----------
@pytest.fixture
def banco(tmp_path):
    b = Banco(str(tmp_path / "ap.db"))
    with b.trava:
        migracoes.aplicar(b.con)
    return b


@pytest.fixture(autouse=True)
def _limpa_limite_por_ip():
    demo.LIMITADOR_IP.filas.clear()
    yield
    demo.LIMITADOR_IP.filas.clear()


@pytest.fixture
def ligado(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", True)


def conta(banco, uid="u1"):
    if not banco.um("SELECT 1 FROM usuarios WHERE id = ?", uid):
        banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Teste Silva', 'x')", uid, f"{uid}@exemplo.com")


def dar_plano(banco, uid="u1", plano="bronze", status="ativo"):
    conta(banco, uid)
    banco.executar(
        "INSERT OR IGNORE INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?, ?, 'Teste Silva', '52998224725', ?)",
        uid, f"{uid}@exemplo.com", f"cus_{uid}",
    )
    banco.executar(
        "INSERT OR REPLACE INTO assinaturas (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em)"
        " VALUES (?, ?, ?, 'pix', ?, '2026-11-01', '2026-11-01')",
        uid, f"sub_{uid}", plano, status,
    )


def ativar_demo(banco, uid="u1", agora=T0):
    conta(banco, uid)
    demo.ativar(banco, Ator.cliente(uid), uid, f"{uid}@exemplo.com", "10.0.0.1", agora)


def emitir(banco, uid="u1", ia="claude", agora=T0):
    return acesso_plugin.emitir_credencial(banco, Ator.cliente(uid), uid, ia=ia, agora=agora)


def liberar(banco, aparelho_id, uid="u1", agora=T0):
    return acesso_plugin.liberar_aparelho(banco, Ator.cliente(uid), uid, aparelho_id, agora)


def erro(chamada, *args, **kw) -> ErroDeNegocio:
    with pytest.raises(ErroDeNegocio) as e:
        chamada(*args, **kw)
    return e.value


def vivos(banco, uid="u1") -> list[dict]:
    return banco.todos("SELECT * FROM plugin_aparelhos WHERE usuario_id = ? AND liberado_em IS NULL ORDER BY vaga", uid)


def emails(banco, tipo):
    return banco.todos("SELECT destino FROM emails_saida WHERE tipo = ?", tipo)


def historico(banco, acao, uid="u1"):
    return banco.todos("SELECT ator_tipo, detalhe FROM historico_conta WHERE usuario_id = ? AND acao = ? ORDER BY id", uid, acao)


def _largar(n, alvo):
    barreira = threading.Barrier(n)
    saidas: list = [None] * n

    def roda(i):
        barreira.wait(10)
        try:
            saidas[i] = alvo(i)
        except BaseException as e:  # noqa: BLE001
            saidas[i] = e

    ts = [threading.Thread(target=roda, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    return saidas


# =====================================================================================================================
# 1. O limite (RF-C01/C02, DN-03, DN-06)
# =====================================================================================================================
def test_pago_conecta_dois_e_o_terceiro_409_com_a_lista(banco):
    dar_plano(banco)
    _, a1 = emitir(banco, ia="claude", agora=T0)
    _, a2 = emitir(banco, ia="chatgpt", agora=T0 + 10)
    e = erro(emitir, banco, agora=T0 + 20)
    assert (e.status, e.codigo, e.mensagem) == (409, "limite_de_aparelhos", MSG_LIMITE_2)
    assert isinstance(e, acesso_plugin.ErroLimiteDeAparelhos)
    assert [x["id"] for x in e.aparelhos] == [a1, a2]
    for x in e.aparelhos:
        assert set(x) == {"id", "nome", "ia", "conectado_em", "ultimo_uso"}
    assert [(x["nome"], x["ia"]) for x in e.aparelhos] == [("Claude", "claude"), ("ChatGPT", "chatgpt")]
    assert len(vivos(banco)) == 2  # nada passou do limite
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais")["n"] == 2


def test_demo_tem_so_uma_vaga_e_a_mensagem_no_singular(banco, ligado):
    ativar_demo(banco)
    emitir(banco)
    e = erro(emitir, banco, agora=T0 + 1)
    assert (e.status, e.codigo, e.mensagem) == (409, "limite_de_aparelhos", MSG_LIMITE_1)
    assert len(e.aparelhos) == 1 and len(vivos(banco)) == 1


@pytest.mark.parametrize("plano", ["bronze", "prata", "ouro"])
def test_todos_os_planos_pagos_tem_limite_2(banco, plano):
    dar_plano(banco, plano=plano)
    emitir(banco), emitir(banco)
    assert erro(emitir, banco).codigo == "limite_de_aparelhos"


def test_o_409_registra_limite_de_aparelhos_so_com_a_contagem(banco):
    dar_plano(banco)
    emitir(banco), emitir(banco)
    erro(emitir, banco)
    [h] = historico(banco, "limite_de_aparelhos")
    assert h["ator_tipo"] == "cliente" and "@" not in (h["detalhe"] or "") and "claude" not in (h["detalhe"] or "").lower()


def test_o_limite_e_por_conta(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    emitir(banco, "u1"), emitir(banco, "u1")
    emitir(banco, "u2"), emitir(banco, "u2")  # a lotação de u1 não afeta u2
    assert len(vivos(banco, "u1")) == 2 and len(vivos(banco, "u2")) == 2


def test_a_menor_vaga_livre_e_reaproveitada_e_as_vagas_ficam_dentro_do_limite(banco):
    dar_plano(banco)
    _, a1 = emitir(banco)
    _, a2 = emitir(banco)
    assert [v["vaga"] for v in vivos(banco)] == [1, 2]
    liberar(banco, a1)
    _, a3 = emitir(banco, agora=T0 + 5)
    assert {v["id"]: v["vaga"] for v in vivos(banco)} == {a2: 2, a3: 1}  # a vaga 1 voltou
    assert all(1 <= v["vaga"] <= 2 for v in vivos(banco))


def test_credencial_de_aparelho_liberado_nao_ocupa_vaga(banco):
    dar_plano(banco)
    for _ in range(3):
        _, a = emitir(banco)
        liberar(banco, a)  # (3 desconexões: o limite do mês ainda não foi passado)
    _, vivo = emitir(banco)
    assert [v["id"] for v in vivos(banco)] == [vivo]


def test_conexoes_acima_do_limite_do_plano_ja_existentes_bloqueiam_novas(banco):
    """Se houver mais conexões vivas que o limite (dado antigo), nada novo entra até baixar."""
    dar_plano(banco)
    for vaga in (1, 2, 3):
        banco.executar(
            "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, conectado_em) VALUES (?, 'u1', ?, 'Claude', ?)", f"{vaga:016x}", vaga, T0
        )
    assert erro(emitir, banco).codigo == "limite_de_aparelhos"
    assert len(vivos(banco)) == 3


def test_o_indice_unico_e_o_backstop_visao_velha_das_vagas_leva_a_uma_nova_tentativa(banco, monkeypatch):
    """A corrida real: outra conexão ocupou a vaga 1 entre a leitura e o INSERT. O índice único recusa; o serviço relê e usa a 2."""
    dar_plano(banco)
    emitir(banco)  # vaga 1 ocupada
    original = acesso_plugin._vagas_ocupadas
    chamadas = []

    def velha(con, uid):
        chamadas.append(1)
        return set() if len(chamadas) == 1 else original(con, uid)  # a 1ª leitura "não viu" a vaga 1

    monkeypatch.setattr(acesso_plugin, "_vagas_ocupadas", velha)
    _, novo = emitir(banco, agora=T0 + 1)
    assert len(chamadas) == 2
    assert {v["vaga"] for v in vivos(banco)} == {1, 2}
    assert novo in {v["id"] for v in vivos(banco)}


def test_visao_velha_com_tudo_lotado_termina_em_409_e_nao_em_erro_de_banco(banco, monkeypatch):
    dar_plano(banco)
    emitir(banco), emitir(banco)
    original = acesso_plugin._vagas_ocupadas
    chamadas = []

    def velha(con, uid):
        chamadas.append(1)
        return set() if len(chamadas) == 1 else original(con, uid)

    monkeypatch.setattr(acesso_plugin, "_vagas_ocupadas", velha)
    e = erro(emitir, banco, agora=T0 + 1)
    assert (e.status, e.codigo) == (409, "limite_de_aparelhos")
    assert len(vivos(banco)) == 2 and banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais")["n"] == 2


def test_falha_na_gravacao_da_credencial_nao_deixa_aparelho_sem_credencial(banco):
    dar_plano(banco)
    banco.executar("CREATE TRIGGER cred_falha BEFORE INSERT ON plugin_credenciais BEGIN SELECT RAISE(ABORT, 'falha de teste'); END")
    with pytest.raises(Exception):
        emitir(banco)
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_aparelhos")["n"] == 0  # transação única: ou os dois ou nenhum


# =====================================================================================================================
# 2. Corrida (T-02, RF-C06)
# =====================================================================================================================
def test_corrida_com_threads_na_mesma_conexao_nunca_passa_do_limite(banco):
    dar_plano(banco)
    saidas = _largar(12, lambda i: emitir(banco, ia="claude", agora=T0 + i))
    ok = [s for s in saidas if isinstance(s, tuple)]
    falhas = [s for s in saidas if isinstance(s, ErroDeNegocio)]
    assert len(ok) == 2 and len(falhas) == 10, saidas
    assert all((f.status, f.codigo) == (409, "limite_de_aparelhos") for f in falhas)
    assert len(vivos(banco)) == 2 and {v["vaga"] for v in vivos(banco)} == {1, 2}


def test_corrida_com_um_banco_por_thread_no_mesmo_arquivo_vivas_no_maximo_o_limite(banco, tmp_path):
    """Equivale a dois (ou mais) processos da API: cada conexão tem a própria trava; só o arquivo (o índice único) arbitra."""
    dar_plano(banco)
    caminho = str(tmp_path / "ap.db")
    bancos = [Banco(caminho) for _ in range(12)]
    saidas = _largar(12, lambda i: emitir(bancos[i], agora=T0 + i))
    ok = [s for s in saidas if isinstance(s, tuple)]
    falhas = [s for s in saidas if not isinstance(s, tuple)]
    assert all(isinstance(f, ErroDeNegocio) and f.codigo == "limite_de_aparelhos" for f in falhas), falhas
    assert len(ok) == 2, saidas  # com 12 pedidos ao mesmo tempo e 2 vagas livres, exatamente 2 vencem
    assert len(vivos(banco)) == 2
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais WHERE revogada_em IS NULL")["n"] == 2  # uma credencial viva por aparelho


def test_corrida_no_demo_so_uma_vaga(banco, ligado, tmp_path):
    ativar_demo(banco)
    caminho = str(tmp_path / "ap.db")
    bancos = [Banco(caminho) for _ in range(8)]
    saidas = _largar(8, lambda i: emitir(bancos[i], agora=T0 + 1 + i))
    assert len([s for s in saidas if isinstance(s, tuple)]) == 1, saidas
    assert len(vivos(banco)) == 1


def test_corrida_de_conexao_com_desconexao_nunca_passa_do_limite(banco, tmp_path):
    dar_plano(banco)
    emitir(banco)
    _, ap = emitir(banco)
    caminho = str(tmp_path / "ap.db")
    bancos = [Banco(caminho) for _ in range(6)]

    def faz(i):
        if i == 0:
            return liberar(bancos[i], ap, agora=T0 + 5)
        return emitir(bancos[i], agora=T0 + 5 + i)

    _largar(6, faz)
    assert len(vivos(banco)) <= 2
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_credenciais WHERE revogada_em IS NULL")["n"] == len(vivos(banco))


# =====================================================================================================================
# 3. Listar (sem token, sem hash)
# =====================================================================================================================
def test_listar_aparelhos_formato_limites_e_ordem(banco):
    dar_plano(banco)
    r = acesso_plugin.listar_aparelhos(banco, "u1", T0)
    assert r == {"limite": 2, "usados": 0, "aparelhos": []}
    t1, a1 = emitir(banco, ia="claude", agora=T0)
    t2, a2 = emitir(banco, ia=None, agora=T0 + 50)
    acesso_plugin.validar(banco, t1, "claude", T0 + 100)
    r = acesso_plugin.listar_aparelhos(banco, "u1", T0 + 200)
    assert (r["limite"], r["usados"]) == (2, 2)
    assert [a["id"] for a in r["aparelhos"]] == [a1, a2]
    assert r["aparelhos"][0] == {"id": a1, "nome": "Claude", "ia": "claude", "conectado_em": T0, "ultimo_uso": T0 + 100}
    assert r["aparelhos"][1] == {"id": a2, "nome": "Outra IA", "ia": None, "conectado_em": T0 + 50, "ultimo_uso": None}


def test_listar_nunca_expoe_token_hash_nem_dado_de_outra_conta(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    t1, a1 = emitir(banco, "u1")
    t2, a2 = emitir(banco, "u2")
    r = acesso_plugin.listar_aparelhos(banco, "u1", T0)
    texto = repr(r)
    for proibido in (t1, hashlib.sha256(t1.encode()).hexdigest(), t2, a2, "token", "hash", "usuario_id", "u2"):
        assert proibido not in texto, proibido
    assert [a["id"] for a in r["aparelhos"]] == [a1]


def test_listar_no_demo_o_limite_e_1(banco, ligado):
    ativar_demo(banco)
    assert acesso_plugin.listar_aparelhos(banco, "u1", T0 + 1) == {"limite": 1, "usados": 0, "aparelhos": []}


def test_listar_nao_mostra_os_liberados(banco):
    dar_plano(banco)
    _, a1 = emitir(banco)
    _, a2 = emitir(banco)
    liberar(banco, a1)
    assert [a["id"] for a in acesso_plugin.listar_aparelhos(banco, "u1", T0)["aparelhos"]] == [a2]


def test_contagem_para_o_status_usados_e_limite(banco):
    dar_plano(banco)
    assert acesso_plugin.contagem(banco, "u1", T0) == {"usados": 0, "limite": 2}
    emitir(banco)
    assert acesso_plugin.contagem(banco, "u1", T0) == {"usados": 1, "limite": 2}


def test_sem_plano_efetivo_o_limite_listado_e_zero(banco):
    conta(banco)
    assert acesso_plugin.listar_aparelhos(banco, "u1", T0) == {"limite": 0, "usados": 0, "aparelhos": []}


# =====================================================================================================================
# 4. Liberar (desconectar): o próprio, BOLA, limite de desconexões (T-03, T-07, DN-04)
# =====================================================================================================================
def test_liberar_o_proprio_libera_a_vaga_revoga_a_credencial_e_registra(banco):
    dar_plano(banco)
    t1, a1 = emitir(banco)
    t2, a2 = emitir(banco)
    assert liberar(banco, a1, agora=T0 + 10) is None
    a = banco.um("SELECT liberado_em, motivo_liberacao FROM plugin_aparelhos WHERE id = ?", a1)
    c = banco.um("SELECT revogada_em, motivo_revogacao FROM plugin_credenciais WHERE aparelho_id = ?", a1)
    assert a == {"liberado_em": T0 + 10, "motivo_liberacao": "cliente"}
    assert c == {"revogada_em": T0 + 10, "motivo_revogacao": "cliente"}
    assert erro(acesso_plugin.validar, banco, t1, "claude", T0 + 11).status == 401  # a credencial morreu junto
    assert acesso_plugin.validar(banco, t2, "claude", T0 + 11)["aparelho_id"] == a2  # a outra segue
    _, a3 = emitir(banco, agora=T0 + 12)  # a vaga voltou
    assert a3 in {v["id"] for v in vivos(banco)}
    [h] = historico(banco, "desconectou_aparelho")
    assert h["ator_tipo"] == "cliente"
    assert banco.todos("SELECT usuario_id, quando FROM plugin_liberacoes") == [{"usuario_id": "u1", "quando": T0 + 10}]


def test_liberar_aparelho_de_outra_conta_404_e_o_da_vitima_continua_vivo(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    token, alvo = emitir(banco, "u1")
    e = erro(acesso_plugin.liberar_aparelho, banco, Ator.cliente("u2"), "u2", alvo, T0 + 1)
    assert (e.status, e.codigo) == (404, "aparelho_inexistente")
    assert [v["id"] for v in vivos(banco, "u1")] == [alvo]
    assert acesso_plugin.validar(banco, token, "claude", T0 + 2)["aparelho_id"] == alvo
    assert banco.um("SELECT 1 FROM plugin_liberacoes") is None  # a tentativa alheia não gasta o limite de ninguém


def test_inexistente_e_de_outra_conta_tem_exatamente_a_mesma_resposta(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    _, alvo = emitir(banco, "u1")
    alheio = erro(acesso_plugin.liberar_aparelho, banco, Ator.cliente("u2"), "u2", alvo, T0)
    nada = erro(acesso_plugin.liberar_aparelho, banco, Ator.cliente("u2"), "u2", "0" * 16, T0)
    assert (alheio.status, alheio.codigo, alheio.mensagem) == (nada.status, nada.codigo, nada.mensagem)


def test_o_ator_nao_age_em_nome_de_outra_conta(banco):
    dar_plano(banco, "u1"), conta(banco, "u2")
    _, alvo = emitir(banco, "u1")
    e = erro(acesso_plugin.liberar_aparelho, banco, Ator.cliente("u2"), "u1", alvo, T0)
    assert (e.status, e.codigo) == (403, "outra_conta")
    assert len(vivos(banco, "u1")) == 1


def test_repetir_a_liberacao_de_aparelho_ja_liberado_404(banco):
    dar_plano(banco)
    _, a1 = emitir(banco)
    liberar(banco, a1)
    assert erro(liberar, banco, a1, agora=T0 + 1).status == 404
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_liberacoes")["n"] == 1  # a repetição não gasta o limite


@pytest.mark.parametrize("id_", ["", "g" * 16, "A" * 16, "a" * 33, "../../x", "' OR 1=1 --", "a" * 5000])
def test_id_de_aparelho_estranho_e_404_sem_excecao_de_banco(banco, id_):
    dar_plano(banco)
    emitir(banco)
    assert erro(liberar, banco, id_).status == 404
    assert len(vivos(banco)) == 1


def test_limite_de_desconexoes_3_em_30_dias_e_a_quarta_429(banco):
    dar_plano(banco)
    for i in range(3):
        _, a = emitir(banco, agora=T0 + i)
        liberar(banco, a, agora=T0 + 10 + i)
    _, quarto = emitir(banco, agora=T0 + 20)
    e = erro(liberar, banco, quarto, agora=T0 + 30)
    assert (e.status, e.codigo, e.mensagem) == (429, "muitas_desconexoes", MSG_DESCONEXOES)
    assert [v["id"] for v in vivos(banco)] == [quarto]  # continua conectado
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_liberacoes")["n"] == 3  # a recusada não conta


def test_a_janela_de_30_dias_e_movel_a_desconexao_antiga_sai_da_conta(banco):
    dar_plano(banco)
    for i in range(3):
        _, a = emitir(banco, agora=T0 + i)
        liberar(banco, a, agora=T0 + 100 + i)
    _, quarto = emitir(banco, agora=T0 + 5)
    assert erro(liberar, banco, quarto, agora=T0 + 100 + 30 * DIA - 1).codigo == "muitas_desconexoes"  # ainda dentro
    liberar(banco, quarto, agora=T0 + 100 + 30 * DIA + 1)  # a 1ª saiu da janela
    assert vivos(banco) == []


def test_404_vem_antes_do_429_quem_esgotou_o_limite_nao_descobre_ids_alheios(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    for i in range(3):
        _, a = emitir(banco, "u1", agora=T0 + i)
        liberar(banco, a, "u1", agora=T0 + 10 + i)
    _, alheio = emitir(banco, "u2")
    assert erro(acesso_plugin.liberar_aparelho, banco, Ator.cliente("u1"), "u1", alheio, T0 + 50).codigo == "aparelho_inexistente"


def test_o_limite_de_desconexoes_e_por_conta(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    for i in range(3):
        _, a = emitir(banco, "u1", agora=T0 + i)
        liberar(banco, a, "u1", agora=T0 + 10 + i)
    _, b = emitir(banco, "u2")
    liberar(banco, b, "u2", agora=T0 + 20)  # u2 não é afetado


def test_a_equipe_libera_sem_limite_e_sem_gastar_o_limite_do_cliente(banco):
    dar_plano(banco)
    equipe = Ator("equipe", "e1", papel="suporte", motivo="Pedido do cliente no chamado 12")
    for i in range(5):
        _, a = emitir(banco, agora=T0 + i)
        acesso_plugin.liberar_aparelho(banco, equipe, "u1", a, T0 + 10 + i)
    assert banco.um("SELECT motivo_liberacao FROM plugin_aparelhos ORDER BY conectado_em DESC LIMIT 1")["motivo_liberacao"] == "equipe"
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_liberacoes")["n"] == 0
    assert banco.um("SELECT COUNT(*) AS n FROM auditoria")["n"] >= 5  # a ação da equipe vai para a auditoria (registrar)


def test_liberar_em_corrida_com_a_mesma_conexao_so_uma_libera(banco):
    dar_plano(banco)
    _, a1 = emitir(banco)
    saidas = _largar(6, lambda i: liberar(banco, a1, agora=T0 + 5))
    assert len([s for s in saidas if s is None]) == 1, saidas
    assert all(isinstance(s, ErroDeNegocio) and s.status == 404 for s in saidas if s is not None)
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_liberacoes")["n"] == 1


def test_liberacoes_simultaneas_nao_passam_do_limite_de_desconexoes(banco, tmp_path):
    """2 desconexões já usadas (de 3) e 2 pedidos ao mesmo tempo, em dois bancos: só um cabe no limite; o outro recebe 429."""
    dar_plano(banco)
    for i in range(2):
        _, a = emitir(banco, agora=T0 + i)
        liberar(banco, a, agora=T0 + 10 + i)
    caminho = str(tmp_path / "ap.db")
    ids = [emitir(banco, agora=T0 + 20 + i)[1] for i in range(2)]
    bancos = [Banco(caminho) for _ in range(2)]
    saidas = _largar(2, lambda i: liberar(bancos[i], ids[i], agora=T0 + 50))
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_liberacoes")["n"] == 3
    assert len([s for s in saidas if s is None]) == 1, saidas
    assert [s.codigo for s in saidas if s is not None] == ["muitas_desconexoes"]
    assert len(vivos(banco)) == 1


# =====================================================================================================================
# 5. Parado há 30 dias (DN-05)
# =====================================================================================================================
def test_aparelho_parado_ha_30_dias_e_liberado_pela_rotina_com_email_e_historico(banco):
    dar_plano(banco)
    t_velho, velho = emitir(banco, agora=T0)
    t_novo, novo = emitir(banco, agora=T0)
    acesso_plugin.validar(banco, t_velho, "claude", T0 + 10)  # último uso: T0+10
    acesso_plugin.validar(banco, t_novo, "claude", T0 + 29 * DIA)  # este foi usado há pouco (a credencial ainda vale: 30 dias)
    r = acesso_plugin.liberar_parados(banco, T0 + 10 + 30 * DIA + 1)
    assert r["liberados"] == 1
    a = banco.um("SELECT liberado_em, motivo_liberacao FROM plugin_aparelhos WHERE id = ?", velho)
    assert a == {"liberado_em": T0 + 10 + 30 * DIA + 1, "motivo_liberacao": "parado"}
    assert banco.um("SELECT motivo_revogacao FROM plugin_credenciais WHERE aparelho_id = ?", velho)["motivo_revogacao"] == "parado"
    assert [v["id"] for v in vivos(banco)] == [novo]
    assert emails(banco, "aparelho_parado") == [{"destino": "u1@exemplo.com"}]
    [h] = historico(banco, "aparelho_liberado_por_inatividade")
    assert h["ator_tipo"] == "sistema"
    assert banco.um("SELECT 1 FROM plugin_liberacoes") is None  # a liberação do sistema não gasta o limite do cliente


def test_parado_exatamente_29_dias_ou_30_dias_cravados_ainda_nao(banco):
    dar_plano(banco)
    t, a = emitir(banco, agora=T0)
    acesso_plugin.validar(banco, t, "claude", T0)
    assert acesso_plugin.liberar_parados(banco, T0 + 29 * DIA)["liberados"] == 0
    assert acesso_plugin.liberar_parados(banco, T0 + 30 * DIA)["liberados"] == 0  # "mais de 30 dias"
    assert acesso_plugin.liberar_parados(banco, T0 + 30 * DIA + 1)["liberados"] == 1


def test_nunca_usado_conta_a_partir_da_conexao(banco):
    dar_plano(banco)
    emitir(banco, agora=T0)
    assert acesso_plugin.liberar_parados(banco, T0 + 29 * DIA)["liberados"] == 0
    assert acesso_plugin.liberar_parados(banco, T0 + 31 * DIA)["liberados"] == 1


def test_liberar_parados_e_idempotente_um_email_so(banco):
    dar_plano(banco)
    emitir(banco, agora=T0)
    assert acesso_plugin.liberar_parados(banco, T0 + 31 * DIA)["liberados"] == 1
    assert acesso_plugin.liberar_parados(banco, T0 + 32 * DIA)["liberados"] == 0
    assert len(emails(banco, "aparelho_parado")) == 1 and len(historico(banco, "aparelho_liberado_por_inatividade")) == 1


def test_liberar_parados_em_dois_bancos_ao_mesmo_tempo_libera_uma_vez(banco, tmp_path):
    dar_plano(banco)
    emitir(banco, agora=T0)
    outro = Banco(str(tmp_path / "ap.db"))
    saidas = _largar(2, lambda i: acesso_plugin.liberar_parados([banco, outro][i], T0 + 31 * DIA))
    assert sorted(s["liberados"] for s in saidas) == [0, 1], saidas
    assert len(emails(banco, "aparelho_parado")) == 1


# =====================================================================================================================
# 6. Revogar tudo e exclusão da conta (T-17)
# =====================================================================================================================
def test_revogar_tudo_libera_todos_os_aparelhos_e_revoga_as_credenciais(banco):
    dar_plano(banco, "u1"), dar_plano(banco, "u2")
    emitir(banco, "u1")
    emitir(banco, "u1")
    _, b = emitir(banco, "u2")
    n = acesso_plugin.revogar_tudo(banco, "u1", "conta_excluida", T0 + 5)
    assert n == 2 and vivos(banco, "u1") == []
    assert {r["motivo_liberacao"] for r in banco.todos("SELECT motivo_liberacao FROM plugin_aparelhos WHERE usuario_id = 'u1'")} == {"conta_excluida"}
    assert {r["motivo_revogacao"] for r in banco.todos("SELECT motivo_revogacao FROM plugin_credenciais WHERE usuario_id = 'u1'")} == {"conta_excluida"}
    assert [v["id"] for v in vivos(banco, "u2")] == [b]  # a outra conta não é tocada
    assert acesso_plugin.revogar_tudo(banco, "u1", "conta_excluida", T0 + 6) == 0  # idempotente
    assert len(historico(banco, "revogou_aparelhos")) == 1  # só registra quando houve efeito


def test_revogar_tudo_depois_disso_nenhuma_credencial_valida(banco):
    dar_plano(banco)
    token, _ = emitir(banco)
    acesso_plugin.revogar_tudo(banco, "u1", "conta_excluida", T0 + 1)
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 2).status == 401


@pytest.mark.parametrize("motivo", ["", "cliente_qualquer", "reuso", "'; DROP TABLE plugin_aparelhos; --", None])
def test_revogar_tudo_recusa_motivo_fora_da_lista(banco, motivo):
    dar_plano(banco)
    emitir(banco)
    with pytest.raises(ValueError):
        acesso_plugin.revogar_tudo(banco, "u1", motivo, T0)
    assert len(vivos(banco)) == 1


@pytest.mark.parametrize("motivo", ["fim_do_demo", "conta_excluida", "equipe", "parado"])
def test_revogar_tudo_aceita_os_motivos_da_lista(banco, motivo):
    dar_plano(banco)
    emitir(banco)
    assert acesso_plugin.revogar_tudo(banco, "u1", motivo, T0 + 1) == 1
    assert banco.um("SELECT motivo_liberacao FROM plugin_aparelhos")["motivo_liberacao"] == motivo


def test_excluir_a_conta_revoga_tudo_pelo_servico_de_contas(banco):
    """Gancho ligado pela B4: `contas.excluir` chama `acesso_plugin.revogar_tudo(..., 'conta_excluida')` antes de apagar o login."""
    dar_plano(banco)
    token, ap = emitir(banco)
    banco.executar("UPDATE assinaturas SET status_acesso = 'cancelado'")  # excluir exige assinatura encerrada
    contas.excluir(banco, Ator.cliente("u1"), "u1", "u1@exemplo.com")
    assert vivos(banco) == []
    assert banco.um("SELECT motivo_liberacao FROM plugin_aparelhos WHERE id = ?", ap)["motivo_liberacao"] == "conta_excluida"


# =====================================================================================================================
# 7. Limpeza (RF-C05: 90 dias)
# =====================================================================================================================
def test_limpeza_apaga_liberados_e_credenciais_mortas_ha_mais_de_90_dias_e_so_isso(banco):
    dar_plano(banco)
    _, velho = emitir(banco, agora=T0)
    _, recente = emitir(banco, agora=T0)
    liberar(banco, velho, agora=T0 + 1)
    r = acesso_plugin.limpar(banco, T0 + 1 + 89 * DIA)
    assert r["aparelhos"] == 0 and r["credenciais"] == 0  # 89 dias: ainda guarda
    r = acesso_plugin.limpar(banco, T0 + 1 + 91 * DIA)
    assert r["aparelhos"] == 1 and r["credenciais"] == 1
    assert banco.um("SELECT 1 FROM plugin_aparelhos WHERE id = ?", velho) is None
    assert banco.um("SELECT 1 FROM plugin_credenciais WHERE aparelho_id = ?", velho) is None
    assert banco.um("SELECT 1 FROM plugin_aparelhos WHERE id = ?", recente) is not None  # o vivo fica
    assert banco.um("SELECT 1 FROM plugin_credenciais WHERE aparelho_id = ?", recente) is not None  # e a credencial dele (vence em 30 d, < 90 d)


def test_limpeza_nunca_apaga_o_aparelho_vivo_e_so_apaga_a_credencial_morta_ha_mais_de_90_dias(banco):
    dar_plano(banco)
    token, ap = emitir(banco, agora=T0)  # credencial vence em T0 + 30 dias
    acesso_plugin.limpar(banco, T0 + 60 * DIA)
    assert banco.um("SELECT 1 FROM plugin_credenciais WHERE aparelho_id = ?", ap) is not None  # vencida há 30 d: ainda guarda
    acesso_plugin.limpar(banco, T0 + 200 * DIA)
    assert banco.um("SELECT 1 FROM plugin_aparelhos WHERE id = ?", ap) is not None  # liberar_parados é quem cuida dos parados
    assert banco.um("SELECT 1 FROM plugin_credenciais WHERE aparelho_id = ?", ap) is None  # vencida há mais de 90 d


def test_limpeza_apaga_credencial_rotacionada_ha_mais_de_90_dias_e_mantem_a_viva(banco):
    dar_plano(banco)
    antigo, ap = emitir(banco, agora=T0)
    nova = acesso_plugin.renovar(banco, antigo, T0 + 100)["token"]  # a nova vence em T0 + 100 + 30 dias
    r = acesso_plugin.limpar(banco, T0 + 100 + 91 * DIA)
    assert r["credenciais"] == 1
    assert banco.um("SELECT 1 FROM plugin_credenciais WHERE token_hash = ?", hashlib.sha256(antigo.encode()).hexdigest()) is None
    assert banco.um("SELECT 1 FROM plugin_credenciais WHERE token_hash = ?", hashlib.sha256(nova.encode()).hexdigest()) is not None


def test_limpeza_apaga_as_liberacoes_fora_da_janela_de_30_dias(banco):
    dar_plano(banco)
    for i in range(2):
        _, a = emitir(banco, agora=T0 + i)
        liberar(banco, a, agora=T0 + 10 + i)
    assert acesso_plugin.limpar(banco, T0 + 10 + 29 * DIA)["liberacoes"] == 0
    assert acesso_plugin.limpar(banco, T0 + 10 + 31 * DIA)["liberacoes"] == 2
    assert banco.um("SELECT COUNT(*) AS n FROM plugin_liberacoes")["n"] == 0


def test_limpeza_e_idempotente(banco):
    dar_plano(banco)
    _, a = emitir(banco)
    liberar(banco, a)
    acesso_plugin.limpar(banco, T0 + 100 * DIA)
    assert acesso_plugin.limpar(banco, T0 + 100 * DIA) == {"aparelhos": 0, "credenciais": 0, "liberacoes": 0}


def test_a_exclusao_de_aparelhos_antigos_nao_apaga_o_historico_da_conta(banco):
    dar_plano(banco)
    _, a = emitir(banco)
    liberar(banco, a)
    acesso_plugin.limpar(banco, T0 + 100 * DIA)
    assert len(historico(banco, "conectou_aparelho")) == 1 and len(historico(banco, "desconectou_aparelho")) == 1


# =====================================================================================================================
# 8. Convivência com o limite quando o plano muda
# =====================================================================================================================
def test_conexao_do_demo_continua_ocupando_a_vaga_ate_ser_liberada_e_o_novo_plano_tem_limite_2(banco, ligado):
    ativar_demo(banco)
    t_demo, a_demo = emitir(banco, agora=T0 + 5)
    dar_plano(banco, plano="bronze")  # converteu: o plano pago prevalece
    _, novo = emitir(banco, agora=T0 + 10)  # com limite 2, cabe mais uma além da do Demo
    assert len(vivos(banco)) == 2
    assert erro(emitir, banco, agora=T0 + 11).codigo == "limite_de_aparelhos"
    assert erro(acesso_plugin.validar, banco, t_demo, "claude", T0 + 12).codigo == "token_desatualizado"
    liberar(banco, a_demo, agora=T0 + 13)  # o cliente solta a conexão antiga do Demo
    assert [v["id"] for v in vivos(banco)] == [novo]


def test_tem_acesso_usa_a_data_do_relogio_injetado(banco):
    """`tem_acesso` recebe a data do relógio injetado, não a do computador (cancelado a pedido, acesso_ate no passado)."""
    dar_plano(banco)
    hoje = datetime.fromtimestamp(T0).date()
    banco.executar("UPDATE assinaturas SET cancelada_em = ?, acesso_ate = ?", hoje.isoformat(), hoje.isoformat())
    token, _ = emitir(banco, agora=T0)
    assert acesso_plugin.validar(banco, token, "claude", T0 + 60)["plano"] == "bronze"
    assert erro(acesso_plugin.validar, banco, token, "claude", T0 + 3 * DIA).codigo == "sem_acesso"
