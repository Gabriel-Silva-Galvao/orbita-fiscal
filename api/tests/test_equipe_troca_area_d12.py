"""PLAN-014 C8 (D-12, RF-07): um login, duas áreas, pelo "bilhete de troca de área" (D-A). D12-1 a D12-10 do §9.6 e os controles do §8.

O pedido (`POST /equipe/v1/sessao/area`) é feito com a sessão da área de origem; o resgate (`POST /equipe/v1/sessao/area/resgate`) só leva o
bilhete no corpo (a área de destino ainda não tem cookie) e cria a sessão da outra área. Pessoas e e-mails fictícios (`@orbita.test`)."""
from __future__ import annotations

import hashlib
import logging
import re
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.equipe import sessao as sessao_mod
from app.servicos import identidade_equipe as ide
from app.servicos import rede as rede_mod

from .test_equipe_v1 import ORIGEM, SESSAO, EU, com_cookie, cookie_de, corpo, liberar_passo, login, v1  # noqa: F401 (v1 é fixture)

import os

AREA = "/equipe/v1/sessao/area"
RESGATE = "/equipe/v1/sessao/area/resgate"
TEXTO_RECUSA = "Não deu para abrir esta área. Entre de novo."
DENTRO = "203.0.113.9"  # dentro de 203.0.113.0/24
OUTRA_REDE = "198.51.100.7"
S = get_settings()


def _cliente(app, ip: str = DENTRO) -> TestClient:
    return TestClient(app, client=(ip, 50000))


def _admin_ips(monkeypatch, valor: str) -> None:
    s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp=os.environ["EQUIPE_CHAVE_TOTP"], admin_ips=valor)
    monkeypatch.setattr(ide, "get_settings", lambda: s)
    monkeypatch.setattr(sessao_mod, "get_settings", lambda: s)


def entrar(app, eq, id_: str = "a1", area: str = "suporte", ip: str = DENTRO):
    """Login de verdade (grava `login_id`). Devolve (cliente, token)."""
    http = _cliente(app, ip)
    r = login(http, eq, id_, area)
    assert r.status_code == 200, r.text
    return http, cookie_de(r)[1]


def pedir(http, area: str, token: str, destino: str):
    return http.post(AREA, json={"destino": destino}, headers=com_cookie(area, token))


def resgatar(http, area: str, bilhete: str):
    return http.post(RESGATE, json={"bilhete": bilhete}, headers={"Origin": ORIGEM[area]})


def bilhete_de(app, eq, id_: str = "a1", origem: str = "suporte", destino: str = "admin", ip: str = DENTRO):
    http, token = entrar(app, eq, id_, origem, ip)
    r = pedir(http, origem, token, destino)
    assert r.status_code == 200, r.text
    return http, token, r.json()["bilhete"]


def codigo_de(r) -> str:
    return r.json()["detail"]["codigo"]


def sessoes(eq, area: str | None = None) -> list[dict]:
    if area:
        return eq.banco.todos("SELECT * FROM equipe_sessoes WHERE area = ? ORDER BY criada_em", area)
    return eq.banco.todos("SELECT * FROM equipe_sessoes ORDER BY criada_em")


def auditoria(eq, acao: str, equipe_id: str | None = None) -> list[dict]:
    if equipe_id:
        return eq.banco.todos("SELECT * FROM auditoria WHERE acao = ? AND equipe_id = ? ORDER BY id", acao, equipe_id)
    return eq.banco.todos("SELECT * FROM auditoria WHERE acao = ? ORDER BY id", acao)


# ----------------------------------------------------------------------------------------------------------------------
# Migração 14 e login_id
# ----------------------------------------------------------------------------------------------------------------------

def test_login_grava_login_id_aleatorio_e_logins_separados_tem_ids_diferentes(v1):
    http, eq = v1
    entrar(http.app, eq, "a1", "suporte")
    entrar(http.app, eq, "a1", "suporte")
    ids = [s["login_id"] for s in sessoes(eq)]
    assert len(ids) == 2 and all(isinstance(i, str) and len(i) >= 16 for i in ids) and ids[0] != ids[1]


def test_reautenticar_mantem_o_login_id(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    antes = sessoes(eq)[0]["login_id"]
    liberar_passo(eq)
    r = c.post("/equipe/v1/sessao/reautenticar", json={"senha": eq.senha, "codigo": eq.codigo("a1", time.time())}, headers=com_cookie("suporte", token))
    assert r.status_code == 200, r.text
    assert [s["login_id"] for s in sessoes(eq)] == [antes]


# ----------------------------------------------------------------------------------------------------------------------
# D12-1: o caminho feliz
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_1_admin_pede_bilhete_e_resgata_na_origem_admin(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    r = pedir(c, "suporte", token, "admin")
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"bilhete", "url"} and len(d["bilhete"]) >= 43
    assert d["url"].startswith(S.admin_url.rstrip("/")) and d["url"].endswith("#b=" + d["bilhete"])  # no fragmento, nunca na query
    assert "?" not in d["url"]
    res = resgatar(_cliente(http.app), "admin", d["bilhete"])
    assert res.status_code == 200, res.text
    saida = res.json()
    assert set(saida) == {"id", "nome", "papel", "area", "expira_em", "ociosa_ate"} and saida["area"] == "admin" and saida["papel"] == "admin"
    nome, novo = cookie_de(res)
    assert nome == "__Host-orbita_admin" and novo != token and novo not in res.text
    attrs = sorted(a.strip() for a in res.headers["set-cookie"].lower().split(";")[1:])
    assert attrs == ["httponly", "path=/", "samesite=strict", "secure"]
    ss, sa = sessoes(eq, "suporte"), sessoes(eq, "admin")
    assert len(ss) == 1 and len(sa) == 1 and ss[0]["login_id"] == sa[0]["login_id"] and sa[0]["equipe_id"] == "a1"
    assert _cliente(http.app).get(EU, headers=com_cookie("admin", novo)).json()["area"] == "admin"
    assert _cliente(http.app).get(EU, headers=com_cookie("suporte", token)).status_code == 200  # a de origem segue valendo
    linhas = auditoria(eq, "trocou_area", "a1")
    assert len(linhas) == 1 and linhas[0]["alvo_id"] == "admin" and linhas[0]["motivo"] is None


def test_d12_1_admin_no_admin_volta_ao_suporte(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "admin")
    d = pedir(c, "admin", token, "suporte").json()
    assert d["url"].startswith(S.suporte_url.rstrip("/"))
    res = resgatar(_cliente(http.app), "suporte", d["bilhete"])
    assert res.status_code == 200 and res.json()["area"] == "suporte" and cookie_de(res)[0] == "__Host-orbita_suporte"


@pytest.mark.parametrize("id_", ["s1", "f1"])
def test_suporte_e_financeiro_nao_tem_para_onde_trocar_no_suporte(v1, id_):
    http, eq = v1
    c, token = entrar(http.app, eq, id_, "suporte")
    r = pedir(c, "suporte", token, "suporte")
    assert r.status_code == 422


# ----------------------------------------------------------------------------------------------------------------------
# D12-2: papel
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("id_", ["s1", "f1"])
def test_d12_2_suporte_e_financeiro_pedindo_admin_levam_403_troca_recusada(v1, id_):
    http, eq = v1
    c, token = entrar(http.app, eq, id_, "suporte")
    r = pedir(c, "suporte", token, "admin")
    assert r.status_code == 403 and codigo_de(r) == "troca_recusada" and r.json()["detail"]["mensagem"] == TEXTO_RECUSA
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 0


def test_d12_2_destino_igual_a_area_atual_ou_invalido_leva_422_e_campo_extra_tambem(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    for json in ({"destino": "suporte"}, {"destino": "root"}, {"destino": None}, {}, {"destino": "admin", "papel": "admin"},
                 {"destino": "admin", "area": "admin"}):
        assert c.post(AREA, json=json, headers=com_cookie("suporte", token)).status_code == 422, json
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 0


def test_d12_2_sessao_sem_login_id_nao_troca_de_area_falha_fechada(v1):
    http, eq = v1
    from app.equipe.sessao import COOKIE, criar_sessao

    criar_sessao(eq.banco, "a1", "suporte", "token-antigo-sem-login-id-0000000000")
    r = _cliente(http.app).post(AREA, json={"destino": "admin"}, headers=com_cookie("suporte", "token-antigo-sem-login-id-0000000000"))
    assert r.status_code == 403 and codigo_de(r) == "troca_recusada"
    assert COOKIE["suporte"]  # só para usar o import


def test_pedido_sem_sessao_ou_sem_origem_nao_cria_bilhete(v1):
    http, eq = v1
    r = _cliente(http.app).post(AREA, json={"destino": "admin"}, headers={"Origin": ORIGEM["suporte"]})
    assert r.status_code == 401 and codigo_de(r) == "sem_sessao_equipe"
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 0


# ----------------------------------------------------------------------------------------------------------------------
# D12-3: ADMIN_IPS
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_3_ip_fora_de_admin_ips_no_pedido_leva_403_ip_recusado(v1, monkeypatch):
    http, eq = v1
    _admin_ips(monkeypatch, "203.0.113.0/24")
    c, token = entrar(http.app, eq, "a1", "suporte", DENTRO)
    fora = _cliente(http.app, OUTRA_REDE)
    r = pedir(fora, "suporte", token, "admin")  # o cookie do suporte vale em qualquer IP; o destino admin, não
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado"
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 0
    assert pedir(c, "suporte", token, "admin").status_code == 200  # dentro da lista, sim


def test_d12_3_ip_fora_de_admin_ips_no_resgate_leva_403_antes_de_tocar_no_bilhete_e_a_sessao_admin_segue_recusada(v1, monkeypatch):
    http, eq = v1
    _admin_ips(monkeypatch, "203.0.113.0/24")
    _, _, b = bilhete_de(http.app, eq)
    r = resgatar(_cliente(http.app, OUTRA_REDE), "admin", b)
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado" and "set-cookie" not in r.headers
    assert eq.banco.um("SELECT usado_em FROM equipe_trocas_area")["usado_em"] is None  # nada foi consumido
    ok = resgatar(_cliente(http.app, DENTRO), "admin", b)
    assert ok.status_code == 200
    token_admin = cookie_de(ok)[1]
    r = _cliente(http.app, OUTRA_REDE).get(EU, headers=com_cookie("admin", token_admin))  # a cada pedido, mesmo com a sessão certa
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado"
    assert _cliente(http.app, DENTRO).get(EU, headers=com_cookie("admin", token_admin)).status_code == 200


# ----------------------------------------------------------------------------------------------------------------------
# D12-4: uso único, validade, rede, origem
# ----------------------------------------------------------------------------------------------------------------------

def _recusa(r) -> None:
    assert r.status_code == 403 and codigo_de(r) == "troca_recusada" and r.json()["detail"]["mensagem"] == TEXTO_RECUSA, r.text
    assert "set-cookie" not in r.headers


def test_d12_4_bilhete_reutilizado_leva_403_e_so_uma_sessao_nasce(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    assert resgatar(_cliente(http.app), "admin", b).status_code == 200
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert len(sessoes(eq, "admin")) == 1


def test_d12_4_bilhete_vencido_com_61_segundos_leva_403_e_com_59_ainda_vale(v1):
    http, eq = v1
    _, _, b1 = bilhete_de(http.app, eq)
    eq.banco.executar("UPDATE equipe_trocas_area SET criado_em = criado_em - 61")
    _recusa(resgatar(_cliente(http.app), "admin", b1))
    assert sessoes(eq, "admin") == []
    _, _, b2 = bilhete_de(http.app, eq)
    eq.banco.executar("UPDATE equipe_trocas_area SET criado_em = criado_em - 59 WHERE usado_em IS NULL")
    assert resgatar(_cliente(http.app), "admin", b2).status_code == 200


def test_d12_4_bilhete_de_outra_rede_leva_403_e_nao_vira_sessao(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq, ip=DENTRO)
    _recusa(resgatar(_cliente(http.app, OUTRA_REDE), "admin", b))
    assert sessoes(eq, "admin") == []
    _recusa(resgatar(_cliente(http.app, DENTRO), "admin", b))  # queimado: quem o viu na rede errada não tem segunda chance (falha fechada)


def test_d12_4_mesma_rede_com_outro_ip_vale(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq, ip="203.0.113.9")
    assert resgatar(_cliente(http.app, "203.0.113.200"), "admin", b).status_code == 200  # mesma /24


def test_d12_4_origem_errada_leva_403_e_nao_cria_sessao(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)  # bilhete para `admin`
    _recusa(resgatar(_cliente(http.app), "suporte", b))  # resgatado na origem do suporte
    assert len(sessoes(eq, "suporte")) == 1 and sessoes(eq, "admin") == []


def test_d12_4_bilhete_desconhecido_ou_torto_nunca_cria_sessao(v1):
    http, eq = v1
    entrar(http.app, eq, "a1", "suporte")
    antes = len(sessoes(eq))
    for lixo in ("x", "A" * 43, "A" * 64, "' OR 1=1 --", "\u0000", "%", "bilhete com espaço"):
        _recusa(resgatar(_cliente(http.app), "admin", lixo))
    for invalido in ("", "A" * 65):
        assert _cliente(http.app).post(RESGATE, json={"bilhete": invalido}, headers={"Origin": ORIGEM["admin"]}).status_code == 422
    for json in ({}, {"bilhete": None}, {"bilhete": 123}, {"bilhete": ["a"]}):
        assert _cliente(http.app).post(RESGATE, json=json, headers={"Origin": ORIGEM["admin"]}).status_code == 422
    assert len(sessoes(eq)) == antes


def test_d12_4_sair_antes_do_resgate_mata_o_bilhete(v1):
    http, eq = v1
    c, token, b = bilhete_de(http.app, eq)
    assert c.delete(SESSAO, headers=com_cookie("suporte", token)).status_code == 204
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq) == []


def test_d12_4_login_ocioso_ou_vencido_na_origem_nao_resgata(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    eq.banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ultimo_uso - 3600")  # 30 min sem uso: a sessão de origem já caiu
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq, "admin") == []


# ----------------------------------------------------------------------------------------------------------------------
# D12-5: papel e conta relidos
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_5_membro_removido_entre_o_pedido_e_o_resgate_leva_403(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 'a1'")
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq, "admin") == []


def test_d12_5_membro_rebaixado_entre_o_pedido_e_o_resgate_leva_403(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    eq.banco.executar("UPDATE equipe SET papel = 'suporte' WHERE id = 'a1'")
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq, "admin") == []


def test_d12_5_rebaixado_antes_de_pedir_o_admin_leva_403(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    eq.banco.executar("UPDATE equipe SET papel = 'financeiro' WHERE id = 'a1'")
    r = pedir(c, "suporte", token, "admin")
    assert r.status_code == 403 and codigo_de(r) == "troca_recusada"


# ----------------------------------------------------------------------------------------------------------------------
# D12-6: o bilhete só existe como hash
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_6_bilhete_nao_aparece_em_log_auditoria_nem_tabela_em_claro(v1, caplog):
    http, eq = v1
    caplog.set_level(logging.DEBUG)
    c, token, b = bilhete_de(http.app, eq)
    res = resgatar(_cliente(http.app), "admin", b)
    resgatar(_cliente(http.app), "admin", b)  # o 403 também não pode logar o bilhete
    novo = cookie_de(res)[1]
    for segredo in (b, token, novo):
        assert segredo not in caplog.text
    linha = eq.banco.um("SELECT * FROM equipe_trocas_area")
    assert linha["bilhete_hash"] == hashlib.sha256(b.encode()).hexdigest() and b not in " ".join(str(v) for v in linha.values())
    for tabela in ("auditoria", "equipe_tentativas", "equipe_uso", "equipe_bloqueios"):
        for l in eq.banco.todos(f"SELECT * FROM {tabela}"):
            assert b not in " ".join(str(v) for v in l.values()), tabela
    rede = linha["rede"]
    assert "203.0.113" not in rede and re.fullmatch(r"[0-9a-f]{64}", rede)  # a rede também só como hash
    assert linha["login_id"] and linha["equipe_id"] == "a1" and linha["area_destino"] == "admin"


# ----------------------------------------------------------------------------------------------------------------------
# D12-7: as 8 h não se estendem
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_7_sessao_nova_herda_criada_em_e_cai_as_8h_do_login_original(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    eq.banco.executar("UPDATE equipe_sessoes SET criada_em = criada_em - 3 * 3600")
    origem = sessoes(eq)[0]
    b = pedir(c, "suporte", token, "admin").json()["bilhete"]
    res = resgatar(_cliente(http.app), "admin", b)
    assert res.status_code == 200
    nova = sessoes(eq, "admin")[0]
    assert nova["criada_em"] == origem["criada_em"]
    assert res.json()["expira_em"] == pytest.approx(origem["criada_em"] + 8 * 3600)  # não é "agora + 8 h"
    eq.banco.executar("UPDATE equipe_sessoes SET criada_em = criada_em - 5 * 3600 - 60")  # agora passou das 8 h do login
    r = _cliente(http.app).get(EU, headers=com_cookie("admin", cookie_de(res)[1]))
    assert r.status_code == 401 and codigo_de(r) == "sem_sessao_equipe"


def test_d12_7_resgate_depois_das_8h_do_login_leva_403(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    b = pedir(c, "suporte", token, "admin").json()["bilhete"]
    eq.banco.executar("UPDATE equipe_sessoes SET criada_em = criada_em - 8 * 3600 - 10")
    eq.banco.executar("UPDATE equipe_trocas_area SET sessao_criada_em = sessao_criada_em - 8 * 3600 - 10")
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq, "admin") == []


# ----------------------------------------------------------------------------------------------------------------------
# D12-8: bloqueios da conta+área de destino
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_8_fator_trancado_na_conta_e_area_admin_leva_403_no_resgate(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    chave = ide._chave_do_fator(ide._sha("conta:a1:admin"))
    eq.banco.executar("INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES (?, ?)", chave, time.time() + 900)
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq, "admin") == []


def test_d12_8_rede_trancada_na_conta_e_area_admin_leva_403_no_resgate(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    chave = ide._chave_da_rede("conta:a1:admin", rede_mod.rede_de_origem(DENTRO))
    eq.banco.executar("INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES (?, ?)", chave, time.time() + 900)
    _recusa(resgatar(_cliente(http.app), "admin", b))
    assert sessoes(eq, "admin") == []


def test_d12_8_bloqueio_do_suporte_nao_barra_o_admin_e_vice_versa(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    eq.banco.executar("INSERT INTO equipe_bloqueios (chave_hash, ate) VALUES (?, ?)",
                      ide._chave_do_fator(ide._sha("conta:a1:suporte")), time.time() + 900)  # tranca só o suporte
    assert resgatar(_cliente(http.app), "admin", b).status_code == 200


# ----------------------------------------------------------------------------------------------------------------------
# D12-9: CSRF e corpo
# ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("caminho", [AREA, RESGATE])
def test_d12_9_sem_origin_ou_com_origem_estranha_leva_403_origem_recusada(v1, caminho):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    corpo_ = {"destino": "admin"} if caminho == AREA else {"bilhete": "A" * 43}
    for headers in ({"Cookie": f"__Host-orbita_suporte={token}"},
                    {"Origin": "https://evil.example", "Cookie": f"__Host-orbita_suporte={token}"},
                    {"Origin": "null"}):
        r = c.post(caminho, json=corpo_, headers=headers)
        assert r.status_code == 403, (caminho, headers, r.text)
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 0 and len(sessoes(eq)) == 1


def test_d12_9_cors_so_das_duas_origens_e_o_preflight_dos_dois_caminhos(v1):
    http, _ = v1
    for caminho in (AREA, RESGATE):
        for origem in (S.suporte_url, S.admin_url):
            r = http.options(caminho, headers={"Origin": origem, "Access-Control-Request-Method": "POST",
                                               "Access-Control-Request-Headers": "content-type"})
            assert r.status_code == 200 and r.headers["access-control-allow-origin"] == origem
        r = http.options(caminho, headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        assert r.status_code == 400 and "access-control-allow-origin" not in r.headers


def test_d12_9_resposta_dos_dois_caminhos_nao_fica_em_cache(v1):
    http, eq = v1
    c, token, b = bilhete_de(http.app, eq)
    r = pedir(c, "suporte", token, "admin")
    assert r.headers["cache-control"] == "no-store"
    assert resgatar(_cliente(http.app), "admin", b).headers["cache-control"] == "no-store"


# ----------------------------------------------------------------------------------------------------------------------
# Limite por IP do resgate (só as falhas contam; mecanismo do login: `equipe_tentativas`, `_limites().ip`)
# ----------------------------------------------------------------------------------------------------------------------

def _falhar(app, n: int, ip: str) -> None:
    for i in range(n):
        _recusa(resgatar(_cliente(app, ip), "admin", f"inexistente-{i:03d}-" + "A" * 20))


def test_resgate_20_falhas_do_mesmo_ip_e_o_21o_leva_429_sem_tocar_no_bilhete_valido(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq, ip=DENTRO)
    limite = ide._limites().ip
    assert limite == 20
    _falhar(http.app, limite, DENTRO)
    r = resgatar(_cliente(http.app, DENTRO), "admin", b)  # bilhete VÁLIDO, mas o IP já estourou
    assert r.status_code == 429 and codigo_de(r) == "muitas_tentativas" and "set-cookie" not in r.headers
    assert r.json()["detail"]["mensagem"] == ide._muitas_tentativas().mensagem  # o mesmo texto do login
    assert eq.banco.um("SELECT usado_em FROM equipe_trocas_area")["usado_em"] is None  # nada foi gasto
    assert sessoes(eq, "admin") == []


def test_resgate_outro_ip_nao_e_afetado_pelo_limite_de_um_ip(v1):
    http, eq = v1
    _, _, b = bilhete_de(http.app, eq, ip=DENTRO)
    _falhar(http.app, ide._limites().ip, "203.0.113.200")
    assert resgatar(_cliente(http.app, "203.0.113.200"), "admin", b).status_code == 429
    assert resgatar(_cliente(http.app, DENTRO), "admin", b).status_code == 200  # outro IP, mesmo bilhete e mesma rede


def test_resgate_com_sucesso_nao_conta_no_limite_e_nao_gasta_o_do_login(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    for _ in range(ide._limites().ip + 1):
        eq.banco.executar("DELETE FROM equipe_uso")  # o limite por pessoa do PEDIDO não é o assunto aqui
        b = pedir(c, "suporte", token, "admin").json()["bilhete"]
        assert resgatar(_cliente(http.app, DENTRO), "admin", b).status_code == 200
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE tipo = 'ip'")["n"] <= 1  # só a do login; nenhum sucesso do resgate
    _falhar(http.app, ide._limites().ip - 1, DENTRO)  # ainda cabe: os sucessos não entraram na conta
    _recusa(resgatar(_cliente(http.app, DENTRO), "admin", "x" * 43))


def test_resgate_com_ip_fora_de_admin_ips_segue_primeiro_e_nao_conta(v1, monkeypatch):
    http, eq = v1
    _admin_ips(monkeypatch, "203.0.113.0/24")
    for _ in range(ide._limites().ip + 1):
        r = resgatar(_cliente(http.app, OUTRA_REDE), "admin", "x" * 43)
        assert r.status_code == 403 and codigo_de(r) == "ip_recusado"
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas")["n"] == 0


# ----------------------------------------------------------------------------------------------------------------------
# Limite por pessoa
# ----------------------------------------------------------------------------------------------------------------------

def test_pedidos_de_troca_tem_limite_de_10_em_15_minutos_por_pessoa(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    codigos = [pedir(c, "suporte", token, "admin").status_code for _ in range(11)]
    assert codigos == [200] * 10 + [429]
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 10
    outro, tk = entrar(http.app, eq, "a1", "admin")  # a mesma pessoa em outro login: o limite é por pessoa
    assert pedir(outro, "admin", tk, "suporte").status_code == 429


# ----------------------------------------------------------------------------------------------------------------------
# D12-10 (Q-06): sair
# ----------------------------------------------------------------------------------------------------------------------

def test_d12_10_sair_no_suporte_derruba_a_sessao_admin_do_mesmo_login_e_audita_uma_linha_por_sessao(v1):
    http, eq = v1
    c, token, b = bilhete_de(http.app, eq)
    res = resgatar(_cliente(http.app), "admin", b)
    tk_admin = cookie_de(res)[1]
    r = c.delete(SESSAO, headers=com_cookie("suporte", token))
    assert r.status_code == 204
    assert sessoes(eq) == []
    assert _cliente(http.app).get(EU, headers=com_cookie("admin", tk_admin)).status_code == 401
    assert len(auditoria(eq, "saiu", "a1")) == 2


def test_d12_10_sair_no_admin_derruba_a_sessao_do_suporte_do_mesmo_login(v1):
    http, eq = v1
    c, token, b = bilhete_de(http.app, eq)
    tk_admin = cookie_de(resgatar(_cliente(http.app), "admin", b))[1]
    assert _cliente(http.app).delete(SESSAO, headers=com_cookie("admin", tk_admin)).status_code == 204
    assert sessoes(eq) == [] and c.get(EU, headers=com_cookie("suporte", token)).status_code == 401


def test_d12_10_logins_separados_continuam_independentes(v1):
    http, eq = v1
    c1, t1, b = bilhete_de(http.app, eq)
    tk_admin = cookie_de(resgatar(_cliente(http.app), "admin", b))[1]
    c2, t2 = entrar(http.app, eq, "a1", "suporte")  # outro login da mesma pessoa
    assert c2.delete(SESSAO, headers=com_cookie("suporte", t2)).status_code == 204
    assert [s["area"] for s in sessoes(eq)] == ["suporte", "admin"] or {s["area"] for s in sessoes(eq)} == {"suporte", "admin"}
    assert c1.get(EU, headers=com_cookie("suporte", t1)).status_code == 200
    assert _cliente(http.app).get(EU, headers=com_cookie("admin", tk_admin)).status_code == 200
    assert len(auditoria(eq, "saiu", "a1")) == 1


def test_d12_10_login_id_de_outra_pessoa_nunca_e_tocado(v1):
    http, eq = v1
    c, token = entrar(http.app, eq, "a1", "suporte")
    outro, tk = entrar(http.app, eq, "s1", "suporte")
    eq.banco.executar("UPDATE equipe_sessoes SET login_id = (SELECT login_id FROM equipe_sessoes WHERE equipe_id = 'a1')")  # colisão forçada
    assert c.delete(SESSAO, headers=com_cookie("suporte", token)).status_code == 204
    assert outro.get(EU, headers=com_cookie("suporte", tk)).status_code == 200


def test_d12_10_sessao_antiga_sem_login_id_so_encerra_a_propria(v1):
    http, eq = v1
    from app.equipe.sessao import criar_sessao

    criar_sessao(eq.banco, "a1", "suporte", "tk-antigo-1-0000000000000000")
    criar_sessao(eq.banco, "a1", "admin", "tk-antigo-2-0000000000000000")
    assert _cliente(http.app).delete(SESSAO, headers=com_cookie("suporte", "tk-antigo-1-0000000000000000")).status_code == 204
    assert [s["area"] for s in sessoes(eq)] == ["admin"]


def test_sair_com_sessao_morta_do_mesmo_login_nao_audita_a_morta(v1):
    http, eq = v1
    c, token, b = bilhete_de(http.app, eq)
    resgatar(_cliente(http.app), "admin", b)
    eq.banco.executar("UPDATE equipe_sessoes SET ultimo_uso = ultimo_uso - 3600 WHERE area = 'admin'")  # a do admin está ociosa (morta)
    assert c.delete(SESSAO, headers=com_cookie("suporte", token)).status_code == 204
    assert sessoes(eq) == [] and len(auditoria(eq, "saiu", "a1")) == 1


# ----------------------------------------------------------------------------------------------------------------------
# Matriz, rotas públicas e limpeza
# ----------------------------------------------------------------------------------------------------------------------

def test_trocar_area_na_matriz_todos_nas_duas_areas_sem_confirmacao_nem_motivo():
    from app.servicos import permissoes

    regra = permissoes.ACOES["trocar_area"]
    assert (regra.reauth, regra.motivo) == (False, "nao")
    assert permissoes.pode("suporte", "suporte", "trocar_area") and permissoes.pode("financeiro", "suporte", "trocar_area")
    assert permissoes.pode("admin", "suporte", "trocar_area") and permissoes.pode("admin", "admin", "trocar_area")
    assert not permissoes.pode("suporte", "admin", "trocar_area") and not permissoes.pode("financeiro", "admin", "trocar_area")


def test_so_o_resgate_foi_acrescentado_as_rotas_publicas():
    from app.equipe.main import ROTAS_PUBLICAS

    assert ROTAS_PUBLICAS == frozenset({"GET /saude", "POST /equipe/v1/sessao", "DELETE /equipe/v1/sessao", "POST /equipe/v1/sessao/area/resgate"})
    assert "POST /equipe/v1/sessao/area" not in ROTAS_PUBLICAS  # o pedido exige sessão


def test_limpeza_apaga_bilhetes_com_mais_de_1_dia(v1):
    from app import rotinas

    http, eq = v1
    _, _, b = bilhete_de(http.app, eq)
    agora = time.time()
    assert rotinas.limpeza(eq.banco, agora)["equipe_trocas_area"] == 0
    eq.banco.executar("UPDATE equipe_trocas_area SET criado_em = ?", agora - 86400 - 5)
    assert rotinas.limpeza(eq.banco, agora)["equipe_trocas_area"] == 1
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_trocas_area")["n"] == 0


def test_resgate_nao_aceita_get_e_pedido_nao_aceita_get(v1):
    http, _ = v1
    for caminho in (AREA, RESGATE):
        assert http.get(caminho, headers={"Origin": ORIGEM["suporte"]}).status_code == 405
