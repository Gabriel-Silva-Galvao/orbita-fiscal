"""PLAN-015 C1 (ARES-SEC-051, RF-02, Q-01 a): o "Sair" numa área encerra as sessões do mesmo `login_id` também quando a sessão clicada já
passou de 30 min sem uso. S51-1 a S51-5 do §9.1 (a corrida está em `test_corridas_plan015.py`).

Cena: o Admin entra no `suporte.` e troca para o `admin.` pelo bilhete (mesmo `login_id`, D-12). Depois a aba do `suporte.` fica parada
(`ultimo_uso -= 3600`), a pessoa se afasta e a próxima usa o "Sair" dessa aba: a outra área TEM de cair junto. A linha ociosa não é apagada
antes das 8 h (decisão do dono, Q-01 a), mas continua recusada com 401 em toda rota (`_sessao_viva` é a porta de acesso). Pessoas e e-mails
fictícios (`@orbita.test`)."""
from __future__ import annotations

import time

import pytest

from app import rotinas
from app.equipe.sessao import MAXIMO_SEGUNDOS
from app.servicos import confirmacao_equipe
from app.servicos import identidade_equipe as ide
from app.servicos import totp
from app.servicos.base import ErroDeNegocio

from .test_equipe_troca_area_d12 import (  # noqa: F401 (v1 é fixture)
    AREA, DENTRO, RESGATE, _cliente, auditoria, bilhete_de, entrar, pedir, resgatar, sessoes,
)
from .test_equipe_v1 import EU, ORIGEM, SESSAO, com_cookie, cookie_de, v1  # noqa: F401

OCIOSA = 3600  # 60 min sem uso: bem além dos 30 min da ociosidade


def dois_logins(v1):
    """Admin `a1` com `suporte.` e `admin.` do MESMO login. Devolve (http, eq, token do suporte, token do admin)."""
    http, eq = v1
    c, tok_sup, bilhete = bilhete_de(http.app, eq)
    res = resgatar(_cliente(http.app), "admin", bilhete)
    assert res.status_code == 200, res.text
    tok_adm = cookie_de(res)[1]
    ss, sa = sessoes(eq, "suporte"), sessoes(eq, "admin")
    assert len(ss) == 1 and len(sa) == 1 and ss[0]["login_id"] and ss[0]["login_id"] == sa[0]["login_id"]
    return http, eq, tok_sup, tok_adm


def parar(eq, area: str = "suporte", por: int = OCIOSA) -> None:
    """A aba da `area` fica parada (a sessão passa dos 30 min sem uso, mas ainda não dos 8 h)."""
    eq.banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ultimo_uso - ? WHERE area = ?", por, area)


def eu(http, area: str, token: str) -> int:
    return _cliente(http.app).get(EU, headers=com_cookie(area, token)).status_code


def sair_pela_rota(http, area: str, token: str) -> int:
    return _cliente(http.app).delete(SESSAO, headers=com_cookie(area, token)).status_code


def saiu(eq) -> list[dict]:
    return auditoria(eq, "saiu", "a1")


# ----------------------------------------------------------------------------------------------------------------------
# S51-1 a S51-3: o defeito (vermelho antes da correção)
# ----------------------------------------------------------------------------------------------------------------------

def test_ares_sec_051_s51_1_sair_na_aba_ociosa_derruba_a_outra_area(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    assert eu(http, "admin", tok_adm) == 200
    parar(eq, "suporte")
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert eu(http, "admin", tok_adm) == 401  # antes da correção: 200 (a próxima pessoa usava o admin.)
    assert sessoes(eq) == []
    assert len(saiu(eq)) == 1  # só a sessão VIVA (a do admin) gera `saiu`; a ociosa não


def test_ares_sec_051_s51_2_leitura_na_aba_ociosa_antes_do_sair_nao_impede_o_efeito(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    assert eu(http, "suporte", tok_sup) == 401  # a leitura recusa; antes da correção ela também APAGAVA a linha ociosa
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert eu(http, "admin", tok_adm) == 401  # antes da correção: 200
    assert sessoes(eq) == []
    assert len(saiu(eq)) == 1


def test_ares_sec_051_s51_3_limpeza_antes_do_sair_nao_impede_o_efeito(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    rotinas.limpeza(eq.banco, time.time())  # antes da correção: apagava a linha ociosa e o login_id se perdia
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert eu(http, "admin", tok_adm) == 401  # antes da correção: 200
    assert sessoes(eq) == []
    assert len(saiu(eq)) == 1


def test_ares_sec_051_sair_no_admin_ocioso_derruba_o_suporte_vivo(v1):
    """O sentido contrário (a aba parada é a do `admin.`): mesma regra, a outra área cai."""
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "admin")
    assert sair_pela_rota(http, "admin", tok_adm) == 204
    assert eu(http, "suporte", tok_sup) == 401
    assert sessoes(eq) == [] and len(saiu(eq)) == 1


def test_ares_sec_051_sair_com_as_duas_ociosas_apaga_as_duas_e_nao_audita_saiu(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    parar(eq, "admin")
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert sessoes(eq) == [] and saiu(eq) == []
    assert eu(http, "admin", tok_adm) == 401


def test_ares_sec_051_servico_sair_devolve_true_se_encerrou_a_irma_viva(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    assert ide.sair(eq.banco, tok_sup, area="suporte") is True  # a irmã viva (admin) foi encerrada
    assert sessoes(eq) == []


def test_ares_sec_051_servico_sair_devolve_false_se_nada_vivo_foi_encerrado(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    parar(eq, "admin")
    assert ide.sair(eq.banco, tok_sup, area="suporte") is False  # as duas estavam ociosas: nada vivo foi encerrado
    assert sessoes(eq) == []
    assert ide.sair(eq.banco, tok_sup, area="suporte") is False  # idempotente


# ----------------------------------------------------------------------------------------------------------------------
# S51-4: guardas (passam antes e depois)
# ----------------------------------------------------------------------------------------------------------------------

def test_ares_sec_051_s51_4_logins_separados_continuam_independentes(v1):
    http, eq = v1
    _, tok_sup = entrar(http.app, eq, "a1", "suporte")
    _, tok_adm = entrar(http.app, eq, "a1", "admin")  # outro login, outro login_id
    ids = {s["area"]: s["login_id"] for s in sessoes(eq)}
    assert ids["suporte"] != ids["admin"]
    parar(eq, "suporte")
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert eu(http, "admin", tok_adm) == 200
    assert len(sessoes(eq, "admin")) == 1


def test_ares_sec_051_s51_4_login_id_nulo_so_encerra_a_propria(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    eq.banco.executar("UPDATE equipe_sessoes SET login_id = NULL")  # sessões antigas, de antes da migração 14
    parar(eq, "suporte")
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert eu(http, "admin", tok_adm) == 200
    assert sessoes(eq, "suporte") == [] and len(sessoes(eq, "admin")) == 1


def test_ares_sec_051_s51_4_sair_nao_toca_outra_pessoa_com_outro_login(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    _, tok_s1 = entrar(http.app, eq, "s1", "suporte")
    parar(eq, "suporte")  # a do a1 e a do s1 ficam ociosas; a do s1 não é tocada pelo sair do a1
    assert sair_pela_rota(http, "suporte", tok_sup) == 204
    assert [(s["equipe_id"], s["area"]) for s in sessoes(eq)] == [("s1", "suporte")]
    assert tok_s1


def test_ares_sec_051_s51_4_token_de_outra_area_nao_derruba_ninguem(v1):
    """O token do `suporte.` usado no `admin.` não encerra nada (regra existente do `area=`), nem a sessão ociosa."""
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    assert sair_pela_rota(http, "admin", tok_sup) == 204
    assert len(sessoes(eq)) == 2 and eu(http, "admin", tok_adm) == 200


def test_ares_sec_051_s51_4_sessao_ociosa_segue_401_em_eu_e_nao_e_apagada(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    assert eu(http, "suporte", tok_sup) == 401
    assert eu(http, "suporte", tok_sup) == 401
    assert len(sessoes(eq, "suporte")) == 1  # decisão Q-01 a: a linha fica até as 8 h (depois da correção)
    assert eu(http, "admin", tok_adm) == 200  # ler a ociosa não derruba a outra área (só o "Sair" faz isso)


def test_ares_sec_051_s51_4_sessao_ociosa_segue_401_na_confirmacao_d15(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    liberar = lambda: eq.banco.executar("UPDATE equipe_fator SET ultimo_passo = 0")  # noqa: E731
    liberar()
    with pytest.raises(ErroDeNegocio) as e:
        confirmacao_equipe.confirmar(eq.banco, token=tok_sup, senha=eq.senha, codigo=eq.codigo("a1", time.time()), ip=DENTRO, aparelho=None)
    assert (e.value.status, e.value.codigo) == (401, "sem_sessao_equipe")
    assert eq.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id = 'a1'")["ultimo_passo"] == 0  # nenhum código gasto


def test_ares_sec_051_s51_4_sessao_ociosa_segue_401_no_pedido_de_bilhete_e_na_reautenticacao(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")
    assert pedir(_cliente(http.app), "suporte", tok_sup, "admin").status_code == 401
    r = _cliente(http.app).post("/equipe/v1/sessao/reautenticar", json={"senha": eq.senha, "codigo": "000000"}, headers=com_cookie("suporte", tok_sup))
    assert r.status_code == 401 and r.json()["detail"]["codigo"] == "sem_sessao_equipe"


def test_ares_sec_051_s51_4_bilhete_de_origem_ociosa_nao_resgata(v1):
    http, eq = v1
    _, tok, bilhete = bilhete_de(http.app, eq)
    eq.banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ultimo_uso - ?", OCIOSA)
    r = resgatar(_cliente(http.app), "admin", bilhete)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "troca_recusada"
    assert sessoes(eq, "admin") == []


# ----------------------------------------------------------------------------------------------------------------------
# S51-5: limpeza só depois das 8 h; resetar_fator apaga tudo
# ----------------------------------------------------------------------------------------------------------------------

def test_ares_sec_051_s51_5_limpeza_apaga_so_depois_das_8_horas(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    parar(eq, "suporte")  # ociosa, mas criada agora
    agora = time.time()
    feito = rotinas.limpeza(eq.banco, agora)
    assert feito["sessoes_equipe"] == 0  # antes da correção: 1 (a ociosa)
    assert len(sessoes(eq)) == 2
    feito = rotinas.limpeza(eq.banco, agora + MAXIMO_SEGUNDOS - 60)  # 1 min antes das 8 h
    assert feito["sessoes_equipe"] == 0 and len(sessoes(eq)) == 2
    feito = rotinas.limpeza(eq.banco, agora + MAXIMO_SEGUNDOS + 60)  # passadas as 8 h: as duas caem juntas (criada_em copiada no resgate)
    assert feito["sessoes_equipe"] == 2 and sessoes(eq) == []


def test_ares_sec_051_s51_5_limpeza_mantem_a_ociosa_e_apaga_a_velha_de_outra_pessoa(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    _, tok_s1 = entrar(http.app, eq, "s1", "suporte")
    agora = time.time()
    eq.banco.executar("UPDATE equipe_sessoes SET criada_em = ? WHERE equipe_id = 's1'", agora - MAXIMO_SEGUNDOS - 10)
    parar(eq, "suporte")
    feito = rotinas.limpeza(eq.banco, agora)
    assert feito["sessoes_equipe"] == 1
    assert {(s["equipe_id"], s["area"]) for s in sessoes(eq)} == {("a1", "suporte"), ("a1", "admin")}


def test_ares_sec_051_s51_5_resetar_fator_apaga_todas_as_sessoes_do_membro(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    _, tok_s1 = entrar(http.app, eq, "s1", "suporte")
    parar(eq, "suporte")
    codigos = [totp.hash_codigo_recuperacao(c) for c in totp.gerar_codigos_recuperacao(10)]
    ide.resetar_fator(eq.banco, equipe_id="a1", sal=totp.novo_sal(), passo=1, codigos_hash=codigos, agora=time.time())
    assert [s["equipe_id"] for s in sessoes(eq)] == ["s1"]  # as duas do a1 (viva e ociosa) saíram; a de outro membro fica


def test_ares_sec_051_s51_5_membro_removido_perde_a_sessao_na_leitura(v1):
    """Conta removida continua apagando a linha na leitura (só a ociosidade deixou de apagar)."""
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 'a1'")
    assert eu(http, "suporte", tok_sup) == 401
    assert sessoes(eq, "suporte") == []


def test_ares_sec_051_s51_5_sessao_com_mais_de_8_horas_e_apagada_na_leitura(v1):
    http, eq, tok_sup, tok_adm = dois_logins(v1)
    eq.banco.executar("UPDATE equipe_sessoes SET criada_em = criada_em - ?", MAXIMO_SEGUNDOS + 60)
    assert eu(http, "suporte", tok_sup) == 401
    assert sessoes(eq, "suporte") == []
