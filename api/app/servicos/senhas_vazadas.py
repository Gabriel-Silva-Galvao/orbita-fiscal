"""Lista local de senhas comuns/vazadas (PLAN-010, F1-T4, DN-06, RF-21).

É um arquivo de DADOS (`app/dados/senhas-comuns.txt`: uma senha por linha, em minúsculas, cabeçalho `#` com fonte e
licença), não uma dependência. Carregado uma única vez num `frozenset`. Sem rede, sem FastAPI e sem log.
Se o arquivo faltar, falha alto: a regra de senha não pode ficar desligada em silêncio.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent.parent / "dados" / "senhas-comuns.txt"


@lru_cache(maxsize=1)
def carregar() -> frozenset[str]:
    try:
        texto = ARQUIVO.read_text(encoding="utf-8")
    except OSError as e:  # sem o arquivo, recusar subir/entrar é mais seguro que aceitar qualquer senha
        raise RuntimeError("Lista de senhas comuns ausente (app/dados/senhas-comuns.txt).") from e
    return frozenset(l.strip().lower() for l in texto.splitlines() if l.strip() and not l.lstrip().startswith("#"))


def e_comum(senha: str) -> bool:
    """True se a senha está na lista (sem diferenciar maiúsculas)."""
    return isinstance(senha, str) and senha.lower() in carregar()
