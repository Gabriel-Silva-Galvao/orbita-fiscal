"""PLAN-010 F1-T4 (RF-21, DN-06): senha da equipe com 12-128 caracteres, sem e-mail nem nome, fora da lista local."""
from __future__ import annotations

import secrets
from pathlib import Path

import pytest

from app.servicos import identidade_equipe, senhas_vazadas
from app.servicos.base import ErroDeNegocio

ARQUIVO = Path(senhas_vazadas.__file__).resolve().parent.parent / "dados" / "senhas-comuns.txt"
EMAIL = "carolina.mendes@orbita.test"
NOME = "Carolina Mendes"


def _linhas_de_dados() -> list[str]:
    return [l for l in ARQUIVO.read_text(encoding="utf-8").splitlines() if not l.startswith("#")]


def _recusa(senha: str, codigo: str | None = None) -> ErroDeNegocio:
    with pytest.raises(ErroDeNegocio) as e:
        identidade_equipe.validar_senha_nova(senha, EMAIL, NOME)
    assert e.value.status == 422
    assert senha not in e.value.mensagem and senha not in str(e.value)  # nunca ecoa a senha
    if codigo:
        assert e.value.codigo == codigo
    return e.value


def test_arquivo_existe_e_tem_tamanho_razoavel():
    assert ARQUIVO.is_file()
    dados = _linhas_de_dados()
    assert 1000 <= len(dados) <= 10_000


def test_arquivo_sem_linha_em_branco_nem_repetida_e_em_minusculas():
    dados = _linhas_de_dados()
    assert all(l.strip() == l and l for l in dados), "linha em branco ou com espaço nas pontas"
    assert len(set(dados)) == len(dados), "linha repetida"
    assert all(l == l.lower() for l in dados)
    assert all(12 <= len(l) <= 128 for l in dados)


def test_cabecalho_cita_fonte_e_licenca():
    cab = "\n".join(l for l in ARQUIVO.read_text(encoding="utf-8").splitlines() if l.startswith("#"))
    assert "SecLists" in cab and "Fonte" in cab
    assert "MIT" in cab and "Licença" in cab


def test_carrega_uma_vez_num_frozenset():
    a = senhas_vazadas.carregar()
    assert isinstance(a, frozenset) and a is senhas_vazadas.carregar()
    assert "123456789012" in a


def test_e_comum_ignora_maiusculas():
    assert senhas_vazadas.e_comum("123456789012")
    assert senhas_vazadas.e_comum("Q1W2E3R4T5Y6")
    assert not senhas_vazadas.e_comum(secrets.token_urlsafe(16))
    assert not senhas_vazadas.e_comum(None)  # type: ignore[arg-type]


def test_senha_da_lista_e_recusada_na_validacao():
    _recusa("123456789012", "senha_comum")
    _recusa("Q1W2E3R4T5Y6", "senha_comum")


def test_senha_aleatoria_de_16_caracteres_e_aceita():
    identidade_equipe.validar_senha_nova(secrets.token_urlsafe(12)[:16], EMAIL, NOME)


def test_tamanho_12_a_128():
    _recusa("Abcd-1234-x", "senha_curta")  # 11
    identidade_equipe.validar_senha_nova("Xk9#mQ2$vL7!", EMAIL, NOME)  # 12
    identidade_equipe.validar_senha_nova(("Xk9#mQ2$vL7!" * 11)[:128], EMAIL, NOME)  # 128
    _recusa(("Xk9#mQ2$vL7!" * 11)[:128] + "a", "senha_longa")  # 129


@pytest.mark.parametrize("senha", [
    f"##{EMAIL}##",  # e-mail inteiro
    "##CAROLINA.MENDES##x",  # parte local, outra caixa
    "qwe-carolina mendes-qwe",  # nome inteiro
    "zzzz-CAROLINA-9876-zz",  # primeiro nome
    "zzzz-mendes-9876-zzzz",  # sobrenome
])
def test_senha_com_email_ou_nome_e_recusada(senha):
    _recusa(senha, "senha_com_dados_pessoais")


def test_nome_com_acento_e_comparado_sem_acento():
    with pytest.raises(ErroDeNegocio) as e:
        identidade_equipe.validar_senha_nova("zzzz-jose-9876-zzzz", "x@orbita.test", "José Álvares")
    assert e.value.codigo == "senha_com_dados_pessoais"
    with pytest.raises(ErroDeNegocio):
        identidade_equipe.validar_senha_nova("zzzz-JOSÉ-9876-zzzz", "x@orbita.test", "Jose Alvares")


def test_parte_local_curta_do_email_nao_recusa_senha_boa():
    # 'a1' (2 letras) está em quase toda senha; só partes locais de 4+ caracteres contam.
    identidade_equipe.validar_senha_nova("Xk9a1#mQ2$vL7!", "a1@orbita.test", "Ana Admin")


def test_arquivo_ausente_falha_alto(monkeypatch, tmp_path):
    senhas_vazadas.carregar.cache_clear()
    monkeypatch.setattr(senhas_vazadas, "ARQUIVO", tmp_path / "nao-existe.txt")
    try:
        with pytest.raises(RuntimeError):
            senhas_vazadas.e_comum("qualquer-coisa-12")
    finally:
        senhas_vazadas.carregar.cache_clear()
