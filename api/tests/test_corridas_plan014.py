"""PLAN-014 corridas (`-m corridas`). ARES-SEC-050: a decisão de A (mesmo CPF/CNPJ de B) está em curso e o processo que a abriu a encerra como
"não confirmado" (dois `Banco` no MESMO arquivo como dois processos da API) enquanto a rotina por prazo roda sobre B vencido. Em qualquer
intercalação B nunca é estornado nem aprovado pela rotina (A em curso já conta como reembolso anterior, e `nao_confirmado` marca B na mesma
transação), nenhum 500 nem "database is locked", e B termina com a faixa "Revisão manual"."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app.asaas.client import AsaasError
from app.db import Banco, transacao
from app.servicos import assinaturas, identidade_equipe, registro

from .helpers_plan012 import DOCUMENTO_CHAVE, novo_mundo, semear_cliente, semear_pedido
from .test_corridas_plan013 import AsaasPorAssinatura

pytestmark = pytest.mark.corridas

INICIADA = 1_796_000_000.0  # o `decisao_iniciada_em` que `semear_pedido` grava com decisão pendente


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_ares_sec_050_rotina_e_nao_confirmado_de_a_em_paralelo_nunca_aprovam_b(tmp_path, rodada):
    m = novo_mundo(tmp_path)
    asaas = AsaasPorAssinatura()
    asaas.pausa_estorno = 0.03
    a = semear_cliente(m, "ana", email="ana@exemplo.com.br", doc="529.982.247-25")
    b = semear_cliente(m, "bia", email="bia@exemplo.com.br", doc="52998224725")
    for c in (a, b):
        m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, c["id"])
    pa = semear_pedido(m, a, prazo="2026-12-09", decisao_pendente="aprovar", decisao_estado="em_curso")  # A: estorno em curso, resposta ainda não veio
    pb = semear_pedido(m, b, prazo="2026-12-01")  # B: vencido, nasceu sem faixa
    assert m.banco.um("SELECT revisao_manual AS n FROM pedidos_reembolso WHERE id = ?", pb)["n"] == 0
    outro = Banco(str(tmp_path / "clientes.db"))
    vinculo = assinaturas.Vinculo("em_curso", INICIADA, DOCUMENTO_CHAVE)
    resultado = assinaturas.ResultadoEstorno(["pay_ana_1"], AsaasError(504, [{"code": "asaas_sem_resposta", "description": "x"}], ambiguo=True), certo=False)
    barreira = threading.Barrier(2, timeout=30)

    def rotina_por_prazo():
        barreira.wait()
        try:
            return assinaturas.aprovar_vencidos(outro if rodada % 2 else m.banco, asaas, date(2026, 12, 7))
        except BaseException as e:  # noqa: BLE001 - `database is locked` etc. contam como falha do teste
            return f"{type(e).__name__}: {e}"

    def a_nao_confirmado():
        barreira.wait()
        try:
            assinaturas.encerrar_falha_do_estorno(m.banco if rodada % 2 else outro, pa, resultado, vinculo)
            return "ok"
        except BaseException as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as ex:
        f_rotina, f_marca = ex.submit(rotina_por_prazo), ex.submit(a_nao_confirmado)
        r_rotina, r_marca = f_rotina.result(), f_marca.result()

    assert r_marca == "ok", r_marca
    assert isinstance(r_rotina, dict), r_rotina  # nenhum 500 nem "database is locked"
    assert r_rotina["aprovados"] == 0, r_rotina  # antes da correção: B era estornado e aprovado
    assert asaas.tentativas_estorno == [] and asaas.estornos == [], asaas.tentativas_estorno
    linha_b = m.banco.um("SELECT situacao, revisao_manual FROM pedidos_reembolso WHERE id = ?", pb)
    assert (linha_b["situacao"], linha_b["revisao_manual"]) == ("em_analise", 1), linha_b
    linha_a = m.banco.um("SELECT situacao, decisao_pendente, decisao_estado FROM pedidos_reembolso WHERE id = ?", pa)
    assert (linha_a["situacao"], linha_a["decisao_pendente"], linha_a["decisao_estado"]) == ("em_analise", "aprovar", "nao_confirmado"), linha_a
    assert m.auditoria("reembolso_aprovado") == []
    assert registro.conferir_auditoria(m.banco) is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_d16_duas_conferencias_da_cadeia_ao_mesmo_tempo_uma_roda_e_a_outra_leva_409_e_a_escrita_nao_espera(tmp_path, monkeypatch, rodada):
    """PLAN-014 C4 (D-16): A para no meio da conferência (entre dois lotes); B pede a sua e leva 409 `conferencia_em_andamento`; outro `Banco` no
    mesmo arquivo (como outro processo) grava linhas novas SEM esperar a leitura de A (instantâneo do WAL); A termina `integra` com as linhas
    do instante em que começou, grava `conferiu_cadeia` e solta a trava; a cadeia segue íntegra."""
    from app.servicos import auditoria_equipe
    from app.servicos.base import Ator

    from .test_equipe_auditoria import inserir

    m = novo_mundo(tmp_path)
    admin = m.http("admin", "admin")
    ator = Ator("equipe", admin.membro_id, papel="admin", area="admin")
    for i in range(6):
        inserir(m, "buscar_cliente", papel="sistema", motivo=f"linha {i}")
    monkeypatch.setattr(auditoria_equipe, "LOTE", 2)
    entrou, liberar, chamadas = threading.Event(), threading.Event(), []
    original = registro._ler_lote

    def espia(con, depois, tamanho):
        chamadas.append(depois)
        if len(chamadas) == 2:  # o segundo lote: A espera aqui, com o instantâneo já aberto pelo primeiro
            entrou.set()
            assert liberar.wait(30)
        return original(con, depois, tamanho)

    monkeypatch.setattr(registro, "_ler_lote", espia)
    with ThreadPoolExecutor(1) as ex:
        a = ex.submit(auditoria_equipe.conferir_cadeia, m.banco, ator, None)
        assert entrou.wait(30)
        with pytest.raises(Exception) as e:
            auditoria_equipe.conferir_cadeia(m.banco, ator, None)  # B
        assert (e.value.status, e.value.codigo) == (409, "conferencia_em_andamento")
        outro = Banco(str(tmp_path / "clientes.db"))  # outro "processo": grava enquanto A lê
        with transacao(outro) as con:
            for i in range(3):
                registro.auditar_em(con, equipe_id=None, papel="sistema", acao="buscar_cliente", alvo_tipo=None, alvo_id=None, motivo=f"nova {i}",
                                    ip=None, aparelho=None)
        liberar.set()
        resultado = a.result(timeout=60)
    assert resultado["situacao"] == "integra" and resultado["linhasConferidas"] == 6, resultado  # só as 6 do instante em que A começou
    assert len(m.auditoria("conferiu_cadeia")) == 1 and m.banco.um("SELECT COUNT(*) AS n FROM equipe_uso")["n"] == 1  # B não gastou limite
    assert not auditoria_equipe._trava_da_conferencia.locked()
    assert registro.conferir_auditoria(m.banco) is None


# ------------------------------------------------------------------------------------------------ C6 (D-15): confirmação por ação

def _dois_clientes(m, http):
    """Dois clientes HTTP da MESMA sessão (como duas abas), para pedidos simultâneos de verdade."""
    from fastapi.testclient import TestClient

    return http, TestClient(m.app, headers=dict(http.headers))


def _linhas_provisorias(m) -> int:
    return m.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ?", identidade_equipe._CHAVE_PROVISORIA)["n"]


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_d15_c_duas_acoes_diferentes_com_o_mesmo_codigo_ao_mesmo_tempo_so_uma_passa(tmp_path, rodada):
    """A mesma pessoa pede 'mostrar documento' e 'encerrar sessões' ao mesmo tempo com a MESMA confirmação: o passo TOTP é de uso único e
    atômico, então exatamente uma ação sai 200; a outra, 409 `codigo_repetido` (ou 403); nenhuma ação dupla, nenhum 500."""
    m = novo_mundo(tmp_path)
    cli = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    adm = m.http("admin", "admin")
    a, b = _dois_clientes(m, adm)
    c = m.confirmacao(adm)
    barreira = threading.Barrier(2, timeout=30)

    def faz(http, rota):
        barreira.wait()
        try:
            return http.post(f"/equipe/v1/clientes/{cli['id']}/{rota}", json={"motivo": "Conferência de rotina", "confirmacao": c}).status_code
        except BaseException as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as ex:
        fa, fb = ex.submit(faz, a, "documento"), ex.submit(faz, b, "sessoes/encerrar")
        ra, rb = fa.result(), fb.result()
    assert [ra, rb].count(200) == 1 and {ra, rb} - {200} <= {403, 409}, (ra, rb)
    feitas = len(m.auditoria("ver_documento_inteiro")) + len(m.auditoria("equipe_encerrou_sessoes"))
    assert feitas == 1, (ra, rb, feitas)
    assert _linhas_provisorias(m) == 0
    assert registro.conferir_auditoria(m.banco) is None


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_d15_c_confirmar_em_dois_bancos_com_o_mesmo_codigo_so_uma_consome(tmp_path, rodada):
    """O mesmo pedido de confirmação em dois `Banco` do MESMO arquivo (dois processos da API): `registrar_passo` é um UPDATE atômico."""
    from app.servicos import confirmacao_equipe
    from app.servicos.base import ErroDeNegocio

    m = novo_mundo(tmp_path)
    fin = m.http("financeiro", "suporte")
    c = m.confirmacao(fin)
    outro = Banco(str(tmp_path / "clientes.db"))
    barreira = threading.Barrier(2, timeout=30)

    def confirma(banco, ip):
        barreira.wait()
        try:
            confirmacao_equipe.confirmar(banco, token=fin.token, senha=c["senha"], codigo=c["codigo"], ip=ip, aparelho=None)
            return "ok"
        except ErroDeNegocio as e:
            return (e.status, e.codigo)
        except BaseException as e:  # noqa: BLE001 - `database is locked` etc.
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as ex:
        f1, f2 = ex.submit(confirma, m.banco, "10.1.1.1"), ex.submit(confirma, outro, "10.2.2.2")
        r1, r2 = f1.result(), f2.result()
    assert [r1, r2].count("ok") == 1, (r1, r2)
    assert [r for r in (r1, r2) if r != "ok"][0] in ((409, "codigo_repetido"), (403, "confirmacao_recusada")), (r1, r2)
    assert _linhas_provisorias(m) == 0  # SEC-048: a linha provisória de cada pedido foi fechada


@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_d15_c_duas_decisoes_no_mesmo_pedido_com_codigos_de_passos_diferentes_estornam_uma_vez_so(tmp_path, rodada):
    """Regressão do C6 do PLAN-012 com a confirmação por ação: duas abas decidem o MESMO pedido (aprovar), chaves e códigos de passos
    diferentes, ao mesmo tempo: um estorno só, nenhum 500."""
    import uuid

    m = novo_mundo(tmp_path)
    m.asaas.pagas(1)
    m.asaas.pausa_estorno = 0.05
    cli = semear_cliente(m, "ana", email="ana@exemplo.com.br")
    m.banco.executar("UPDATE assinaturas SET status_acesso = ?, primeira_paga_em = '2026-12-05' WHERE usuario_id = ?", assinaturas.EM_ANALISE, cli["id"])
    pid = semear_pedido(m, cli, pedido_em=f"{date.today().isoformat()} 09:00:00", prazo=date.today().isoformat())
    fin = m.http("financeiro", "suporte")
    a, b = _dois_clientes(m, fin)
    c0 = m.confirmacao(fin)
    c1 = m.confirmacao(fin, deslocamento=1, liberar=False)
    barreira = threading.Barrier(2, timeout=30)

    def decide(http, c):
        barreira.wait()
        try:
            return http.post(f"/equipe/v1/reembolsos/{pid}/decisao", json={"acao": "aprovar", "motivo": "Pagamento conferido no Asaas", "confirmacao": c},
                             headers={"Idempotency-Key": str(uuid.uuid4())}).status_code
        except BaseException as e:  # noqa: BLE001
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(2) as ex:
        fa, fb = ex.submit(decide, a, c0), ex.submit(decide, b, c1)
        ra, rb = fa.result(), fb.result()
    assert 200 in (ra, rb) and {ra, rb} <= {200, 403, 409}, (ra, rb)
    assert len(m.asaas.estornos) == 1 and len(m.asaas.tentativas_estorno) == 1, (m.asaas.tentativas_estorno, ra, rb)
    assert len(m.auditoria("reembolso_aprovado")) == 1
    assert registro.conferir_auditoria(m.banco) is None


# ------------------------------------------------------------------------------------------------ C8 (D-12): bilhete de troca de área

@pytest.mark.parametrize("rodada", [1, 2, 3])
def test_d12_c_o_mesmo_bilhete_resgatado_em_paralelo_cria_exatamente_uma_sessao(tmp_path, rodada):
    """O mesmo bilhete em 6 pedidos simultâneos, em dois `Banco` do MESMO arquivo (dois processos da API): o `UPDATE ... usado_em IS NULL` é
    atômico, então exatamente um pedido sai 200 e cria a sessão `admin`; os outros 5 levam 403 `troca_recusada`; nenhum 500 nem "database is locked"."""
    from fastapi.testclient import TestClient

    from app.equipe.main import create_equipe_app

    from .conftest import EquipeSemeada
    from .test_equipe_v1 import ORIGEM, com_cookie, cookie_de, login

    caminho = str(tmp_path / "identidade.db")
    eq = EquipeSemeada(Banco(caminho))
    app_a, app_b = create_equipe_app(eq.banco), create_equipe_app(Banco(caminho))
    ip = ("203.0.113.9", 50000)
    entrada = TestClient(app_a, client=ip)
    r = login(entrada, eq, "a1", "suporte")
    assert r.status_code == 200, r.text
    b = entrada.post("/equipe/v1/sessao/area", json={"destino": "admin"}, headers=com_cookie("suporte", cookie_de(r)[1])).json()["bilhete"]
    clientes = [TestClient(app_a if i % 2 else app_b, client=ip) for i in range(6)]
    barreira = threading.Barrier(len(clientes), timeout=30)

    def resgata(c):
        barreira.wait()
        try:
            r = c.post("/equipe/v1/sessao/area/resgate", json={"bilhete": b}, headers={"Origin": ORIGEM["admin"]})
            return (r.status_code, r.json().get("detail", {}).get("codigo") if r.status_code != 200 else "ok")
        except BaseException as e:  # noqa: BLE001 - `database is locked` etc. contam como falha do teste
            return f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(len(clientes)) as ex:
        resultados = list(ex.map(resgata, clientes))
    assert resultados.count((200, "ok")) == 1, resultados
    assert resultados.count((403, "troca_recusada")) == len(clientes) - 1, resultados
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_sessoes WHERE area = 'admin'")["n"] == 1
    assert eq.banco.um("SELECT COUNT(*) AS n FROM auditoria WHERE acao = 'trocou_area'")["n"] == 1
    assert registro.conferir_auditoria(eq.banco) is None
