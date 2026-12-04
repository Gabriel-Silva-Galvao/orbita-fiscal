"""PLAN-010-REMEDIATION R3 (ARES-QA-071): `ADMIN_IPS` conferido a CADA pedido da área `admin`, não só no login.

Antes: depois do login nada lia o IP; um cookie da área admin valia de qualquer endereço (`/eu` 200 e reautenticação 200 de fora
da lista; pentest P9-07 e P9-08). Decisão do dono (03/12/2026): conferir a cada pedido. A conferência fica em `sessao_da_area`
(área -> IP, se admin -> cookie -> banco), vale para toda rota que dependa dela e NÃO apaga a sessão (voltando para a rede
permitida, o mesmo cookie continua valendo). O IP é o da conexão (`ip_do_cliente`); `X-Forwarded-For` não é lido (SEC-030).
Pessoas e e-mails fictícios (`@orbita.test`).
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.equipe import sessao as sessao_mod
from app.equipe.sessao import COOKIE
from app.servicos import identidade_equipe as ide
from tests.test_equipe_matriz import codigo_de, visto
from tests.test_equipe_v1 import (  # noqa: F401  (`v1` é fixture: precisa estar no namespace deste módulo)
    EU, ORIGEM, REAUTH, com_cookie, cookie_de, login, n_sessoes, reauth, v1,
)

DENTRO = "203.0.113.9"  # dentro de 203.0.113.0/24
FORA = "198.51.100.77"  # o IP de fora usado no pentest P9-07/P9-08


def com_admin_ips(monkeypatch, valor: str) -> None:
    """Põe `ADMIN_IPS` na leitura do login (`identidade_equipe`) e na da sessão (`sessao`)."""
    s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp=os.environ["EQUIPE_CHAVE_TOTP"], admin_ips=valor)
    monkeypatch.setattr(ide, "get_settings", lambda: s)
    monkeypatch.setattr(sessao_mod, "get_settings", lambda: s)


def de(http, ip: str) -> TestClient:
    """Mesmo app, outro endereço de origem da conexão."""
    return TestClient(http.app, client=(ip, 5000))


def linha_da_sessao(eq):
    return eq.banco.um("SELECT token_hash, area, ultimo_uso, reauth_ate FROM equipe_sessoes")


def admin_logado(v1, monkeypatch, faixa="203.0.113.0/24"):
    """Admin entra de DENTRO da lista; devolve (http, eq, token)."""
    http, eq = v1
    com_admin_ips(monkeypatch, faixa)
    r = visto(login(de(http, DENTRO), eq, "a1", "admin"))
    assert r.status_code == 200, r.text
    return http, eq, cookie_de(r)[1]


def test_ares_qa_071_eu_de_fora_de_admin_ips_leva_403_ip_recusado(v1, monkeypatch):
    http, eq, token = admin_logado(v1, monkeypatch)
    r = visto(de(http, FORA).get(EU, headers=com_cookie("admin", token)))
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado", r.text
    assert "set-cookie" not in r.headers


def test_ares_qa_071_reautenticar_de_fora_de_admin_ips_leva_403_ip_recusado_e_nao_muda_a_sessao(v1, monkeypatch):
    http, eq, token = admin_logado(v1, monkeypatch)
    antes = linha_da_sessao(eq)
    r = visto(reauth(de(http, FORA), eq, "admin", token, "a1"))  # senha e código certos: só o IP está errado
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado", r.text
    assert "set-cookie" not in r.headers
    assert linha_da_sessao(eq) == antes  # nem token trocado nem `reauth_ate` gravado


def test_ares_qa_071_recusar_o_ip_nao_apaga_a_sessao_e_o_mesmo_cookie_volta_a_valer_dentro(v1, monkeypatch):
    http, eq, token = admin_logado(v1, monkeypatch)
    assert visto(de(http, FORA).get(EU, headers=com_cookie("admin", token))).status_code == 403
    assert n_sessoes(eq) == 1  # a sessão segue no banco
    dentro = visto(de(http, DENTRO).get(EU, headers=com_cookie("admin", token)))
    assert dentro.status_code == 200 and dentro.json()["area"] == "admin"


def test_ares_qa_071_de_dentro_o_eu_e_a_reautenticacao_funcionam(v1, monkeypatch):
    http, eq, token = admin_logado(v1, monkeypatch)
    cliente = de(http, DENTRO)
    assert visto(cliente.get(EU, headers=com_cookie("admin", token))).status_code == 200
    r = visto(reauth(cliente, eq, "admin", token, "a1"))
    assert r.status_code == 200 and set(r.json()) == {"reauth_ate"}


def test_ares_qa_071_a_ordem_e_ip_antes_do_cookie_sem_cookie_de_fora_tambem_leva_403_ip_recusado(v1, monkeypatch):
    http, eq = v1
    com_admin_ips(monkeypatch, "203.0.113.0/24")
    r = visto(de(http, FORA).get(EU, headers={"Origin": ORIGEM["admin"]}))
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado", r.text
    r = visto(de(http, FORA).get(EU, headers=com_cookie("admin", "token-que-nao-existe")))
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado", r.text  # nem chega a consultar o banco
    # de dentro, sem cookie, o resultado volta a ser o de sempre
    assert visto(de(http, DENTRO).get(EU, headers={"Origin": ORIGEM["admin"]})).status_code == 401


def test_ares_qa_071_x_forwarded_for_nao_libera_nem_bloqueia(v1, monkeypatch):
    http, eq, token = admin_logado(v1, monkeypatch)
    fora = visto(de(http, FORA).get(EU, headers={**com_cookie("admin", token), "X-Forwarded-For": DENTRO}))
    assert fora.status_code == 403 and codigo_de(fora) == "ip_recusado"
    dentro = visto(de(http, DENTRO).get(EU, headers={**com_cookie("admin", token), "X-Forwarded-For": FORA}))
    assert dentro.status_code == 200


def test_ares_qa_071_admin_ips_vazio_no_desenvolvimento_nao_filtra(v1, monkeypatch):
    http, eq = v1
    com_admin_ips(monkeypatch, "")
    r = visto(login(de(http, FORA), eq, "a1", "admin"))
    assert r.status_code == 200, r.text
    token = cookie_de(r)[1]
    assert visto(de(http, FORA).get(EU, headers=com_cookie("admin", token))).status_code == 200
    assert visto(reauth(de(http, FORA), eq, "admin", token, "a1")).status_code == 200


def test_ares_qa_071_a_area_suporte_nao_e_afetada_por_admin_ips(v1, monkeypatch):
    http, eq = v1
    com_admin_ips(monkeypatch, "203.0.113.0/24")
    r = visto(login(de(http, FORA), eq, "a1", "suporte"))  # mesmo papel admin, mas na área suporte
    assert r.status_code == 200, r.text
    token = cookie_de(r)[1]
    assert visto(de(http, FORA).get(EU, headers=com_cookie("suporte", token))).status_code == 200
    assert visto(reauth(de(http, FORA), eq, "suporte", token, "a1")).status_code == 200


def test_ares_qa_071_o_cookie_do_suporte_nao_abre_o_admin_e_o_ip_continua_valendo_la(v1, monkeypatch):
    http, eq = v1
    com_admin_ips(monkeypatch, "203.0.113.0/24")
    token = cookie_de(visto(login(de(http, FORA), eq, "a1", "suporte")))[1]
    r = visto(de(http, FORA).get(EU, headers={"Origin": ORIGEM["admin"], "Cookie": f"{COOKIE['admin']}={token}"}))
    assert r.status_code == 403 and codigo_de(r) == "ip_recusado"
