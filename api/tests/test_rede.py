"""ARES-SEC-046 (PLAN-010-REMEDIATION, R2): `app.servicos.rede` (rede de origem do login da equipe e conferência de `ADMIN_IPS`).

`rede_de_origem` agrupa o IP no /24 (IPv4) ou no /64 (IPv6); IPv4 mapeado em IPv6 conta como IPv4; ilegível cai num balde só ("?").
`ip_permitido` é a conferência de `ADMIN_IPS` que antes vivia em `identidade_equipe._ip_permitido` (mesma semântica).
"""
from __future__ import annotations

import importlib

import pytest


@pytest.fixture
def rede():
    return importlib.import_module("app.servicos.rede")


@pytest.mark.parametrize("ip, esperado", [
    ("203.0.113.7", "v4:203.0.113.0/24"),
    ("203.0.113.200", "v4:203.0.113.0/24"),
    ("  203.0.113.7  ", "v4:203.0.113.0/24"),
    ("203.0.114.7", "v4:203.0.114.0/24"),
    ("2001:db8:1:2::1", "v6:2001:db8:1:2::/64"),
    ("2001:db8:1:2:ffff:ffff:ffff:ffff", "v6:2001:db8:1:2::/64"),
    ("2001:DB8:1:3::5", "v6:2001:db8:1:3::/64"),
    ("::ffff:203.0.113.200", "v4:203.0.113.0/24"),  # IPv4 mapeado = IPv4
    ("::ffff:cb00:71c8", "v4:203.0.113.0/24"),  # o mesmo, em hexadecimal
    ("fe80::1%eth0", "v6:fe80::/64"),  # zona de interface é ignorada
])
def test_rede_de_origem_agrupa_em_24_e_64(rede, ip, esperado):
    assert rede.rede_de_origem(ip) == esperado


@pytest.mark.parametrize("ip", [None, "", "   ", "testclient", "not-an-ip", "999.1.1.1", "203.0.113", "203.0.113.7/24"])
def test_ip_ilegivel_cai_num_balde_so(rede, ip):
    assert rede.rede_de_origem(ip) == "?"


def test_redes_diferentes_dao_valores_diferentes(rede):
    assert len({rede.rede_de_origem(i) for i in ("203.0.113.7", "203.0.114.7", "2001:db8:1:2::1", "2001:db8:1:3::1", "?")}) == 5


def test_ip_permitido_lista_vazia_deixa_passar_tudo(rede):
    for ip in ("203.0.113.7", None, "", "lixo"):
        assert rede.ip_permitido(ip, "") is True
        assert rede.ip_permitido(ip, " , ") is True


def test_ip_permitido_confere_as_faixas(rede):
    faixas = "203.0.113.0/24, 2001:db8::/32, 198.51.100.7"
    assert rede.ip_permitido("203.0.113.50", faixas)
    assert rede.ip_permitido("2001:db8::5", faixas)
    assert rede.ip_permitido("198.51.100.7", faixas)
    assert rede.ip_permitido("::ffff:203.0.113.9", faixas)  # IPv4 mapeado entra pela faixa IPv4
    assert not rede.ip_permitido("198.51.100.8", faixas)
    assert not rede.ip_permitido("2001:db9::1", faixas)


def test_ip_ilegivel_nao_passa_com_lista_e_faixa_invalida_nao_libera_ninguem(rede):
    for ip in (None, "", "?", "not-an-ip"):
        assert rede.ip_permitido(ip, "203.0.113.0/24") is False
    assert rede.ip_permitido("203.0.113.7", "banana") is False
    assert rede.ip_permitido("203.0.113.7", "banana, 203.0.113.0/24") is True
