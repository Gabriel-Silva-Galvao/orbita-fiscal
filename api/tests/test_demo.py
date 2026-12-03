"""PLAN-009 / B3: serviço do plano Demo (`app/servicos/demo.py`), no nível de serviço (sem rotas; as rotas são a B4).

Escritos ANTES do código (vermelho esperado). Cobrem a §9.2 do plano: ativação 7 x 24 h com `agora` injetado,
idempotência, um Demo por pessoa (conta, e-mail normalizado depois de excluir a conta, variações do Gmail e `+etiqueta`,
ex-assinante, assinatura pendente), corrida (threads e dois `Banco` no mesmo arquivo), corrida com `assinar`, limite
brando por IP, nenhuma chamada ao Asaas, e-mails de véspera e de fim, conversão para plano pago e a marca HMAC.

Convenções: só e-mails @exemplo.com (exceto os endereços fictícios de Gmail, que o teste de normalização exige, como em
test_destino_email.py); chave anti-abuso fictícia só de teste; relógio sempre injetado (`agora`).
"""
from __future__ import annotations

import hashlib
import hmac
import sqlite3
import threading
import time

import pytest

from app import migracoes
from app.config import get_settings
from app.db import Banco
from app.servicos import acesso_plugin, assinaturas, contas, demo
from app.servicos.base import Ator, ErroDeNegocio
from tests.conftest import entrar

ANTIABUSO = "chave-antiabuso-ficticia-so-de-teste-0001"  # >= 32 caracteres; nunca a de produção
SETE_DIAS = 7 * 24 * 3600
MENSAGEM = "O Demo não está disponível para esta conta. Escolha um plano para continuar."
T0 = 1_800_000_000.0  # um instante fixo (relógio injetado)


# ---------- ajudas ----------
@pytest.fixture
def banco(tmp_path):
    b = Banco(str(tmp_path / "demo.db"))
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


def conta(banco, uid="u1", email=None):
    email = email or f"{uid}@exemplo.com"
    if not banco.um("SELECT 1 FROM usuarios WHERE id = ?", uid):
        banco.executar("INSERT INTO usuarios (id, email, nome, senha_hash) VALUES (?, ?, 'Teste Silva', 'x')", uid, email)
    return email


def ativar(banco, uid="u1", *, email=None, ip="10.0.0.1", agora=T0):
    email = email or f"{uid}@exemplo.com"
    return demo.ativar(banco, Ator.cliente(uid), uid, email, ip, agora)


def recusa(banco, uid="u1", *, email=None, ip="10.0.0.1", agora=T0) -> ErroDeNegocio:
    with pytest.raises(ErroDeNegocio) as e:
        ativar(banco, uid, email=email, ip=ip, agora=agora)
    return e.value


def dar_plano(banco, uid="u1", plano="bronze", status="ativo", primeira="2026-11-01", tabela="assinaturas"):
    banco.executar(
        "INSERT OR IGNORE INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES (?, ?, 'Teste Silva', '52998224725', ?)",
        uid, f"{uid}@exemplo.com", f"cus_{uid}",
    )
    banco.executar(
        f"INSERT INTO {tabela} (usuario_id, subscription_id, plano, forma, status_acesso, criada_em, primeira_paga_em)"
        " VALUES (?, ?, ?, 'pix', ?, '2026-11-01', ?)",
        uid, f"sub_{uid}_{tabela}", plano, status, primeira,
    )


def emails(banco, tipo=None):
    if tipo:
        return banco.todos("SELECT tipo, destino, assunto FROM emails_saida WHERE tipo = ?", tipo)
    return banco.todos("SELECT tipo, destino, assunto FROM emails_saida")


def historico(banco, uid="u1", acao=None):
    linhas = banco.todos("SELECT acao, ator_tipo, detalhe FROM historico_conta WHERE usuario_id = ? ORDER BY id", uid)
    return [l for l in linhas if acao is None or l["acao"] == acao]


def despejo(banco) -> str:
    return "\n".join(banco.con.iterdump())


# =====================================================================================================================
# 1. Ativação feliz e relógio (T-04, DN-08)
# =====================================================================================================================
def test_ativar_cria_o_demo_com_7x24h_exatas_e_o_formato_do_contrato(banco, ligado):
    conta(banco)
    dados, criado = ativar(banco)
    assert criado is True
    assert dados == {"plano": "demo", "ativado_em": T0, "termina_em": T0 + SETE_DIAS, "aparelhos_max": 1}
    linha = banco.um("SELECT * FROM demos WHERE usuario_id = 'u1'")
    assert (linha["ativado_em"], linha["termina_em"], linha["encerrado_em"], linha["avisado_vespera"]) == (T0, T0 + SETE_DIAS, None, 0)


def test_ativar_registra_no_historico_sem_dado_pessoal(banco, ligado):
    conta(banco)
    ativar(banco)
    [h] = historico(banco, acao="ativou_demo")
    assert h["ator_tipo"] == "cliente" and "u1@exemplo.com" not in (h["detalhe"] or "") and "10.0.0.1" not in (h["detalhe"] or "")


def test_o_relogio_e_o_injetado_um_segundo_antes_vale_um_segundo_depois_nao(banco, ligado):
    conta(banco)
    ativar(banco)
    antes = acesso_plugin.plano_efetivo(banco, "u1", T0 + SETE_DIAS - 1)
    depois = acesso_plugin.plano_efetivo(banco, "u1", T0 + SETE_DIAS + 1)
    assert antes is not None and antes.plano == "demo"
    assert depois is None


def test_no_instante_exato_do_fim_o_demo_ja_nao_vale(banco, ligado):
    conta(banco)
    ativar(banco)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + SETE_DIAS) is None


def test_a_hora_vem_so_do_servidor_ativar_sem_agora_usa_time_time(banco, ligado):
    conta(banco)
    antes = time.time()
    dados, _ = demo.ativar(banco, Ator.cliente("u1"), "u1", "u1@exemplo.com", "10.0.0.1")
    depois = time.time()
    assert antes <= dados["ativado_em"] <= depois
    assert dados["termina_em"] - dados["ativado_em"] == pytest.approx(SETE_DIAS)


def test_estado_sem_demo_vigente_e_encerrado(banco, ligado):
    conta(banco)
    assert demo.estado(banco, "u1", T0) is None
    ativar(banco)
    assert demo.estado(banco, "u1", T0 + 10) == {"termina_em": T0 + SETE_DIAS, "encerrado": False}
    assert demo.estado(banco, "u1", T0 + SETE_DIAS + 1) == {"termina_em": T0 + SETE_DIAS, "encerrado": True}  # vencido, rotina ainda não rodou
    demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 1)
    assert demo.estado(banco, "u1", T0 + SETE_DIAS + 2) == {"termina_em": T0 + SETE_DIAS, "encerrado": True}


# =====================================================================================================================
# 2. Idempotência e "um Demo por pessoa"
# =====================================================================================================================
def test_repetir_com_demo_vigente_devolve_o_mesmo_demo_sem_criar_outro(banco, ligado):
    conta(banco)
    primeiro, criado1 = ativar(banco)
    segundo, criado2 = ativar(banco, agora=T0 + 3600)
    assert criado1 is True and criado2 is False
    assert segundo == primeiro  # clique duplo e nova tentativa não falham nem esticam o prazo
    assert banco.um("SELECT COUNT(*) AS n FROM demos")["n"] == 1
    assert banco.um("SELECT COUNT(*) AS n FROM demo_marcas")["n"] == 1
    assert len(historico(banco, acao="ativou_demo")) == 1


def test_segunda_vez_da_mesma_conta_com_demo_antigo_409(banco, ligado):
    conta(banco)
    ativar(banco)
    demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 5)
    e = recusa(banco, agora=T0 + SETE_DIAS + 10)
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)


def test_demo_vencido_e_ainda_nao_encerrado_pela_rotina_tambem_409_sem_estender(banco, ligado):
    conta(banco)
    ativar(banco)
    e = recusa(banco, agora=T0 + SETE_DIAS + 10)
    assert (e.status, e.codigo) == (409, "demo_indisponivel")
    assert banco.um("SELECT termina_em FROM demos WHERE usuario_id = 'u1'")["termina_em"] == T0 + SETE_DIAS


def test_mesmo_email_depois_de_excluir_a_conta_409(banco, ligado):
    email = conta(banco, "u1", "pessoa@exemplo.com")
    ativar(banco, "u1", email=email)
    contas.excluir(banco, Ator.cliente("u1"), "u1", email)
    assert banco.um("SELECT 1 FROM usuarios WHERE id = 'u1'") is None
    conta(banco, "u2", "pessoa@exemplo.com")  # a mesma pessoa abre outra conta
    e = recusa(banco, "u2", email="pessoa@exemplo.com", agora=T0 + 86400)
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'u2'") is None


@pytest.mark.parametrize(
    "primeiro,segundo",
    [
        ("pessoa@exemplo.com", "pessoa+demo@exemplo.com"),  # +etiqueta
        ("pessoa@exemplo.com", "PESSOA@Exemplo.com"),  # caixa
        ("pessoa+a@exemplo.com", "pessoa+b@exemplo.com"),
        ("fulana.exemplo@gmail.com", "fulanaexemplo@gmail.com"),  # pontos do Gmail
        ("fulana.exemplo@gmail.com", "f.u.l.a.n.a.e.x.e.m.p.l.o+x@gmail.com"),
        ("fulana.exemplo@gmail.com", "Fulana.Exemplo@GoogleMail.com"),  # googlemail.com = gmail.com
    ],
)
def test_variacoes_do_mesmo_email_409(banco, ligado, primeiro, segundo):
    conta(banco, "u1", primeiro)
    conta(banco, "u2", segundo)
    ativar(banco, "u1", email=primeiro)
    e = recusa(banco, "u2", email=segundo, ip="10.0.0.2")
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)


def test_emails_realmente_diferentes_nao_se_bloqueiam(banco, ligado):
    conta(banco, "u1", "ana@exemplo.com")
    conta(banco, "u2", "bia@exemplo.com")
    ativar(banco, "u1")
    _, criado = ativar(banco, "u2", ip="10.0.0.2")
    assert criado is True


@pytest.mark.parametrize("status", ["cancelado", "reembolsado", "suspenso", "ativo"])
def test_ex_assinante_ou_assinante_409(banco, ligado, status):
    conta(banco)
    dar_plano(banco, status=status)
    e = recusa(banco)
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)
    assert banco.um("SELECT 1 FROM demos") is None and banco.um("SELECT 1 FROM demo_marcas") is None


def test_ex_assinante_que_so_aparece_em_assinaturas_anteriores_409(banco, ligado):
    conta(banco)
    dar_plano(banco, status="cancelado", tabela="assinaturas_anteriores")
    e = recusa(banco)
    assert (e.status, e.codigo) == (409, "demo_indisponivel")


def test_assinatura_pendente_409(banco, ligado):
    conta(banco)
    dar_plano(banco, status="pendente", primeira=None)
    e = recusa(banco)
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)


def test_assinatura_cancelada_antes_de_pagar_nao_impede_o_demo(banco, ligado):
    """Nunca pagou (primeira_paga_em vazio) e a assinatura está num estado final: não é ex-assinante (DN-12)."""
    conta(banco)
    dar_plano(banco, status="cancelado", primeira=None)
    _, criado = ativar(banco)
    assert criado is True


def test_todas_as_recusas_409_tem_a_mesma_mensagem_sem_oraculo(banco, ligado):
    mensagens = set()
    conta(banco, "a"), conta(banco, "b"), conta(banco, "c"), conta(banco, "d")
    dar_plano(banco, "a", status="ativo")  # assinante
    dar_plano(banco, "b", status="cancelado")  # ex-assinante
    dar_plano(banco, "c", status="pendente", primeira=None)  # pendente
    ativar(banco, "d")
    demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 1)  # já teve Demo
    for uid in "abcd":
        e = recusa(banco, uid, ip=f"10.1.0.{ord(uid)}", agora=T0 + SETE_DIAS + 2)
        assert (e.status, e.codigo) == (409, "demo_indisponivel")
        mensagens.add(e.mensagem)
    conta(banco, "e", "e+x@exemplo.com"), conta(banco, "f", "e@exemplo.com")
    ativar(banco, "e", email="e+x@exemplo.com", ip="10.1.1.1")
    mensagens.add(recusa(banco, "f", email="e@exemplo.com", ip="10.1.1.2").mensagem)  # mesmo e-mail normalizado
    assert mensagens == {MENSAGEM}


def test_conta_suspensa_nao_ativa_403(banco, ligado):
    conta(banco)
    banco.executar("UPDATE usuarios SET situacao = 'suspensa' WHERE id = 'u1'")
    e = recusa(banco)
    assert (e.status, e.codigo) == (403, "conta_suspensa")
    assert banco.um("SELECT 1 FROM demos") is None


def test_cliente_nao_ativa_o_demo_de_outra_conta(banco, ligado):
    conta(banco, "u1"), conta(banco, "u2")
    with pytest.raises(ErroDeNegocio) as e:
        demo.ativar(banco, Ator.cliente("u2"), "u1", "u1@exemplo.com", "10.0.0.1", T0)
    assert (e.value.status, e.value.codigo) == (403, "outra_conta")
    assert banco.um("SELECT 1 FROM demos") is None


# =====================================================================================================================
# 3. Desligado por padrão (DN-15) e chave anti-abuso
# =====================================================================================================================
def test_desligado_404_indisponivel_e_nada_e_gravado(banco, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", False)
    conta(banco)
    e = recusa(banco)
    assert (e.status, e.codigo) == (404, "indisponivel")
    assert banco.um("SELECT 1 FROM demos") is None and banco.um("SELECT 1 FROM demo_marcas") is None


@pytest.mark.parametrize("chave", ["", "curta-demais", "x" * 31])
def test_ligado_sem_chave_valida_falha_fechado(banco, monkeypatch, chave):
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", chave)
    monkeypatch.setattr(s, "demo_habilitado", True)
    conta(banco)
    e = recusa(banco)
    assert (e.status, e.codigo) == (404, "indisponivel")
    assert banco.um("SELECT 1 FROM demo_marcas") is None  # nunca grava marca com chave fraca


def test_demo_desligado_depois_de_ativar_corta_o_acesso(banco, ligado, monkeypatch):
    conta(banco)
    ativar(banco)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 10).plano == "demo"
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 10) is None


# =====================================================================================================================
# 4. A marca HMAC (T-05, T-16, DN-11)
# =====================================================================================================================
def test_a_marca_e_hmac_sha256_do_email_normalizado_com_a_chave_e_nao_guarda_o_email(banco, ligado):
    from app.auth import normalizar_destino

    conta(banco, "u1", "Pessoa+Demo@Exemplo.com")
    ativar(banco, "u1", email="Pessoa+Demo@Exemplo.com")
    esperado = hmac.new(ANTIABUSO.encode(), normalizar_destino("Pessoa+Demo@Exemplo.com").encode(), hashlib.sha256).hexdigest()
    [m] = banco.todos("SELECT * FROM demo_marcas")
    assert m["chave"] == esperado
    assert m["chave"] != hashlib.sha256(b"pessoa@exemplo.com").hexdigest()  # não é um hash sem chave (reversível por dicionário)
    tabelas = "\n".join(l for l in banco.con.iterdump() if "demo_marcas" in l or "INTO \"demos\"" in l)
    assert "pessoa" not in tabelas.lower()


def test_outra_chave_gera_outra_marca(banco, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "demo_habilitado", True)
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    conta(banco, "u1"), conta(banco, "u2")
    ativar(banco, "u1")
    monkeypatch.setattr(s, "antiabuso_chave", "outra-chave-ficticia-de-teste-com-32-ou-mais-chars")
    ativar(banco, "u2", email="u1@exemplo.com", ip="10.0.0.2")  # com a chave trocada, a marca antiga não reconhece (esperado)
    assert banco.um("SELECT COUNT(*) AS n FROM demo_marcas")["n"] == 2


def test_a_marca_guarda_24_meses_e_a_limpeza_so_apaga_as_vencidas(banco, ligado):
    conta(banco, "u1"), conta(banco, "u2")
    ativar(banco, "u1")
    [m] = banco.todos("SELECT * FROM demo_marcas")
    assert m["criada_em"] == T0 and m["guardar_ate"] == T0 + demo.DEMO_MARCA_GUARDA
    assert demo.DEMO_MARCA_GUARDA == 730 * 86400  # 24 meses (DN-11, padrão provisório)
    ativar(banco, "u2", ip="10.0.0.2", agora=T0 + 100)
    assert demo.limpar_marcas(banco, T0 + demo.DEMO_MARCA_GUARDA + 50) == 1  # só a primeira venceu
    restante = banco.todos("SELECT criada_em FROM demo_marcas")
    assert restante == [{"criada_em": T0 + 100}]
    assert demo.limpar_marcas(banco, T0 + demo.DEMO_MARCA_GUARDA + 50) == 0  # idempotente


# =====================================================================================================================
# 5. Corrida (T-05, T-18)
# =====================================================================================================================
def _largar(n, alvo):
    """Roda `alvo(i)` em n threads que partem juntas. Devolve a lista de resultados (valor ou exceção)."""
    barreira = threading.Barrier(n)
    saidas: list = [None] * n

    def roda(i):
        barreira.wait(10)
        try:
            saidas[i] = alvo(i)
        except BaseException as e:  # noqa: BLE001 - o teste quer ver qualquer falha
            saidas[i] = e

    ts = [threading.Thread(target=roda, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    return saidas


def test_dez_threads_ativando_a_mesma_conta_so_um_cria(banco, ligado):
    conta(banco)
    saidas = _largar(10, lambda i: ativar(banco, ip=f"10.2.0.{i}"))
    criados = [s for s in saidas if isinstance(s, tuple) and s[1] is True]
    assert len(criados) == 1, saidas
    for s in saidas:  # os outros: o mesmo Demo (200) ou "pedido em andamento" (409); nunca erro inesperado
        if isinstance(s, tuple):
            assert s[0] == criados[0][0]
        else:
            assert isinstance(s, ErroDeNegocio) and (s.status, s.codigo) == (409, "em_andamento"), repr(s)
    assert banco.um("SELECT COUNT(*) AS n FROM demos")["n"] == 1 and banco.um("SELECT COUNT(*) AS n FROM demo_marcas")["n"] == 1


def test_dez_contas_com_variacoes_do_mesmo_email_em_dois_bancos_no_mesmo_arquivo_so_uma_vence(banco, ligado, tmp_path):
    caminho = str(tmp_path / "demo.db")
    variacoes = ["fulana.exemplo@gmail.com", "fulanaexemplo@gmail.com", "f.ulana.exemplo@gmail.com", "fu.lana.exemplo+a@gmail.com",
                 "fulanaexemplo+b@gmail.com", "FULANA.EXEMPLO@gmail.com", "fulana.exemplo@googlemail.com",
                 "fula.na.exemplo+c@googlemail.com", "fulanae.xemplo@gmail.com", "fulana.exemplo+d@gmail.com"]
    for i, v in enumerate(variacoes):
        conta(banco, f"v{i}", v)
    bancos = [Banco(caminho) for _ in range(10)]  # uma conexão por thread: o arquivo (o UNIQUE da marca) é quem decide

    def tenta(i):
        return demo.ativar(bancos[i], Ator.cliente(f"v{i}"), f"v{i}", variacoes[i], f"10.3.0.{i}", T0)

    saidas = _largar(10, tenta)
    vencedores = [s for s in saidas if isinstance(s, tuple)]
    perdedores = [s for s in saidas if not isinstance(s, tuple)]
    assert len(vencedores) == 1, saidas
    assert all(isinstance(p, ErroDeNegocio) and (p.status, p.codigo, p.mensagem) == (409, "demo_indisponivel", MENSAGEM) for p in perdedores), perdedores
    assert banco.um("SELECT COUNT(*) AS n FROM demos")["n"] == 1 and banco.um("SELECT COUNT(*) AS n FROM demo_marcas")["n"] == 1


def test_demo_e_assinar_em_paralelo_a_ativacao_espera_a_mesma_reserva_409_em_andamento(api, monkeypatch):
    """T-18: `assinar` segura a reserva `uma_operacao_por_vez`; a ativação do Demo usa a mesma e recebe 409 `em_andamento`."""
    http, store, banco = api
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", True)
    entrar(http, banco, "u1", "u1@exemplo.com")
    asaas = http.app.state.asaas
    dentro, solta = threading.Event(), threading.Event()
    original = asaas.criar_cliente

    def lento(**dados):
        dentro.set()
        solta.wait(10)
        return original(**dados)

    monkeypatch.setattr(asaas, "criar_cliente", lento)
    resultado: dict = {}

    def assina():
        try:
            resultado["r"] = assinaturas.assinar(
                banco, asaas, Ator.cliente("u1"), "u1", "u1@exemplo.com",
                nome="Teste Silva", cpf_cnpj="529.982.247-25", plano="bronze", forma="pix",
            )
        except BaseException as e:  # noqa: BLE001
            resultado["r"] = e

    t = threading.Thread(target=assina)
    t.start()
    assert dentro.wait(10)
    e = recusa(banco, "u1")
    assert (e.status, e.codigo) == (409, "em_andamento")
    solta.set()
    t.join(30)
    assert not isinstance(resultado["r"], BaseException), resultado
    e2 = recusa(banco, "u1")  # depois: assinatura pendente -> a recusa única
    assert (e2.status, e2.codigo, e2.mensagem) == (409, "demo_indisponivel", MENSAGEM)
    assert banco.um("SELECT 1 FROM demos") is None


def test_ativar_demo_e_assinar_em_paralelo_o_plano_pago_prevalece(api, monkeypatch):
    http, store, banco = api
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", True)
    entrar(http, banco, "u1", "u1@exemplo.com")
    asaas = http.app.state.asaas

    def assina():
        return assinaturas.assinar(
            banco, asaas, Ator.cliente("u1"), "u1", "u1@exemplo.com",
            nome="Teste Silva", cpf_cnpj="529.982.247-25", plano="bronze", forma="pix",
        )

    saidas = _largar(2, lambda i: assina() if i == 0 else ativar(banco, "u1", agora=time.time()))
    assinou, ativou = saidas
    for x in saidas:  # nunca erro inesperado: só 409 (reserva em andamento ou Demo indisponível por assinatura pendente)
        assert not isinstance(x, BaseException) or (isinstance(x, ErroDeNegocio) and x.status == 409), repr(x)
    assert not (isinstance(assinou, BaseException) and isinstance(ativou, BaseException)), saidas  # alguém tem de vencer
    if isinstance(assinou, dict):  # a assinatura venceu (e o Demo pode ter vindo antes ou ter sido recusado)
        http.post("/billing/assinatura/simular-pagamento")
        assert acesso_plugin.plano_efetivo(banco, "u1", time.time()).plano == "bronze"  # o plano pago prevalece sobre o Demo
        assert demo.encerrar_vencidos(banco, time.time())["assinou"] == (1 if isinstance(ativou, tuple) else 0)
    else:  # o Demo venceu e a assinatura recebeu 409 `em_andamento`: segue só o Demo, sem assinatura pela metade
        assert (assinou.status, assinou.codigo) == (409, "em_andamento")
        assert acesso_plugin.plano_efetivo(banco, "u1", time.time()).plano == "demo"
        assert banco.um("SELECT 1 FROM assinaturas") is None


# =====================================================================================================================
# 6. Limite brando por IP (DN-10): 3 ativações em 24 h
# =====================================================================================================================
def test_quarta_ativacao_do_mesmo_ip_429_muitas_ativacoes(banco, ligado):
    for i in range(1, 5):
        conta(banco, f"d{i}")
    for i in range(1, 4):
        ativar(banco, f"d{i}", ip="203.0.113.9")
    e = recusa(banco, "d4", ip="203.0.113.9")
    assert (e.status, e.codigo) == (429, "muitas_ativacoes")
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'd4'") is None and banco.um("SELECT COUNT(*) AS n FROM demo_marcas")["n"] == 3
    _, criado = ativar(banco, "d4", ip="203.0.113.10")  # outro IP segue normal
    assert criado is True


def test_o_ip_nunca_vai_ao_banco_e_so_a_chave_com_hash_fica_em_memoria(banco, ligado):
    conta(banco)
    ativar(banco, ip="203.0.113.77")
    assert "203.0.113.77" not in despejo(banco)
    assert all("203.0.113.77" not in k for k in demo.LIMITADOR_IP.filas)


def test_repeticao_idempotente_nao_gasta_o_limite_de_ip(banco, ligado):
    conta(banco)
    for _ in range(6):
        ativar(banco, ip="203.0.113.5")  # Demo vigente devolve o mesmo, antes do limite por IP
    conta(banco, "u2"), conta(banco, "u3")
    ativar(banco, "u2", ip="203.0.113.5")
    ativar(banco, "u3", ip="203.0.113.5")  # 3 ativações reais no total: ainda cabe


# =====================================================================================================================
# 7. Nenhuma chamada ao Asaas (DN-09, RF-B07)
# =====================================================================================================================
def test_nenhuma_chamada_ao_asaas_nem_assinatura_nem_cliente(api, monkeypatch):
    http, store, banco = api
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", True)
    entrar(http, banco, "u1", "u1@exemplo.com")
    chamadas = []
    from app.asaas.client import AsaasClient

    def proibido(self, *a, **k):
        chamadas.append(a)
        raise AssertionError("Asaas chamado")

    monkeypatch.setattr(AsaasClient, "_req", proibido)
    ativar(banco, "u1", agora=time.time())
    demo.avisar_vespera(banco, time.time() + SETE_DIAS - 100)
    demo.encerrar_vencidos(banco, time.time() + SETE_DIAS + 100)
    assert chamadas == []
    assert banco.um("SELECT 1 FROM assinaturas") is None and banco.um("SELECT 1 FROM assinantes") is None
    assert not store.clientes and not store.assinaturas and not store.cobrancas


# =====================================================================================================================
# 8. E-mails de véspera e de fim, uma vez só (DN-14)
# =====================================================================================================================
def test_aviso_de_vespera_so_dentro_das_ultimas_24h_e_so_uma_vez(banco, ligado):
    conta(banco, "u1", "ana@exemplo.com")
    ativar(banco)
    assert demo.avisar_vespera(banco, T0 + SETE_DIAS - 25 * 3600)["avisados"] == 0  # ainda longe
    assert emails(banco, "demo_vespera") == []
    assert demo.avisar_vespera(banco, T0 + SETE_DIAS - 23 * 3600)["avisados"] == 1
    assert demo.avisar_vespera(banco, T0 + SETE_DIAS - 22 * 3600)["avisados"] == 0  # idempotente
    assert demo.avisar_vespera(banco, T0 + SETE_DIAS - 60)["avisados"] == 0
    [m] = emails(banco, "demo_vespera")
    assert m["destino"] == "ana@exemplo.com"
    assert banco.um("SELECT avisado_vespera FROM demos")["avisado_vespera"] == 1


def test_aviso_de_vespera_nao_sai_depois_do_fim_nem_para_quem_ja_assinou_nem_com_demo_desligado(banco, ligado, monkeypatch):
    conta(banco, "u1"), conta(banco, "u2"), conta(banco, "u3")
    ativar(banco, "u1"), ativar(banco, "u2", ip="10.0.0.2"), ativar(banco, "u3", ip="10.0.0.3")
    dar_plano(banco, "u2", status="ativo")  # converteu
    demo.avisar_vespera(banco, T0 + SETE_DIAS + 10)  # depois do fim
    assert emails(banco, "demo_vespera") == []
    monkeypatch.setattr(get_settings(), "demo_habilitado", False)
    demo.avisar_vespera(banco, T0 + SETE_DIAS - 3600)
    assert emails(banco, "demo_vespera") == []
    monkeypatch.setattr(get_settings(), "demo_habilitado", True)
    r = demo.avisar_vespera(banco, T0 + SETE_DIAS - 3600)
    assert r["avisados"] == 2  # u1 e u3 têm Demo vigente; u2 já tem plano pago
    assert sorted(m["destino"] for m in emails(banco, "demo_vespera")) == ["u1@exemplo.com", "u3@exemplo.com"]


def test_encerrar_vencidos_marca_prazo_manda_um_email_e_repetir_nao_repete(banco, ligado):
    conta(banco, "u1", "ana@exemplo.com")
    ativar(banco)
    assert demo.encerrar_vencidos(banco, T0 + SETE_DIAS - 1)["encerrados"] == 0  # ainda vale
    r = demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 1)
    assert r["encerrados"] == 1
    linha = banco.um("SELECT encerrado_em, motivo_fim FROM demos")
    assert linha == {"encerrado_em": T0 + SETE_DIAS + 1, "motivo_fim": "prazo"}
    assert demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 2)["encerrados"] == 0
    [m] = emails(banco, "demo_fim")
    assert m["destino"] == "ana@exemplo.com"
    assert len(historico(banco, acao="demo_encerrado")) == 1


def test_os_textos_dos_emails_sao_de_servico_com_a_data_e_sem_dado_a_mais(banco, ligado):
    conta(banco, "u1", "ana@exemplo.com")
    ativar(banco)
    demo.avisar_vespera(banco, T0 + SETE_DIAS - 3600)
    demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 1)
    for tipo in ("demo_vespera", "demo_fim"):
        corpo = banco.um("SELECT mensagem FROM emails_saida WHERE tipo = ?", tipo)["mensagem"].decode("utf-8", "replace")
        assert "orbitafiscal.com.br/planos" in corpo and "Demo" in corpo
        assert "10.0.0.1" not in corpo  # nunca o IP


def test_fim_do_demo_revoga_credenciais_e_libera_os_aparelhos_do_demo(banco, ligado):
    conta(banco)
    ativar(banco)
    token, ap = acesso_plugin.emitir_credencial(banco, Ator.cliente("u1"), "u1", ia="claude", agora=T0 + 10)
    demo.encerrar_vencidos(banco, T0 + SETE_DIAS + 1)
    a = banco.um("SELECT liberado_em, motivo_liberacao FROM plugin_aparelhos WHERE id = ?", ap)
    c = banco.um("SELECT revogada_em, motivo_revogacao FROM plugin_credenciais WHERE aparelho_id = ?", ap)
    assert a == {"liberado_em": T0 + SETE_DIAS + 1, "motivo_liberacao": "fim_do_demo"}
    assert c == {"revogada_em": T0 + SETE_DIAS + 1, "motivo_revogacao": "fim_do_demo"}
    with pytest.raises(ErroDeNegocio) as e:
        acesso_plugin.validar(banco, token, "claude", T0 + SETE_DIAS + 2)
    assert e.value.status == 401  # revogada: resposta uniforme (sem oráculo)


def test_conversao_para_pago_encerra_o_demo_com_motivo_assinou_sem_email(banco, ligado):
    conta(banco)
    ativar(banco)
    dar_plano(banco, "u1", "bronze", "ativo")
    assert acesso_plugin.plano_efetivo(banco, "u1", T0 + 100).plano == "bronze"  # o pago prevalece desde já
    r = demo.encerrar_vencidos(banco, T0 + 100)  # nem venceu: a conversão encerra
    assert r["assinou"] == 1
    assert banco.um("SELECT motivo_fim FROM demos")["motivo_fim"] == "assinou"
    assert emails(banco, "demo_fim") == []
    assert demo.encerrar_vencidos(banco, T0 + 200)["assinou"] == 0


def test_demo_de_conta_excluida_e_encerrado_como_conta_excluida_sem_email(banco, ligado):
    email = conta(banco)
    ativar(banco)
    contas.excluir(banco, Ator.cliente("u1"), "u1", email)
    demo.encerrar_vencidos(banco, T0 + 60)
    assert banco.um("SELECT motivo_fim FROM demos")["motivo_fim"] == "conta_excluida"
    assert emails(banco, "demo_fim") == []


def test_encerrar_vencidos_e_idempotente_entre_dois_processos(banco, ligado, tmp_path):
    conta(banco, "u1", "ana@exemplo.com")
    ativar(banco)
    outro = Banco(str(tmp_path / "demo.db"))
    saidas = _largar(2, lambda i: demo.encerrar_vencidos([banco, outro][i], T0 + SETE_DIAS + 1))
    assert sorted(s["encerrados"] for s in saidas) == [0, 1], saidas
    assert len(emails(banco, "demo_fim")) == 1


# =====================================================================================================================
# 9. O Demo não grava alertas (recurso do Ouro, T-08)
# =====================================================================================================================
def test_demo_nao_grava_alertas_403_sem_ouro(api, monkeypatch):
    http, _, banco = api
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", ANTIABUSO)
    monkeypatch.setattr(s, "demo_habilitado", True)
    entrar(http, banco, "u1", "u1@exemplo.com")
    ativar(banco, "u1", agora=time.time())
    assert http.put("/alertas/temas", json=[]).status_code == 403
    assert http.put("/alertas/resumo", json={"areas": [], "dia": "segunda"}).status_code == 403
    assert http.get("/alertas").json()["ouro"] is False


# =====================================================================================================================
# 10. Nada de dado pessoal fora do necessário (T-16)
# =====================================================================================================================
def test_as_tabelas_do_demo_nao_tem_ip_user_agent_nem_email(banco, ligado):
    for tabela in ("demos", "demo_marcas"):
        colunas = {c[1].lower() for c in banco.con.execute(f"PRAGMA table_info({tabela})")}
        assert not {c for c in colunas if "ip" == c or "agent" in c or "email" in c or "ua" == c}, (tabela, colunas)
    conta(banco, "u1", "pessoa@exemplo.com")
    ativar(banco, "u1", email="pessoa@exemplo.com", ip="198.51.100.7")
    sujeira = [l for l in banco.con.iterdump() if ("demo_marcas" in l or '"demos"' in l or "INTO demos" in l)]
    assert not any("198.51.100.7" in l or "pessoa@exemplo.com" in l for l in sujeira)


def test_erro_inesperado_do_banco_na_gravacao_nao_deixa_marca_sem_demo(banco, ligado, monkeypatch):
    """As duas inserções (marca e demo) são uma transação: se a segunda falhar, a primeira não fica."""
    conta(banco)
    banco.executar("CREATE TRIGGER demos_falha BEFORE INSERT ON demos BEGIN SELECT RAISE(ABORT, 'falha de teste'); END")
    with pytest.raises((sqlite3.DatabaseError, ErroDeNegocio)):
        ativar(banco)
    assert banco.um("SELECT COUNT(*) AS n FROM demos")["n"] == 0
    assert banco.um("SELECT COUNT(*) AS n FROM demo_marcas")["n"] == 0


# =====================================================================================================================
# 11. ARES-SEC-045 (REVIEW-014 / PLAN-009-REMEDIATION R1): ex-assinante exclui a conta e recria para ativar o Demo
# =====================================================================================================================
def _paga_cancela_e_exclui(banco, uid="u1", email="pessoa@exemplo.com", agora=None, **plano):
    """Conta com plano que JÁ foi pago e depois cancelado (a exclusão exige cancelar antes), e então excluída."""
    conta(banco, uid, email)
    dar_plano(banco, uid, status="cancelado", **plano)
    if agora is None:
        contas.excluir(banco, Ator.cliente(uid), uid, email)
    else:
        contas.excluir(banco, Ator.cliente(uid), uid, email, agora=agora)
    assert banco.um("SELECT 1 FROM usuarios WHERE id = ?", uid) is None


def test_ex_assinante_exclui_e_recria_conta_409(banco, ligado, caplog):
    caplog.set_level("DEBUG")
    _paga_cancela_e_exclui(banco)
    conta(banco, "u2", "pessoa@exemplo.com")  # recadastra o mesmo e-mail: outro usuario_id, sem assinatura, sem Demo
    e = recusa(banco, "u2", email="pessoa@exemplo.com", ip="10.0.0.2", agora=T0 + 86400)
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'u2'") is None
    assert "pessoa@exemplo.com" not in caplog.text  # nenhum e-mail em log


@pytest.mark.parametrize("recriada", ["PESSOA@Exemplo.com", "pessoa+demo@exemplo.com", "  pessoa@exemplo.com "])
def test_ex_assinante_recria_com_variacao_do_email_409(banco, ligado, recriada):
    _paga_cancela_e_exclui(banco)
    conta(banco, "u2", recriada.strip())
    e = recusa(banco, "u2", email=recriada, ip="10.0.0.2", agora=T0 + 86400)
    assert (e.status, e.codigo, e.mensagem) == (409, "demo_indisponivel", MENSAGEM)


def test_pagou_trocou_email_exclui_e_recria_com_o_email_antigo_409(banco, ligado):
    """Pagou com A, trocou para B, cancelou, excluiu e recriou com A (e com B): a marca de A nasce no pagamento."""
    conta(banco, "u1", "antigo@exemplo.com")
    dar_plano(banco, "u1", status="pendente", primeira=None)
    assinaturas.mudar_status(banco, "sub_u1_assinaturas", "ativo", "2026-11-02")  # primeira cobrança paga
    banco.executar("UPDATE usuarios SET email = 'novo@exemplo.com' WHERE id = 'u1'")  # troca de e-mail (auth.py)
    banco.executar("UPDATE assinaturas SET status_acesso = 'cancelado', cancelada_em = '2026-11-20' WHERE usuario_id = 'u1'")
    contas.excluir(banco, Ator.cliente("u1"), "u1", "novo@exemplo.com")
    conta(banco, "u2", "antigo@exemplo.com")
    assert recusa(banco, "u2", email="antigo@exemplo.com", ip="10.0.0.2", agora=T0 + 86400).codigo == "demo_indisponivel"
    banco.executar("DELETE FROM usuarios WHERE id = 'u2'")
    conta(banco, "u3", "novo@exemplo.com")
    assert recusa(banco, "u3", email="novo@exemplo.com", ip="10.0.0.3", agora=T0 + 86400).codigo == "demo_indisponivel"


def test_conta_que_nunca_pagou_exclui_sem_criar_marca(banco, ligado):
    conta(banco, "u1", "nunca@exemplo.com")
    contas.excluir(banco, Ator.cliente("u1"), "u1", "nunca@exemplo.com")
    conta(banco, "u2", "outra@exemplo.com")
    dar_plano(banco, "u2", status="cancelado", primeira=None)  # assinou, cancelou antes de pagar
    contas.excluir(banco, Ator.cliente("u2"), "u2", "outra@exemplo.com")
    assert banco.todos("SELECT * FROM demo_marcas") == []
    conta(banco, "u3", "nunca@exemplo.com")
    assert ativar(banco, "u3", email="nunca@exemplo.com")[1] is True  # quem nunca pagou ainda pode usar o Demo


def test_exclusao_com_chave_antiabuso_fraca_nao_falha_e_nao_grava_marca(banco, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "antiabuso_chave", "curta")  # ausente ou fraca
    monkeypatch.setattr(s, "demo_habilitado", False)
    _paga_cancela_e_exclui(banco)  # não levanta
    assert banco.todos("SELECT * FROM demo_marcas") == []
    # o mesmo vale para o pagamento (mudar_status), que também grava a marca
    conta(banco, "u5", "cinco@exemplo.com")
    dar_plano(banco, "u5", status="pendente", primeira=None)
    assinaturas.mudar_status(banco, "sub_u5_assinaturas", "ativo", "2026-11-02")
    assert banco.todos("SELECT * FROM demo_marcas") == []


def test_marca_do_demo_existente_tem_guarda_estendida_na_exclusao(banco, ligado):
    conta(banco, "u1", "pessoa@exemplo.com")
    ativar(banco, "u1", email="pessoa@exemplo.com")  # marca do Demo, guardar_ate = T0 + 24 meses
    dar_plano(banco, "u1", status="cancelado")
    depois = T0 + 100 * 86400
    contas.excluir(banco, Ator.cliente("u1"), "u1", "pessoa@exemplo.com", agora=depois)  # upsert: sem IntegrityError
    [m] = banco.todos("SELECT criada_em, guardar_ate FROM demo_marcas")
    assert m["criada_em"] == T0 and m["guardar_ate"] == depois + demo.DEMO_MARCA_GUARDA
    # e a guarda nunca encurta: uma exclusão com relógio mais antigo não reduz o prazo
    conta(banco, "u2", "pessoa@exemplo.com")
    dar_plano(banco, "u2", status="cancelado")
    contas.excluir(banco, Ator.cliente("u2"), "u2", "pessoa@exemplo.com", agora=T0)
    assert banco.um("SELECT guardar_ate FROM demo_marcas")["guardar_ate"] == depois + demo.DEMO_MARCA_GUARDA


# =====================================================================================================================
# 12. ARES-QA-040 (PLAN-009-REMEDIATION R4): a linha de `demos` de conta excluída tem prazo de guarda (24 meses)
# =====================================================================================================================
def _demo_encerrado(banco, uid, encerrado_em, excluida):
    """Cria o Demo da conta `uid`, encerra em `encerrado_em` e, se `excluida`, apaga a conta (sem passar por `excluir`)."""
    conta(banco, uid)
    ativar(banco, uid, ip=f"10.0.1.{uid[-1]}")
    banco.executar("UPDATE demos SET encerrado_em = ?, motivo_fim = 'prazo' WHERE usuario_id = ?", encerrado_em, uid)
    if excluida:
        banco.executar("DELETE FROM usuarios WHERE id = ?", uid)


def test_limpeza_apaga_demo_de_conta_excluida_ha_mais_de_24_meses(banco, ligado):
    _demo_encerrado(banco, "u1", T0 + 7 * 86400, excluida=True)
    agora = T0 + 7 * 86400 + demo.DEMO_MARCA_GUARDA + 1
    assert demo.limpar_demos(banco, agora) == 1
    assert banco.um("SELECT 1 FROM demos") is None
    assert demo.limpar_demos(banco, agora) == 0  # idempotente


def test_limpeza_mantem_demo_de_conta_excluida_recente(banco, ligado):
    _demo_encerrado(banco, "u1", T0 + 7 * 86400, excluida=True)
    assert demo.limpar_demos(banco, T0 + 7 * 86400 + demo.DEMO_MARCA_GUARDA - 1) == 0
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'u1'") is not None


def test_limpeza_mantem_demo_de_conta_existente(banco, ligado):
    _demo_encerrado(banco, "u1", T0 + 7 * 86400, excluida=False)  # a conta continua: o Demo é o histórico dela
    assert demo.limpar_demos(banco, T0 + 10 * demo.DEMO_MARCA_GUARDA) == 0
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'u1'") is not None


def test_limpeza_nao_apaga_demo_aberto(banco, ligado):
    conta(banco, "u1")
    ativar(banco, "u1")
    banco.executar("DELETE FROM usuarios WHERE id = 'u1'")  # conta sumiu, mas a rotina ainda não encerrou o Demo
    assert demo.limpar_demos(banco, T0 + 10 * demo.DEMO_MARCA_GUARDA) == 0
    assert banco.um("SELECT 1 FROM demos WHERE usuario_id = 'u1' AND encerrado_em IS NULL") is not None


def test_a_rotina_de_limpeza_chama_limpar_demos(banco, ligado):
    from app import rotinas

    _demo_encerrado(banco, "u1", T0 + 7 * 86400, excluida=True)
    feito = rotinas.limpeza(banco, T0 + 7 * 86400 + demo.DEMO_MARCA_GUARDA + 1)
    assert feito["demos"] == 1 and banco.um("SELECT 1 FROM demos") is None
