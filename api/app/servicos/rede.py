"""Rede de origem e faixas de IP da equipe (PLAN-010; ARES-SEC-046 e `ADMIN_IPS`). Sem FastAPI e sem importar `app.equipe` nem
`identidade_equipe` (quem precisa destas funções importa daqui, nunca o contrário).

- `rede_de_origem(ip)`: o grupo do IP para o bloqueio do login (decisão do dono, 03/12/2026): /24 no IPv4, /64 no IPv6; IPv4
  mapeado em IPv6 (`::ffff:a.b.c.d`) conta como IPv4; IP ilegível ou ausente cai num balde só (`"?"`). Devolve um texto estável
  (`"v4:203.0.113.0/24"`, `"v6:2001:db8:1:2::/64"`), que `identidade_equipe` só usa DENTRO de um hash.
- `ip_permitido(ip, admin_ips)`: a conferência de `ADMIN_IPS` (antes `identidade_equipe._ip_permitido`, mesma semântica).
"""
from __future__ import annotations

import ipaddress

DESCONHECIDA = "?"


def _endereco(ip: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """IP legível, com o IPv4 mapeado já desembrulhado; None se ausente ou ilegível. Ignora espaços e a zona (`%eth0`)."""
    texto = (ip or "").strip().split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(texto)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def rede_de_origem(ip: str | None) -> str:
    """`"v4:a.b.c.0/24"`, `"v6:<prefixo>::/64"` ou `"?"` (ver o docstring do módulo)."""
    addr = _endereco(ip)
    if addr is None:
        return DESCONHECIDA
    prefixo = 24 if addr.version == 4 else 64
    return f"v{addr.version}:{ipaddress.ip_network(f'{addr}/{prefixo}', strict=False)}"


def ip_permitido(ip: str | None, admin_ips: str) -> bool:
    """Sem `ADMIN_IPS` (só em desenvolvimento) tudo passa. Com a lista, só o IP dentro de alguma faixa; IP ilegível não passa."""
    faixas = [f.strip() for f in (admin_ips or "").split(",") if f.strip()]
    if not faixas:
        return True
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    for f in faixas:
        try:
            rede = ipaddress.ip_network(f, strict=False)
        except ValueError:
            continue  # faixa inválida nunca libera ninguém (problemas_da_equipe recusa subir com ela)
        if rede.version == addr.version and addr in rede:
            return True
    return False
