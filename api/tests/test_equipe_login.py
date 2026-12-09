"""PLAN-010 F1-T4 (RF-12 a RF-15, RF-17; RNF-01 a RNF-04): login, reautenticação e logout da equipe (serviço, sem HTTP).

Relógio injetado (`agora`), equipe fictícia `a1` (admin), `f1` (financeiro) e `s1` (suporte) em `@orbita.test` (fixture
`equipe_semeada`, em conftest.py).
"""
from __future__ import annotations

import hashlib
import logging
import os
import statistics
import time
from email import message_from_bytes, policy

import pytest

from app.config import Settings
from app.servicos import identidade_equipe as ide
from app.servicos import registro, totp
from app.servicos.base import ErroDeNegocio
AGORA = 1_900_000_000.0
IP = "198.51.100.7"
APARELHO = "Firefox no Windows"


def sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


REDE_IP = "v4:198.51.100.0/24"  # rede de origem do IP padrão (198.51.100.7)


def chave_bloqueio(base: str, rede: str = REDE_IP) -> str:
    """ARES-SEC-046 (decisão do dono, 03/12/2026): o bloqueio vale por conta + área + REDE de origem (/24 IPv4, /64 IPv6). A chave
    é `sha(<base>)/sha(rede:<rede>)`; o prefixo de 64 hex é a conta+área (o `desbloquear` apaga por ele), nada em claro."""
    return sha(base) + "/" + sha("rede:" + rede)


def resultado(fn):
    """'ok' se a chamada entrou; senão (status, código). Deixa a falha ser por ASSERÇÃO nos testes de regressão."""
    try:
        fn()
    except ErroDeNegocio as e:
        return (e.status, e.codigo)
    return "ok"


def tempo(k: int) -> float:
    """Instantes em passos de TOTP diferentes (cada login com TOTP precisa de um passo novo)."""
    return AGORA + 31 * k


def chave() -> str:
    return os.environ["EQUIPE_CHAVE_TOTP"]  # a que o conftest pôs (a mesma que o fixture usa para gerar os códigos)


def texto_do_email(linha: dict) -> str:
    """Cabeçalhos e corpo já decodificados (o corpo pode vir em quoted-printable)."""
    msg = message_from_bytes(linha["mensagem"], policy=policy.default)
    return f"To: {msg['To']}\nSubject: {msg['Subject']}\n\n{msg.get_content()}"


def configurar(monkeypatch, **k) -> Settings:
    s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp=chave(), **k)
    monkeypatch.setattr(ide, "get_settings", lambda: s)
    return s


def entrar(eq, id_="a1", *, agora=AGORA, area="suporte", senha=None, codigo=None, recuperacao=None, ip=IP, email=None):
    kw = {}
    if recuperacao is None:
        kw["codigo"] = codigo if codigo is not None else eq.codigo(id_, agora)
    else:
        kw["recuperacao"] = recuperacao
    return ide.entrar(
        eq.banco, email=email or eq.email(id_), senha=senha if senha is not None else eq.senha, area=area, ip=ip,
        aparelho=APARELHO, agora=agora, **kw,
    )


def erro_de(fn) -> ErroDeNegocio:
    with pytest.raises(ErroDeNegocio) as e:
        fn()
    return e.value


def forma(e: ErroDeNegocio) -> tuple:
    return (e.status, e.codigo, e.mensagem)


def codigo_errado(eq, id_, agora) -> str:
    validos = {eq.codigo(id_, agora + d) for d in (-30, 0, 30)}
    return next(c for c in (f"{n:06d}" for n in range(111111, 999999, 111111)) if c not in validos)


def sessoes(eq) -> list[dict]:
    return eq.banco.todos("SELECT * FROM equipe_sessoes ORDER BY criada_em")


def auditoria(eq, acao=None) -> list[dict]:
    if acao:
        return eq.banco.todos("SELECT * FROM auditoria WHERE acao = ? ORDER BY id", acao)
    return eq.banco.todos("SELECT * FROM auditoria ORDER BY id")


def n_tentativas(eq, tipo=None) -> int:
    if tipo:
        return eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE tipo = ?", tipo)["n"]
    return eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas")["n"]


# --- sucesso -----------------------------------------------------------------------------------------------------------

def test_login_com_totp_cria_sessao_com_ip_aparelho_e_audita(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq)
    assert (r.equipe_id, r.papel, r.area, r.nome) == ("a1", "admin", "suporte", "Ana Admin")
    assert r.expira_em == AGORA + 8 * 3600 and r.ociosa_ate == AGORA + 30 * 60 and r.codigos_restantes is None
    [s] = sessoes(eq)
    assert s["token_hash"] == sha(r.token) and r.token not in s.values()  # só o hash vai ao banco
    assert (s["equipe_id"], s["area"], s["ip"], s["aparelho"]) == ("a1", "suporte", IP, APARELHO)
    assert s["criada_em"] == AGORA and s["ultimo_uso"] == AGORA and s["reauth_ate"] is None
    [a] = auditoria(eq, "entrou")
    assert (a["equipe_id"], a["papel"], a["ip"], a["aparelho"], a["motivo"]) == ("a1", "admin", IP, APARELHO, None)
    assert eq.email("a1") not in str(a)
    assert registro.conferir_auditoria(eq.banco) is None
    assert eq.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id='a1'")["ultimo_passo"] == int(AGORA // 30)


def test_email_e_normalizado_na_busca(equipe_semeada):
    eq = equipe_semeada
    assert entrar(eq, email="  A1@Orbita.TEST ").equipe_id == "a1"


def test_token_novo_a_cada_login(equipe_semeada):
    eq = equipe_semeada
    a, b = entrar(eq, agora=tempo(0)), entrar(eq, agora=tempo(1))
    assert a.token != b.token and len(sessoes(eq)) == 2  # várias sessões são permitidas (DN-13)


def test_auditoria_do_login_e_atomica_com_a_sessao(equipe_semeada, monkeypatch):
    eq = equipe_semeada

    def quebra(*a, **k):
        raise RuntimeError("falha simulada na auditoria")

    monkeypatch.setattr(registro, "auditar_em", quebra)
    with pytest.raises(RuntimeError):
        entrar(eq)
    assert sessoes(eq) == []  # nenhuma sessão sem auditoria
    assert eq.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id='a1'")["ultimo_passo"] == 0  # passo não queimado
    assert not eq.banco.con.in_transaction


def test_scrypt_roda_fora_de_transacao(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    visto = []
    original = ide.confere_senha

    def espia(*a, **k):
        visto.append(eq.banco.con.in_transaction)
        return original(*a, **k)

    monkeypatch.setattr(ide, "confere_senha", espia)
    entrar(eq)
    assert visto == [False]


def test_recusa_rodar_dentro_de_transacao_aberta(equipe_semeada):
    eq = equipe_semeada
    eq.banco.con.execute("BEGIN")
    try:
        with pytest.raises(RuntimeError):
            entrar(eq)
    finally:
        eq.banco.con.rollback()


def test_entrada_exige_exatamente_um_segundo_fator(equipe_semeada):
    eq = equipe_semeada
    for kw in ({}, {"codigo": "123456", "recuperacao": "AAAA-BBBB-CCCC-DDDD"}):
        e = erro_de(lambda: ide.entrar(eq.banco, email=eq.email("a1"), senha=eq.senha, area="suporte", ip=IP, aparelho=None, agora=AGORA, **kw))
        assert (e.status, e.codigo) == (422, "entrada_invalida")
    assert n_tentativas(eq) == 0
    assert erro_de(lambda: ide.entrar(eq.banco, email="a", senha="b", codigo="123456", area="outra", ip=IP, aparelho=None)).status == 422


def test_sem_chave_totp_o_login_fica_indisponivel_sem_contar_tentativa(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    s = Settings(_env_file=None, orbita_env="development", equipe_chave_totp="")  # noqa
    monkeypatch.setattr(ide, "get_settings", lambda: s)
    e = erro_de(lambda: ide.entrar(eq.banco, email=eq.email("a1"), senha=eq.senha, codigo="123456", area="suporte", ip=IP, aparelho=None, agora=AGORA))
    assert (e.status, e.codigo) == (503, "login_indisponivel") and n_tentativas(eq) == 0


# --- erro idêntico -----------------------------------------------------------------------------------------------------

def test_mesmo_erro_para_email_inexistente_senha_errada_e_codigo_errado(equipe_semeada):
    eq = equipe_semeada
    e1 = erro_de(lambda: entrar(eq, email="ninguem@orbita.test"))
    e2 = erro_de(lambda: entrar(eq, senha="Senha-errada-123456"))
    e3 = erro_de(lambda: entrar(eq, codigo=codigo_errado(eq, "a1", AGORA)))
    e4 = erro_de(lambda: entrar(eq, codigo="12ab56"))  # formato inválido
    e5 = erro_de(lambda: entrar(eq, recuperacao="AAAA-BBBB-CCCC-DDDD"))
    e6 = erro_de(lambda: entrar(eq, recuperacao="isto não é um código"))
    assert {forma(e) for e in (e1, e2, e3, e4, e5, e6)} == {(401, "credenciais_invalidas", "Não deu para entrar com esses dados. Confira e tente de novo.")}
    assert sessoes(eq) == []
    assert eq.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id='a1'")["ultimo_passo"] == 0


def test_membro_removido_ou_sem_senha_nao_entra(equipe_semeada):
    eq = equipe_semeada
    eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 's1'")
    eq.banco.executar("UPDATE equipe SET senha_hash = NULL WHERE id = 'f1'")
    for id_ in ("s1", "f1"):
        assert forma(erro_de(lambda: entrar(eq, id_))) == (401, "credenciais_invalidas", "Não deu para entrar com esses dados. Confira e tente de novo.")
    eq.banco.executar("DELETE FROM equipe_fator WHERE equipe_id = 'a1'")  # sem app cadastrado
    assert erro_de(lambda: entrar(eq, "a1", codigo="123456")).status == 401


def test_senha_certa_com_segundo_fator_errado_nao_queima_nada(equipe_semeada):
    eq = equipe_semeada
    codigo = eq.recuperacao["a1"][0]
    erro_de(lambda: entrar(eq, recuperacao=codigo, senha="Senha-errada-123456"))  # senha errada + código bom
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_recuperacao WHERE usado_em IS NULL")["n"] == 30
    assert entrar(eq, recuperacao=codigo).codigos_restantes == 9


# --- TOTP não reaproveitável -------------------------------------------------------------------------------------------

def test_totp_nao_pode_ser_reutilizado(equipe_semeada):
    eq = equipe_semeada
    codigo = eq.codigo("a1", AGORA)
    entrar(eq, codigo=codigo)
    assert erro_de(lambda: entrar(eq, codigo=codigo, agora=AGORA + 1)).status == 401  # mesmo passo
    antigo = eq.codigo("a1", AGORA - 30)
    assert erro_de(lambda: entrar(eq, codigo=antigo, agora=AGORA + 2)).status == 401  # passo anterior ao gravado
    assert entrar(eq, agora=AGORA + 30).equipe_id == "a1"  # o passo seguinte vale
    assert len(sessoes(eq)) == 2


def test_perder_a_corrida_do_passo_e_falha_como_credencial_invalida(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    monkeypatch.setattr(ide.totp, "registrar_passo", lambda con, eid, passo: False)
    assert erro_de(lambda: entrar(eq)).codigo == "credenciais_invalidas"
    assert sessoes(eq) == [] and auditoria(eq, "entrou") == []


# --- bloqueio ----------------------------------------------------------------------------------------------------------

def test_quinta_falha_bloqueia_a_conta_audita_e_avisa_os_admins(equipe_semeada):
    eq = equipe_semeada
    for i in range(4):
        assert erro_de(lambda: entrar(eq, "f1", agora=AGORA + i, senha="Senha-errada-123456")).status == 401
    assert auditoria(eq, "bloqueou_conta") == []
    erro_de(lambda: entrar(eq, "f1", agora=AGORA + 4, senha="Senha-errada-123456"))  # a 5ª
    [b] = eq.banco.todos("SELECT * FROM equipe_bloqueios")
    # ARES-SEC-046 (decisão do dono, 03/12/2026): a chave agora leva a rede de origem; o resto da asserção não mudou.
    assert b["chave_hash"] == chave_bloqueio("conta:f1:suporte") and b["ate"] == AGORA + 4 + 900 and b["avisado_em"] == AGORA + 4
    [a] = auditoria(eq, "bloqueou_conta")
    assert (a["equipe_id"], a["papel"], a["ip"], a["aparelho"], a["motivo"]) == ("f1", "financeiro", IP, APARELHO, None)
    # 6ª, com tudo certo: mesmo erro (o bloqueio não aparece) e nada de sessão
    e = erro_de(lambda: entrar(eq, "f1", agora=AGORA + 5))
    assert forma(e) == (401, "credenciais_invalidas", "Não deu para entrar com esses dados. Confira e tente de novo.")
    assert sessoes(eq) == []
    # e-mail aos Admins (a1), uma vez, sem o e-mail digitado
    fila = eq.banco.todos("SELECT * FROM emails_saida WHERE tipo = 'equipe_bloqueio'")
    assert [f["destino"] for f in fila] == ["a1@orbita.test"] and fila[0]["situacao"] == "pendente"
    corpo = texto_do_email(fila[0])
    assert "f1@orbita.test" not in corpo and "Fabio" in corpo and "15 minutos" in corpo
    assert registro.conferir_auditoria(eq.banco) is None


def test_quatro_falhas_e_um_acerto_nao_bloqueiam_e_zeram_a_contagem(equipe_semeada):
    eq = equipe_semeada
    for i in range(4):
        erro_de(lambda: entrar(eq, agora=AGORA + i, senha="Senha-errada-123456"))
    entrar(eq, agora=AGORA + 10)
    assert n_tentativas(eq, "conta") == 0 and eq.banco.todos("SELECT * FROM equipe_bloqueios") == []
    for i in range(4):  # outras 4 falhas: ainda não bloqueia (a contagem recomeçou)
        erro_de(lambda: entrar(eq, agora=AGORA + 40 + i, senha="Senha-errada-123456"))
    assert eq.banco.todos("SELECT * FROM equipe_bloqueios") == []


def test_desbloqueio_aos_15_minutos_com_relogio_injetado(equipe_semeada):
    eq = equipe_semeada
    for i in range(5):
        erro_de(lambda: entrar(eq, "s1", agora=AGORA + i, senha="Senha-errada-123456"))
    assert erro_de(lambda: entrar(eq, "s1", agora=AGORA + 4 + 899)).status == 401  # ainda bloqueada
    r = entrar(eq, "s1", agora=AGORA + 4 + 901)
    assert r.equipe_id == "s1"
    # depois do desbloqueio uma falha não bloqueia de novo na hora
    erro_de(lambda: entrar(eq, "s1", agora=AGORA + 2000, senha="Senha-errada-123456"))
    assert erro_de(lambda: entrar(eq, "s1", agora=AGORA + 2001, senha="Senha-errada-123456")).status == 401
    assert entrar(eq, "s1", agora=AGORA + 2100).equipe_id == "s1"


def test_tentativas_durante_o_bloqueio_nao_empurram_o_desbloqueio(equipe_semeada):
    eq = equipe_semeada
    for i in range(5):
        erro_de(lambda: entrar(eq, "s1", agora=AGORA + i, senha="Senha-errada-123456"))
    for i in range(10):
        erro_de(lambda: entrar(eq, "s1", agora=AGORA + 100 + i, senha="Senha-errada-123456"))
    assert n_tentativas(eq, "conta") == 0
    assert entrar(eq, "s1", agora=AGORA + 4 + 901).equipe_id == "s1"


def test_email_inexistente_tambem_e_contado_e_bloqueado_sem_aviso(equipe_semeada):
    eq = equipe_semeada
    for i in range(5):
        assert erro_de(lambda: entrar(eq, email="fantasma@orbita.test", agora=AGORA + i)).status == 401
    [b] = eq.banco.todos("SELECT * FROM equipe_bloqueios")
    # ARES-SEC-046 (decisão do dono, 03/12/2026): chave por rede (`sha(...)/sha(rede:...)`); `:299` confere 64 hex POR SEGMENTO.
    assert b["chave_hash"] == chave_bloqueio("email:fantasma@orbita.test:suporte") and b["avisado_em"] is None
    assert auditoria(eq) == [] and eq.banco.todos("SELECT * FROM emails_saida") == []
    # o e-mail digitado nunca é gravado em claro
    for t in eq.banco.todos("SELECT * FROM equipe_tentativas") + [b]:
        assert "fantasma" not in str(t)
    assert all(len(seg) == 64 for t in eq.banco.todos("SELECT chave_hash FROM equipe_tentativas") for seg in t["chave_hash"].split("/"))


def test_limite_por_ip_da_429_generico_e_nao_grava_mais(equipe_semeada):
    eq = equipe_semeada
    for i in range(20):  # e-mails diferentes: nenhuma conta chega ao limite
        assert erro_de(lambda: entrar(eq, email=f"x{i}@orbita.test")).status == 401
    e = erro_de(lambda: entrar(eq, "a1"))  # até com tudo certo
    assert (e.status, e.codigo) == (429, "muitas_tentativas")
    assert not any(ch.isdigit() for ch in e.mensagem) and "minut" not in e.mensagem.lower()  # não diz o tempo (DN-09)
    assert n_tentativas(eq, "ip") == 20 and sessoes(eq) == []
    assert entrar(eq, "a1", ip="198.51.100.99").equipe_id == "a1"  # outro IP não é afetado
    assert entrar(eq, "s1", agora=AGORA + 901).equipe_id == "s1"  # janela de 15 min passou


def test_limites_vem_da_configuracao(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, equipe_limite_conta=2, equipe_limite_ip=3, equipe_bloqueio_s=60)
    erro_de(lambda: entrar(eq, "s1", agora=AGORA, senha="Senha-errada-123456"))
    erro_de(lambda: entrar(eq, "s1", agora=AGORA + 1, senha="Senha-errada-123456"))  # a 2ª bloqueia
    [b] = eq.banco.todos("SELECT * FROM equipe_bloqueios")
    assert b["ate"] == AGORA + 1 + 60
    assert erro_de(lambda: entrar(eq, "f1", agora=AGORA + 2, senha="Senha-errada-123456")).status == 401
    assert erro_de(lambda: entrar(eq, "f1", agora=AGORA + 3)).status == 429  # 4º do IP


def test_tentativas_em_voo_nao_passam_do_limite_da_conta(equipe_semeada):
    """Reserva antes de verificar: com 5 tentativas já reservadas (ainda sem resultado) a 6ª não consegue entrar."""
    eq = equipe_semeada
    # ARES-SEC-046 (decisão do dono, 03/12/2026): a chave da conta leva a rede de origem (a do IP padrão).
    for i in range(5):
        eq.banco.executar("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?, 'conta', ?)", chave_bloqueio("conta:a1:suporte"), AGORA + i)
    assert erro_de(lambda: entrar(eq, "a1", agora=AGORA + 10)).codigo == "credenciais_invalidas"
    assert sessoes(eq) == []
    assert [b["chave_hash"] for b in eq.banco.todos("SELECT * FROM equipe_bloqueios")] == [chave_bloqueio("conta:a1:suporte")]


# --- recuperação -------------------------------------------------------------------------------------------------------

def test_codigo_de_recuperacao_vale_uma_vez(equipe_semeada):
    eq = equipe_semeada
    c = eq.recuperacao["s1"][0]
    r = entrar(eq, "s1", recuperacao=c.lower().replace("-", " "))  # formato livre
    assert r.codigos_restantes == 9 and r.equipe_id == "s1"
    assert [a["acao"] for a in auditoria(eq)] == ["entrou", "usou_recuperacao"]
    assert erro_de(lambda: entrar(eq, "s1", recuperacao=c, agora=AGORA + 1)).codigo == "credenciais_invalidas"
    assert len(sessoes(eq)) == 1
    assert entrar(eq, "s1", recuperacao=eq.recuperacao["s1"][1], agora=AGORA + 2).codigos_restantes == 8


def test_codigo_de_recuperacao_de_outra_pessoa_nao_vale(equipe_semeada):
    eq = equipe_semeada
    assert erro_de(lambda: entrar(eq, "s1", recuperacao=eq.recuperacao["a1"][0])).status == 401
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_recuperacao WHERE usado_em IS NOT NULL")["n"] == 0


def test_uso_de_recuperacao_enfileira_email_aos_admins_sem_dados_sensiveis(equipe_semeada):
    eq = equipe_semeada
    c = eq.recuperacao["s1"][0]
    entrar(eq, "s1", recuperacao=c)
    [f] = eq.banco.todos("SELECT * FROM emails_saida WHERE tipo = 'equipe_recuperacao'")
    assert f["destino"] == "a1@orbita.test"
    corpo = texto_do_email(f)
    assert "Sara" in corpo and "Restam 9" in corpo
    assert c not in corpo and c.replace("-", "") not in corpo and "s1@orbita.test" not in corpo


def test_email_so_vai_para_admin_ativo(equipe_semeada):
    eq = equipe_semeada
    eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 'a1'")
    entrar(eq, "s1", recuperacao=eq.recuperacao["s1"][0])
    assert eq.banco.todos("SELECT * FROM emails_saida") == []


# --- área admin --------------------------------------------------------------------------------------------------------

def test_area_admin_recusa_papel_que_nao_e_admin_antes_da_senha(equipe_semeada):
    eq = equipe_semeada
    for id_ in ("f1", "s1"):
        e = erro_de(lambda: entrar(eq, id_, area="admin"))
        assert (e.status, e.codigo) == (403, "papel")
    # mesmo com a senha errada o resultado é o mesmo 403, e nada foi contado nem consumido
    assert erro_de(lambda: entrar(eq, "f1", area="admin", senha="Senha-errada-123456")).codigo == "papel"
    assert n_tentativas(eq) == 0 and sessoes(eq) == []
    assert eq.banco.um("SELECT ultimo_passo FROM equipe_fator WHERE equipe_id='f1'")["ultimo_passo"] == 0
    assert entrar(eq, "a1", area="admin").area == "admin"
    assert entrar(eq, "a1", area="suporte", agora=AGORA + 31).area == "suporte"  # o Admin entra nas duas, um login em cada (D-01)


def test_area_admin_recusa_ip_fora_de_admin_ips_antes_da_senha(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, admin_ips="203.0.113.0/24, 2001:db8::/32")
    for ip in ("198.51.100.7", "?", "", None, "not-an-ip"):
        e = erro_de(lambda: entrar(eq, "a1", area="admin", ip=ip, senha="Senha-errada-123456"))
        assert (e.status, e.codigo) == (403, "ip_recusado")
    assert n_tentativas(eq) == 0  # nenhuma tentativa de senha foi contada
    assert entrar(eq, "a1", area="admin", ip="203.0.113.50").area == "admin"
    assert entrar(eq, "a1", area="admin", ip="2001:db8::5", agora=AGORA + 31).area == "admin"
    assert entrar(eq, "a1", area="admin", ip="::ffff:203.0.113.9", agora=AGORA + 62).area == "admin"  # IPv4 mapeado
    # a área do suporte não depende de ADMIN_IPS
    assert entrar(eq, "s1", area="suporte", ip="198.51.100.7").area == "suporte"


def test_admin_ips_vazio_nao_filtra_no_desenvolvimento(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, admin_ips="")
    assert entrar(eq, "a1", area="admin", ip="198.51.100.7").area == "admin"


# --- reautenticação ----------------------------------------------------------------------------------------------------

def reauth(eq, token, *, agora, id_="a1", senha=None, codigo=None, ip=IP):
    return ide.reautenticar(
        eq.banco, token=token, senha=senha if senha is not None else eq.senha,
        codigo=codigo if codigo is not None else eq.codigo(id_, agora), ip=ip, aparelho="Chrome no Windows", agora=agora,
    )


def test_reautenticar_troca_o_token_mantem_criada_em_e_grava_reauth_ate(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    novo = reauth(eq, r.token, agora=AGORA + 600)
    assert novo.token != r.token
    assert novo.criada_em == AGORA and novo.expira_em == AGORA + 8 * 3600  # não estende as 8 h
    assert novo.reauth_ate == AGORA + 600 + 300
    [s] = sessoes(eq)  # a antiga foi apagada
    assert s["token_hash"] == sha(novo.token) and s["token_hash"] != sha(r.token)
    assert (s["criada_em"], s["ultimo_uso"], s["reauth_ate"], s["area"], s["equipe_id"]) == (AGORA, AGORA + 600, AGORA + 900, "suporte", "a1")
    assert (s["ip"], s["aparelho"]) == (IP, "Chrome no Windows")
    [a] = auditoria(eq, "reautenticou")
    assert (a["equipe_id"], a["motivo"], a["ip"]) == ("a1", None, IP)
    # o token antigo já não serve para uma nova reautenticação
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 700)).codigo == "sem_sessao_equipe"


def test_reautenticar_exige_senha_e_codigo_novos(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 40, senha="Senha-errada-123456")).codigo == "credenciais_invalidas"
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 40, codigo=codigo_errado(eq, "a1", AGORA + 40))).codigo == "credenciais_invalidas"
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 5, codigo=eq.codigo("a1", AGORA))).codigo == "credenciais_invalidas"  # código do login
    [s] = sessoes(eq)
    assert s["token_hash"] == sha(r.token) and s["reauth_ate"] is None  # a sessão ficou como estava
    assert auditoria(eq, "reautenticou") == []


def test_reautenticar_com_sessao_vencida_ou_desconhecida(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    assert erro_de(lambda: reauth(eq, "token-que-nao-existe", agora=AGORA + 40)).codigo == "sem_sessao_equipe"
    assert erro_de(lambda: reauth(eq, "", agora=AGORA + 40)).codigo == "sem_sessao_equipe"
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 31 * 60)).codigo == "sem_sessao_equipe"  # 30 min ociosa
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 9 * 3600)).codigo == "sem_sessao_equipe"  # 8 h
    assert n_tentativas(eq) == 1  # só a do login


def test_reautenticar_conta_nas_mesmas_tentativas_e_bloqueia(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    for i in range(5):
        erro_de(lambda: reauth(eq, r.token, agora=AGORA + 10 + i, senha="Senha-errada-123456"))
    assert [a["acao"] for a in auditoria(eq, "bloqueou_conta")] == ["bloqueou_conta"]
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 40)).codigo == "credenciais_invalidas"  # tudo certo e bloqueada
    assert erro_de(lambda: entrar(eq, agora=AGORA + 100)).codigo == "credenciais_invalidas"


def test_reautenticar_de_membro_removido_perde_a_sessao(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 'a1'")
    assert erro_de(lambda: reauth(eq, r.token, agora=AGORA + 40)).codigo == "sem_sessao_equipe"


# --- logout ------------------------------------------------------------------------------------------------------------

def test_sair_apaga_a_sessao_e_e_idempotente(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    outra = entrar(eq, agora=tempo(1))
    assert ide.sair(eq.banco, r.token, ip=IP, aparelho=APARELHO, agora=AGORA + 100) is True
    assert [s["token_hash"] for s in sessoes(eq)] == [sha(outra.token)]  # só a própria
    [a] = auditoria(eq, "saiu")
    assert (a["equipe_id"], a["papel"], a["ip"], a["aparelho"], a["motivo"]) == ("a1", "admin", IP, APARELHO, None)
    assert ide.sair(eq.banco, r.token, ip=IP, aparelho=APARELHO) is False  # de novo: nada
    assert ide.sair(eq.banco, "desconhecido") is False and ide.sair(eq.banco, None) is False and ide.sair(eq.banco, "") is False
    assert len(auditoria(eq, "saiu")) == 1


def test_sair_com_sessao_vencida_nao_audita(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, agora=AGORA)
    assert ide.sair(eq.banco, r.token, agora=AGORA + 9 * 3600) is False
    assert auditoria(eq, "saiu") == [] and sessoes(eq) == []  # a vencida só é limpa


def test_sair_nao_toca_sessao_de_outra_area(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, area="suporte")
    assert ide.sair(eq.banco, r.token, area="admin") is False
    assert len(sessoes(eq)) == 1 and auditoria(eq, "saiu") == []
    assert ide.sair(eq.banco, r.token, area="suporte") is True


def test_sair_e_auditoria_na_mesma_transacao(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    r = entrar(eq)

    def quebra(*a, **k):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(registro, "auditar_em", quebra)
    with pytest.raises(RuntimeError):
        ide.sair(eq.banco, r.token)
    assert len(sessoes(eq)) == 1  # nada apagado sem auditoria


# --- logs e dados ------------------------------------------------------------------------------------------------------

def test_logs_nao_tem_segredo(equipe_semeada, caplog):
    eq = equipe_semeada
    caplog.set_level(logging.DEBUG)
    usados = [eq.email("a1"), eq.email("f1"), "fantasma@orbita.test", eq.senha, "Senha-errada-123456", chave(), "otpauth"]
    r = entrar(eq, "a1", agora=AGORA)
    usados += [r.token, eq.codigo("a1", AGORA)]
    c = eq.recuperacao["s1"][0]
    usados += [c, c.replace("-", "")]
    entrar(eq, "s1", recuperacao=c, agora=AGORA + 1)
    for i in range(5):
        erro_de(lambda: entrar(eq, "f1", agora=AGORA + 2 + i, senha="Senha-errada-123456"))  # bloqueio
        erro_de(lambda: entrar(eq, email="fantasma@orbita.test", agora=AGORA + 2 + i))
    novo = reauth(eq, r.token, agora=AGORA + 100)
    usados += [novo.token, eq.codigo("a1", AGORA + 100)]
    ide.sair(eq.banco, novo.token)
    for i in range(21):  # estoura o IP
        try:
            entrar(eq, email=f"y{i}@orbita.test", agora=AGORA + 200, ip="198.51.100.200")
        except ErroDeNegocio:
            pass
    texto = caplog.text + "\n".join(str(r.args) for r in caplog.records)
    assert texto  # houve log (o bloqueio e o limite por IP), então a checagem abaixo vale
    for segredo in usados:
        assert segredo not in texto, segredo
    assert "@orbita.test" not in texto


def test_nenhum_segredo_na_auditoria_nem_na_fila(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, "s1", recuperacao=eq.recuperacao["s1"][0])
    tudo = str(auditoria(eq)) + "".join(texto_do_email(f) for f in eq.banco.todos("SELECT * FROM emails_saida"))
    assert "equipe_recuperacao" in str(eq.banco.todos("SELECT tipo FROM emails_saida"))
    for segredo in (r.token, eq.senha, chave(), eq.recuperacao["s1"][0], eq.recuperacao["s1"][0].replace("-", ""), "otpauth", eq.email("s1")):
        assert segredo not in tudo, segredo


def test_entradas_com_controle_nao_quebram_a_cadeia_da_auditoria(equipe_semeada):
    eq = equipe_semeada
    entrar(eq, ip="198.51.100.7\x1f", )
    ide.sair(eq.banco, entrar(eq, agora=tempo(1)).token, ip="1.2.3.4\x1fX\n", aparelho="Fire\x1ffox" + "x" * 500)
    assert registro.conferir_auditoria(eq.banco) is None
    assert all("\x1f" not in (a["ip"] or "") + (a["aparelho"] or "") for a in auditoria(eq))
    assert max(len(a["aparelho"] or "") for a in auditoria(eq)) <= 120


def test_auditar_em_sem_motivo_mantem_o_hash(equipe_semeada):
    """D-05: motivo None grava NULL e a cadeia continua conferindo junto de linhas com motivo."""
    eq = equipe_semeada
    from app.db import transacao
    from app.servicos.base import Ator

    entrar(eq)
    registro.auditar(eq.banco, Ator("equipe", "a1", papel="admin", motivo="Conferência de teste"), "ver_ficha", "conta", "u1")
    with transacao(eq.banco) as con:
        registro.auditar_em(con, equipe_id="a1", papel="admin", acao="buscou", alvo_tipo=None, alvo_id=None, motivo=None, ip=None, aparelho=None)
    assert [a["motivo"] for a in auditoria(eq)] == [None, "Conferência de teste", None]
    assert registro.conferir_auditoria(eq.banco) is None


# --- correções da revisão de segurança (C01, C02, C10) -----------------------------------------------------------------

def test_motivo_e_obrigatorio_em_auditar_em(equipe_semeada):
    """C10: sem `motivo=` explícito (None para D-05) a chamada é um erro, para não esquecer o motivo numa escrita futura."""
    from app.db import transacao

    eq = equipe_semeada
    with pytest.raises(TypeError):
        with transacao(eq.banco) as con:
            registro.auditar_em(con, equipe_id="a1", papel="admin", acao="x", alvo_tipo=None, alvo_id=None, ip=None, aparelho=None)
    assert auditoria(eq) == []


def test_bloqueio_de_uma_area_nao_tranca_a_outra(equipe_semeada):
    """C01 / R6: errar 5 vezes pelo `suporte.` não pode trancar o Admin no `admin.` (e vice-versa)."""
    eq = equipe_semeada
    for i in range(5):
        erro_de(lambda: entrar(eq, "a1", area="suporte", agora=AGORA + i, senha="Senha-errada-123456"))
    # ARES-SEC-046 (decisão do dono, 03/12/2026): chaves por rede nas quatro asserções abaixo (mesma conta+área, mesmo IP).
    assert [b["chave_hash"] for b in eq.banco.todos("SELECT * FROM equipe_bloqueios")] == [chave_bloqueio("conta:a1:suporte")]
    assert erro_de(lambda: entrar(eq, "a1", area="suporte", agora=AGORA + 10)).codigo == "credenciais_invalidas"
    assert entrar(eq, "a1", area="admin", agora=AGORA + 11).area == "admin"  # o admin. segue livre
    # e o contrário
    for i in range(5):
        erro_de(lambda: entrar(eq, "a1", area="admin", agora=AGORA + 2000 + i, senha="Senha-errada-123456"))
    assert erro_de(lambda: entrar(eq, "a1", area="admin", agora=AGORA + 2010)).codigo == "credenciais_invalidas"
    assert chave_bloqueio("conta:a1:admin") in [b["chave_hash"] for b in eq.banco.todos("SELECT * FROM equipe_bloqueios")]
    assert entrar(eq, "a1", area="suporte", agora=AGORA + 4 + 901).area == "suporte"  # suporte. já desbloqueou, de qualquer modo


def test_bloqueio_do_admin_no_admin_nao_afeta_o_suporte(equipe_semeada):
    eq = equipe_semeada
    for i in range(5):
        erro_de(lambda: entrar(eq, "a1", area="admin", agora=AGORA + i, senha="Senha-errada-123456"))
    assert erro_de(lambda: entrar(eq, "a1", area="admin", agora=AGORA + 10)).codigo == "credenciais_invalidas"
    assert entrar(eq, "a1", area="suporte", agora=AGORA + 11).area == "suporte"


def test_email_inexistente_tambem_e_contado_por_area(equipe_semeada):
    eq = equipe_semeada
    for i in range(5):
        erro_de(lambda: entrar(eq, email="fantasma@orbita.test", area="suporte", agora=AGORA + i))
    # ARES-SEC-046 (decisão do dono, 03/12/2026): chave por rede.
    assert [b["chave_hash"] for b in eq.banco.todos("SELECT * FROM equipe_bloqueios")] == [chave_bloqueio("email:fantasma@orbita.test:suporte")]


def test_reautenticar_usa_a_area_da_sessao_para_tentativas_e_bloqueio(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, "a1", area="admin", agora=AGORA)
    for i in range(5):
        erro_de(lambda: reauth(eq, r.token, agora=AGORA + 10 + i, senha="Senha-errada-123456"))
    # ARES-SEC-046 (decisão do dono, 03/12/2026): chave por rede.
    assert [b["chave_hash"] for b in eq.banco.todos("SELECT * FROM equipe_bloqueios")] == [chave_bloqueio("conta:a1:admin")]
    assert entrar(eq, "a1", area="suporte", agora=AGORA + 40).area == "suporte"
    assert erro_de(lambda: entrar(eq, "a1", area="admin", agora=AGORA + 80)).codigo == "credenciais_invalidas"


# --- ARES-SEC-046: bloqueio por conta + área + REDE de origem (decisão do dono, 03/12/2026) -------------------------------
# Antes, `conta:<id>:<área>` não dependia de quem errava: qualquer anônimo que soubesse o e-mail de um membro o mantinha fora
# do `suporte.` (5 erros a cada 15 min). Agora: bloqueio por (conta, área, /24 IPv4 ou /64 IPv6; IPv4 mapeado = IPv4); um teto
# por conta+área somando redes (`EQUIPE_ALERTA_CONTA`, 20) só AVISA os Admins; no máximo um e-mail de bloqueio por janela.

ERRADA = "Senha-errada-123456"


def errar(eq, id_, vezes, *, ip, inicio, area="suporte"):
    """`vezes` entradas com a senha errada, uma por segundo a partir de `inicio`, todas recusadas com o 401 de sempre."""
    for i in range(vezes):
        assert forma(erro_de(lambda: entrar(eq, id_, area=area, ip=ip, agora=inicio + i, senha=ERRADA)))[:2] == (401, "credenciais_invalidas")


def fila(eq, tipo: str) -> list[dict]:
    return eq.banco.todos("SELECT * FROM emails_saida WHERE tipo = ? ORDER BY id", tipo)


def test_ares_sec_046_bloqueio_de_outra_rede_nao_tranca_o_membro(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip="203.0.113.7", inicio=AGORA)  # o anônimo, de uma rede qualquer, chuta o e-mail da Sara
    assert resultado(lambda: entrar(eq, "s1", ip="198.51.100.9", agora=AGORA + 10)) == "ok"  # a Sara, da rede dela, entra
    assert [s["equipe_id"] for s in sessoes(eq)] == ["s1"]


def test_ares_sec_046_mesma_24_continua_bloqueada_com_a_mesma_resposta(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip="203.0.113.7", inicio=AGORA)
    esperado = (401, "credenciais_invalidas", "Não deu para entrar com esses dados. Confira e tente de novo.")
    for ip in ("203.0.113.200", "203.0.113.7"):  # outro host da mesma /24 e o mesmo IP, com tudo certo
        e = erro_de(lambda: entrar(eq, "s1", ip=ip, agora=AGORA + 10))
        assert forma(e) == esperado and not any(c.isdigit() for c in e.mensagem)  # igual à senha errada; sem tempo
    assert sessoes(eq) == []


def test_ares_sec_046_ipv6_outra_64_nao_e_bloqueada_e_a_mesma_64_continua(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip="2001:db8:1:2::1", inicio=AGORA)
    assert resultado(lambda: entrar(eq, "s1", ip="2001:db8:1:3::5", agora=AGORA + 10)) == "ok"  # outra /64
    assert resultado(lambda: entrar(eq, "s1", ip="2001:db8:1:2:ffff::9", agora=AGORA + 41)) == (401, "credenciais_invalidas")  # mesma /64


def test_ares_sec_046_ipv4_mapeado_em_ipv6_conta_como_ipv4(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip="203.0.113.7", inicio=AGORA)
    assert resultado(lambda: entrar(eq, "s1", ip="::ffff:203.0.113.200", agora=AGORA + 10)) == (401, "credenciais_invalidas")
    errar(eq, "s1", 5, ip="::ffff:192.0.2.9", inicio=AGORA + 20)  # a forma mapeada tranca a mesma /24 da forma IPv4
    assert resultado(lambda: entrar(eq, "s1", ip="192.0.2.77", agora=AGORA + 40)) == (401, "credenciais_invalidas")


def test_ares_sec_046_teto_da_conta_avisa_os_admins_e_nao_bloqueia(equipe_semeada):
    eq = equipe_semeada
    for k, ip in enumerate(("203.0.113.7", "192.0.2.7", "100.64.0.7", "198.18.0.7")):  # 4 redes x 5 erros = 20 no teto
        errar(eq, "s1", 5, ip=ip, inicio=AGORA + 10 * k)
    assert len(fila(eq, "equipe_alerta")) == 1  # um aviso só, mesmo com 4 redes trancadas e 20 erros
    [alerta] = fila(eq, "equipe_alerta")
    corpo = texto_do_email(alerta)
    assert alerta["destino"] == "a1@orbita.test" and alerta["situacao"] == "pendente"
    assert "Sara" in corpo and "s1@orbita.test" not in corpo and not any(ip in corpo for ip in ("203.0.113", "192.0.2", "100.64", "198.18"))
    assert [a["equipe_id"] for a in auditoria(eq, "alertou_tentativas")] == ["s1"]
    # o teto só avisa: uma 5ª rede, com tudo certo, entra
    assert resultado(lambda: entrar(eq, "s1", ip="10.9.8.7", agora=AGORA + 100)) == "ok"
    # e a limpeza do DN-12 leva as chaves novas (nada fica para sempre)
    from app import rotinas

    rotinas.limpeza(eq.banco, AGORA + 31 * 86400)
    assert eq.banco.todos("SELECT * FROM equipe_tentativas") == [] and eq.banco.todos("SELECT * FROM equipe_bloqueios") == []


def test_ares_sec_046_teto_sozinho_nao_bloqueia_nenhuma_rede_e_avisa_uma_vez_por_janela(equipe_semeada):
    eq = equipe_semeada
    for k in range(7):  # 7 redes x 3 erros = 21: passa do teto (20) sem nenhuma rede chegar a 5
        errar(eq, "s1", 3, ip=f"203.0.{k + 1}.7", inicio=AGORA + 10 * k)
    assert len(fila(eq, "equipe_alerta")) == 1 and len(auditoria(eq, "alertou_tentativas")) == 1
    assert auditoria(eq, "bloqueou_conta") == [] and fila(eq, "equipe_bloqueio") == []
    errar(eq, "s1", 2, ip="203.0.9.7", inicio=AGORA + 100)  # mais erros na mesma janela: nenhum aviso novo
    assert len(fila(eq, "equipe_alerta")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip="203.0.1.7", agora=AGORA + 120)) == "ok"  # nem a rede que já errou 3 vezes
    for k in range(7):  # janela nova (as tentativas de cima já saíram da janela): o aviso volta
        errar(eq, "s1", 3, ip=f"203.0.{k + 30}.7", inicio=AGORA + 2000 + 10 * k)
    assert len(fila(eq, "equipe_alerta")) == 2


def test_ares_sec_046_teto_da_conta_vem_da_configuracao(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, equipe_alerta_conta=6)
    errar(eq, "s1", 3, ip="203.0.113.7", inicio=AGORA)
    assert fila(eq, "equipe_alerta") == []
    errar(eq, "s1", 3, ip="192.0.2.7", inicio=AGORA + 10)  # 6 no total, nenhuma rede com 5
    assert len(fila(eq, "equipe_alerta")) == 1


def test_ares_sec_046_um_email_de_bloqueio_por_janela_e_uma_auditoria_por_bloqueio(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip="203.0.113.7", inicio=AGORA)
    errar(eq, "s1", 5, ip="192.0.2.7", inicio=AGORA + 10)  # segunda rede trancada na mesma janela
    assert len(auditoria(eq, "bloqueou_conta")) == 2  # a auditoria é a cada bloqueio
    assert [f["destino"] for f in fila(eq, "equipe_bloqueio")] == ["a1@orbita.test"]  # e-mail, só um
    errar(eq, "s1", 5, ip="100.64.0.7", inicio=AGORA + 1000)  # janela nova (15 min depois do primeiro aviso)
    assert len(auditoria(eq, "bloqueou_conta")) == 3 and len(fila(eq, "equipe_bloqueio")) == 2
    assert registro.conferir_auditoria(eq.banco) is None


def test_ares_sec_046_reautenticar_so_tranca_a_rede_de_quem_errou(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, "a1", agora=AGORA)
    for i in range(5):  # quem tem o token (outra rede) erra a senha
        erro_de(lambda: reauth(eq, r.token, agora=AGORA + 10 + i, senha=ERRADA, ip="203.0.113.7"))
    assert resultado(lambda: reauth(eq, r.token, agora=AGORA + 40)) == "ok"  # a pessoa, da rede dela, reautentica


def test_ares_sec_046_admin_ips_nao_isenta_do_bloqueio(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, admin_ips="203.0.113.0/24")
    errar(eq, "a1", 5, ip="203.0.113.7", inicio=AGORA, area="admin")
    assert resultado(lambda: entrar(eq, "a1", area="admin", ip="203.0.113.50", agora=AGORA + 10)) == (401, "credenciais_invalidas")


def test_ares_sec_046_chaves_sem_email_nem_ip_em_claro(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip="203.0.113.7", inicio=AGORA)
    errar(eq, "s1", 1, ip="2001:db8:1:2::1", inicio=AGORA + 10)
    [b] = eq.banco.todos("SELECT * FROM equipe_bloqueios")
    assert b["chave_hash"].count("/") == 1  # `sha(conta:<id>:<área>)/sha(rede:<rede>)`
    for linha in eq.banco.todos("SELECT chave_hash FROM equipe_tentativas") + [b]:
        assert all(len(seg) == 64 and set(seg) <= set("0123456789abcdef") for seg in linha["chave_hash"].split("/"))
        assert not any(x in str(linha) for x in ("s1@", "orbita.test", "203.0.113", "2001:db8"))


# --- ARES-SEC-047: orçamento de chutes do segundo fator, por conta + área, somando TODAS as redes (ciclo 2, 04/12/2026) ----------
# Depois da SEC-046, quem SABE a senha de um membro tinha 5 chutes de TOTP por /24 ou /64 por janela (5 x N redes). Agora, por
# conta+área e somando as redes, só conta a tentativa com a senha CERTA e o segundo fator RECUSADO (TOTP errado ou fora de
# formato, código de recuperação errado ou fora de formato, passo repetido ou corrida perdida). Ao chegar a `equipe_limite_fator`
# (10) a conta+área é trancada em todas as redes por `equipe_bloqueio_s`, com o mesmo 401. Senha errada e e-mail inexistente
# NUNCA contam (o anônimo continua sem trancar ninguém: SEC-046). Um acerto não zera o contador. Chave: `sha(conta:<id>:<área>)
# / sha("fator")`, `tipo='conta'`, sem migração. Os testes calculam a chave sozinhos (nenhum símbolo novo é importado).

def ip_da_rede(k: int) -> str:
    """Um IP de uma /24 diferente para cada `k` (1..250): cada chamada vem de uma rede nova."""
    return f"203.0.{k}.7"


def rede_de(ip: str) -> str:
    return "v4:" + ip.rsplit(".", 1)[0] + ".0/24"


def chave_fator(base: str) -> str:
    return sha(base) + "/" + sha("fator")


def n_fator(eq, base: str) -> int:
    return eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'", chave_fator(base))["n"]


def bloqueios_do_fator(eq, base: str) -> list[dict]:
    return eq.banco.todos("SELECT * FROM equipe_bloqueios WHERE chave_hash = ?", chave_fator(base))


def linhas_do_fator(eq) -> int:
    """Quantas linhas de contador ou de bloqueio de QUALQUER conta têm a chave do fator (sufixo `/sha("fator")`)."""
    sufixo = "%/" + sha("fator")
    return (eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash LIKE ?", sufixo)["n"]
            + eq.banco.um("SELECT COUNT(*) AS n FROM equipe_bloqueios WHERE chave_hash LIKE ?", sufixo)["n"])


def forma_ou_ok(fn):
    """'ok' se a chamada entrou; senão a `forma` do erro. Mantém a falha dos vermelhos por ASSERÇÃO (nunca `DID NOT RAISE`)."""
    try:
        fn()
    except ErroDeNegocio as e:
        return forma(e)
    return "ok"


def errar_fator(eq, id_, ips, *, inicio, area="suporte", como="totp"):
    """Uma entrada por IP de `ips` (um segundo entre elas) com a senha CERTA e o segundo fator RECUSADO, todas com o 401 de sempre.
    `como`: `totp` (errado), `totp_malformado`, `recuperacao_errada`, `recuperacao_malformada`."""
    for i, ip in enumerate(ips):
        t = inicio + i
        if como == "totp":
            kw = {"codigo": codigo_errado(eq, id_, t)}
        elif como == "totp_malformado":
            kw = {"codigo": "12ab56"}
        elif como == "recuperacao_errada":
            kw = {"recuperacao": "AAAA-BBBB-CCCC-DDDD"}
        else:
            kw = {"recuperacao": "isto não é um código"}
        assert resultado(lambda: entrar(eq, id_, area=area, ip=ip, agora=t, **kw)) == (401, "credenciais_invalidas"), (i, ip)


def dez_redes(primeira: int = 1) -> list[str]:
    return [ip_da_rede(k) for k in range(primeira, primeira + 10)]


def test_ares_sec_047_n_redes_com_senha_certa_e_codigo_errado_param_no_limite(equipe_semeada):
    eq = equipe_semeada
    errar_fator(eq, "s1", dez_redes()[:9], inicio=AGORA)
    assert bloqueios_do_fator(eq, "conta:s1:suporte") == [] and n_fator(eq, "conta:s1:suporte") == 9  # a 9ª ainda não tranca
    errar_fator(eq, "s1", [ip_da_rede(10)], inicio=AGORA + 9)  # a 10ª tranca
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    # a 11ª rede, com senha E código certos: o mesmo 401 (antes: entrava, e cada rede nova valia 5 chutes)
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 20)) == (401, "credenciais_invalidas")
    assert sessoes(eq) == []
    bs = bloqueios_do_fator(eq, "conta:s1:suporte")
    assert len(bs) == 1 and bs[0]["ate"] == AGORA + 9 + 900 and bs[0]["avisado_em"] is None  # fora da deduplicação do e-mail por rede
    assert n_fator(eq, "conta:s1:suporte") == 0  # o contador zera ao trancar


def test_ares_sec_047_tres_redes_com_quatro_erros_cada_a_decima_tranca(equipe_semeada):
    eq = equipe_semeada
    ips = [ip_da_rede(1)] * 4 + [ip_da_rede(2)] * 4 + [ip_da_rede(3)] * 2  # nenhuma rede chega ao limite de 5
    errar_fator(eq, "s1", ips[:9], inicio=AGORA)
    assert bloqueios_do_fator(eq, "conta:s1:suporte") == []
    assert eq.banco.todos("SELECT * FROM equipe_bloqueios") == []
    errar_fator(eq, "s1", ips[9:], inicio=AGORA + 9)
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(4), agora=AGORA + 20)) == (401, "credenciais_invalidas")
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(1), agora=AGORA + 21)) == (401, "credenciais_invalidas")  # nem a rede que errou 4x
    assert sessoes(eq) == []


def test_ares_sec_047_codigo_de_recuperacao_errado_conta(equipe_semeada):
    eq = equipe_semeada
    redes = dez_redes()
    errar_fator(eq, "s1", redes[:5], inicio=AGORA, como="recuperacao_errada")  # formato certo, código que não existe
    errar_fator(eq, "s1", redes[5:], inicio=AGORA + 5, como="recuperacao_malformada")  # fora de formato
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 20)) == (401, "credenciais_invalidas")  # TOTP certo
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(12), agora=AGORA + 21, recuperacao=eq.recuperacao["s1"][0])) == (401, "credenciais_invalidas")
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_recuperacao WHERE equipe_id='s1' AND usado_em IS NULL")["n"] == 10


def test_ares_sec_047_totp_fora_de_formato_conta(equipe_semeada):
    eq = equipe_semeada
    errar_fator(eq, "s1", dez_redes(), inicio=AGORA, como="totp_malformado")
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 20)) == (401, "credenciais_invalidas")


def test_ares_sec_047_passo_repetido_conta(equipe_semeada):
    eq = equipe_semeada
    antigo = eq.codigo("s1", AGORA)
    entrar(eq, "s1", agora=AGORA, codigo=antigo)  # consome o passo
    for i, ip in enumerate(dez_redes()):  # o mesmo código de novo, de 10 redes: senha certa, passo já gasto
        assert resultado(lambda: entrar(eq, "s1", ip=ip, agora=AGORA + 1 + i % 5, codigo=antigo)) == (401, "credenciais_invalidas")
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 60)) == (401, "credenciais_invalidas")  # passo novo, certo


def test_ares_sec_047_corrida_perdida_pelo_passo_conta(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    with monkeypatch.context() as m:
        m.setattr(ide.totp, "registrar_passo", lambda con, eid, passo: False)  # outro processo gastou o passo antes
        for i, ip in enumerate(dez_redes()):
            assert resultado(lambda: entrar(eq, "s1", ip=ip, agora=AGORA + i)) == (401, "credenciais_invalidas")
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 20)) == (401, "credenciais_invalidas")


def test_ares_sec_047_reautenticar_com_codigo_errado_conta_na_area_da_sessao(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, "a1", area="admin", agora=AGORA)
    for i, ip in enumerate(dez_redes()):  # quem tem o token E a senha, de 10 redes, chutando o código
        t = AGORA + 10 + i
        assert resultado(lambda: reauth(eq, r.token, agora=t, ip=ip, codigo=codigo_errado(eq, "a1", t))) == (401, "credenciais_invalidas")
    assert len(bloqueios_do_fator(eq, "conta:a1:admin")) == 1  # a área da SESSÃO, nunca a do chamador
    assert bloqueios_do_fator(eq, "conta:a1:suporte") == []
    assert resultado(lambda: reauth(eq, r.token, agora=AGORA + 100, ip=ip_da_rede(11))) == (401, "credenciais_invalidas")  # tudo certo
    assert resultado(lambda: entrar(eq, "a1", area="admin", ip=ip_da_rede(12), agora=AGORA + 120)) == (401, "credenciais_invalidas")
    assert resultado(lambda: entrar(eq, "a1", area="suporte", ip=ip_da_rede(13), agora=AGORA + 140)) == "ok"  # a outra área segue livre


def test_ares_sec_047_acerto_antes_do_limite_nao_zera_o_contador_nem_toca_o_resto(equipe_semeada):
    eq = equipe_semeada
    errar_fator(eq, "f1", [ip_da_rede(40)] * 2, inicio=AGORA)  # outro membro
    errar_fator(eq, "a1", [ip_da_rede(41)] * 2, inicio=AGORA + 5, area="admin")  # outra área do mesmo membro
    redes = [ip_da_rede(k) for k in range(1, 10)]
    errar_fator(eq, "a1", redes, inicio=AGORA + 10)  # 9 no suporte
    assert n_fator(eq, "conta:a1:suporte") == 9
    outros = (n_fator(eq, "conta:f1:suporte"), n_fator(eq, "conta:a1:admin"))
    assert outros == (2, 2)
    teto = sha("conta:a1:suporte")

    def n_teto() -> int:
        return eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'ip'", teto)["n"]

    assert n_teto() == 9
    # acerto na rede da 1ª tentativa (que já tinha uma linha da rede): a linha da rede e a reserva do teto somem, o resto fica
    assert resultado(lambda: entrar(eq, "a1", ip=redes[0], agora=AGORA + 100)) == "ok"
    assert n_fator(eq, "conta:a1:suporte") == 9  # o acerto NÃO devolve chutes
    assert eq.banco.um("SELECT COUNT(*) AS n FROM equipe_tentativas WHERE chave_hash = ? AND tipo = 'conta'",
                       chave_bloqueio("conta:a1:suporte", rede_de(redes[0])))["n"] == 0
    assert n_teto() == 9
    assert (n_fator(eq, "conta:f1:suporte"), n_fator(eq, "conta:a1:admin")) == outros
    errar_fator(eq, "a1", [ip_da_rede(10)], inicio=AGORA + 200)  # a 10ª do suporte
    assert resultado(lambda: entrar(eq, "a1", ip=ip_da_rede(11), agora=AGORA + 300)) == (401, "credenciais_invalidas")


def test_ares_sec_047_bloqueio_audita_e_avisa_uma_vez_por_janela(equipe_semeada):
    eq = equipe_semeada
    errar_fator(eq, "s1", dez_redes(), inicio=AGORA)
    errar_fator(eq, "s1", dez_redes(11), inicio=AGORA + 20)  # mais erros DURANTE o bloqueio: nada novo
    auds = auditoria(eq, "bloqueou_conta_fator")
    assert len(auds) == 1
    a = auds[0]
    assert (a["equipe_id"], a["papel"], a["alvo_tipo"], a["alvo_id"], a["motivo"]) == ("s1", "suporte", "area", "suporte", None)
    msgs = fila(eq, "equipe_bloqueio_fator")
    assert [f["destino"] for f in msgs] == ["a1@orbita.test"]  # só os Admins (nem o próprio membro)
    assert msgs[0]["situacao"] == "pendente"
    texto = texto_do_email(msgs[0])
    cabecalho, _, corpo = texto.partition("\n\n")
    assert "Sara" in corpo and "suporte" in corpo
    assert "s1@orbita.test" not in texto and "203.0." not in texto and "AAAA" not in texto  # nem e-mail digitado, nem IP, nem código
    assert not any(c.isdigit() for c in corpo + cabecalho.split("Subject:", 1)[1])  # nem tempo, nem número
    assert "troca de senha" not in corpo.lower() and "trocar a senha" not in corpo.lower()  # nenhuma ação que não existe
    assert "senha" in corpo.lower() and "código" in corpo.lower()  # diz que a senha certa foi usada com código errado
    assert n_fator(eq, "conta:s1:suporte") == 0  # nenhuma linha nova no contador durante o bloqueio
    assert auditoria(eq, "bloqueou_conta") == [] and fila(eq, "equipe_bloqueio") == []  # nenhuma rede chegou a 5
    assert registro.conferir_auditoria(eq.banco) is None
    # janela nova (o bloqueio venceu): um novo bloqueio, uma nova auditoria e um novo e-mail
    errar_fator(eq, "s1", dez_redes(31), inicio=AGORA + 2000)
    assert len(auditoria(eq, "bloqueou_conta_fator")) == 2 and len(fila(eq, "equipe_bloqueio_fator")) == 2


def test_ares_sec_047_bloqueio_vence_em_equipe_bloqueio_s(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, equipe_bloqueio_s=300)
    errar_fator(eq, "s1", dez_redes(), inicio=AGORA)  # a 10ª, em AGORA + 9
    bs = bloqueios_do_fator(eq, "conta:s1:suporte")
    assert len(bs) == 1 and bs[0]["ate"] == AGORA + 9 + 300
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 9 + 299)) == (401, "credenciais_invalidas")
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(12), agora=AGORA + 9 + 301)) == "ok"


def test_ares_sec_047_so_tranca_a_area_e_a_conta_dos_erros(equipe_semeada):
    eq = equipe_semeada
    errar_fator(eq, "a1", dez_redes(), inicio=AGORA)
    assert resultado(lambda: entrar(eq, "a1", area="suporte", ip=ip_da_rede(11), agora=AGORA + 20)) == (401, "credenciais_invalidas")
    assert resultado(lambda: entrar(eq, "a1", area="admin", ip=ip_da_rede(12), agora=AGORA + 21)) == "ok"  # a outra área
    assert resultado(lambda: entrar(eq, "f1", ip=ip_da_rede(13), agora=AGORA + 22)) == "ok"  # outro membro
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(14), agora=AGORA + 23)) == "ok"


def test_ares_sec_047_limite_vem_da_configuracao(equipe_semeada, monkeypatch):
    eq = equipe_semeada
    configurar(monkeypatch, equipe_limite_fator=3)
    errar_fator(eq, "s1", dez_redes()[:2], inicio=AGORA)
    assert bloqueios_do_fator(eq, "conta:s1:suporte") == [] and n_fator(eq, "conta:s1:suporte") == 2
    errar_fator(eq, "s1", [ip_da_rede(3)], inicio=AGORA + 2)
    assert len(bloqueios_do_fator(eq, "conta:s1:suporte")) == 1
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(4), agora=AGORA + 10)) == (401, "credenciais_invalidas")


def test_ares_sec_047_mesmo_401_em_todos_os_casos(equipe_semeada):
    eq = equipe_semeada
    errar_fator(eq, "s1", dez_redes(), inicio=AGORA)  # o fator de s1 está trancado
    errar(eq, "f1", 5, ip=ip_da_rede(20), inicio=AGORA + 20)  # a rede 20 está trancada para f1
    casos = [
        forma_ou_ok(lambda: entrar(eq, "s1", ip=ip_da_rede(11), agora=AGORA + 40, senha=ERRADA)),  # senha errada
        forma_ou_ok(lambda: entrar(eq, "s1", ip=ip_da_rede(12), agora=AGORA + 41, codigo=codigo_errado(eq, "s1", AGORA + 41))),  # código errado
        forma_ou_ok(lambda: entrar(eq, "s1", ip=ip_da_rede(13), agora=AGORA + 42)),  # código certo, fator trancado
        forma_ou_ok(lambda: entrar(eq, email="fantasma@orbita.test", ip=ip_da_rede(14), agora=AGORA + 43)),  # e-mail inexistente
        forma_ou_ok(lambda: entrar(eq, "f1", ip=ip_da_rede(20), agora=AGORA + 44)),  # tudo certo, rede trancada
    ]
    assert set(casos) == {(401, "credenciais_invalidas", "Não deu para entrar com esses dados. Confira e tente de novo.")}, casos


# Guardas (verdes antes e depois): o anônimo continua sem poder trancar ninguém (SEC-046) e o resto do desenho não muda.

def test_ares_sec_047_senha_errada_de_n_redes_nunca_toca_o_contador(equipe_semeada):
    eq = equipe_semeada
    for k in range(1, 31):  # 30 redes, a senha ERRADA, com código certo ou errado
        t = AGORA + k
        kw = {} if k % 2 else {"codigo": codigo_errado(eq, "s1", t)}
        assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(k), agora=t, senha=ERRADA, **kw)) == (401, "credenciais_invalidas")
    assert linhas_do_fator(eq) == 0 and auditoria(eq, "bloqueou_conta_fator") == [] and fila(eq, "equipe_bloqueio_fator") == []
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(31), agora=AGORA + 100)) == "ok"  # rede nova entra


def test_ares_sec_047_email_inexistente_nunca_conta(equipe_semeada):
    eq = equipe_semeada
    for k in range(1, 31):
        assert resultado(lambda: entrar(eq, email="fantasma@orbita.test", ip=ip_da_rede(k), agora=AGORA + k)) == (401, "credenciais_invalidas")
    assert linhas_do_fator(eq) == 0
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(31), agora=AGORA + 100)) == "ok"


def test_ares_sec_047_reautenticar_com_senha_errada_nao_toca_o_contador(equipe_semeada):
    eq = equipe_semeada
    r = entrar(eq, "a1", area="admin", agora=AGORA)
    for i, ip in enumerate(dez_redes()):
        assert resultado(lambda: reauth(eq, r.token, agora=AGORA + 10 + i, ip=ip, senha=ERRADA)) == (401, "credenciais_invalidas")
    assert linhas_do_fator(eq) == 0
    assert resultado(lambda: reauth(eq, r.token, agora=AGORA + 100, ip=ip_da_rede(11))) == "ok"


def test_ares_sec_047_codigo_certo_de_rede_ja_trancada_nao_conta(equipe_semeada):
    eq = equipe_semeada
    errar(eq, "s1", 5, ip=ip_da_rede(1), inicio=AGORA)  # a rede 1 fica trancada por senha errada (SEC-046)
    for i in range(12):  # senha E código certos, vindos da rede trancada: recusados, mas não são "segundo fator recusado"
        assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(1), agora=AGORA + 10 + 31 * i)) == (401, "credenciais_invalidas")
    assert linhas_do_fator(eq) == 0
    assert resultado(lambda: entrar(eq, "s1", ip=ip_da_rede(2), agora=AGORA + 1000)) == "ok"


def test_login_nao_tropeca_em_transacao_de_outra_thread_no_mesmo_banco(equipe_semeada):
    """C02: a checagem 'não estou dentro de transação' é feita sob a trava do banco. Outra thread segurando uma transação
    faz o login ESPERAR; nunca levanta RuntimeError."""
    import threading

    from app.db import transacao

    eq = equipe_semeada
    codigo = eq.codigo("a1", AGORA)  # calculado antes: o helper `entrar` leria o banco (e esperaria a trava) por conta própria
    aberta, soltar, resultado = threading.Event(), threading.Event(), {}

    def segura():
        with transacao(eq.banco):
            aberta.set()
            soltar.wait(10)

    def loga():
        try:
            resultado["r"] = ide.entrar(eq.banco, email=eq.email("a1"), senha=eq.senha, codigo=codigo, area="suporte", ip=IP,
                                        aparelho=APARELHO, agora=AGORA)
        except BaseException as e:  # noqa: BLE001
            resultado["e"] = e

    a = threading.Thread(target=segura)
    a.start()
    assert aberta.wait(5)
    b = threading.Thread(target=loga)
    b.start()
    time.sleep(0.5)
    assert b.is_alive() and not resultado  # esperando a trava
    soltar.set()
    a.join(10)
    b.join(20)
    assert "e" not in resultado, repr(resultado.get("e"))
    assert resultado["r"].equipe_id == "a1"


# --- retenção (rotinas.limpeza, DN-12) ---------------------------------------------------------------------------------

def test_limpeza_apaga_tentativas_antigas_e_bloqueios_vencidos(equipe_semeada, monkeypatch):
    from app import rotinas

    eq = equipe_semeada
    dia = 86400
    for chave, tipo, quando in (("a", "conta", AGORA - 31 * dia), ("b", "ip", AGORA - 40 * dia), ("c", "conta", AGORA - 29 * dia),
                                ("d", "ip", AGORA - 60)):
        eq.banco.executar("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES (?,?,?)", chave, tipo, quando)
    for chave, ate in (("vencido1", AGORA - 1), ("vencido2", AGORA - 90 * dia), ("ativo", AGORA + 600)):
        eq.banco.executar("INSERT INTO equipe_bloqueios (chave_hash, ate, avisado_em) VALUES (?,?,NULL)", chave, ate)
    feito = rotinas.limpeza(eq.banco, AGORA)
    assert feito["equipe_login"] == {"tentativas": 2, "bloqueios": 2}
    assert [t["chave_hash"] for t in eq.banco.todos("SELECT chave_hash FROM equipe_tentativas ORDER BY chave_hash")] == ["c", "d"]
    assert [b["chave_hash"] for b in eq.banco.todos("SELECT chave_hash FROM equipe_bloqueios")] == ["ativo"]
    # repetir não apaga mais nada (idempotente)
    assert rotinas.limpeza(eq.banco, AGORA)["equipe_login"] == {"tentativas": 0, "bloqueios": 0}


def test_retencao_das_tentativas_e_configuravel(equipe_semeada, monkeypatch):
    from app import rotinas

    eq = equipe_semeada
    monkeypatch.setattr(rotinas, "get_settings", lambda: Settings(_env_file=None, equipe_retencao_tentativas_dias=2))
    eq.banco.executar("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES ('velha','ip',?)", AGORA - 3 * 86400)
    eq.banco.executar("INSERT INTO equipe_tentativas (chave_hash, tipo, quando) VALUES ('nova','ip',?)", AGORA - 1 * 86400)
    assert rotinas.limpar_login_equipe(eq.banco, AGORA)["tentativas"] == 1


# --- tempo -------------------------------------------------------------------------------------------------------------

@pytest.mark.desempenho
def test_tempo_parecido_para_email_inexistente_e_senha_errada(equipe_semeada):
    """Não bloqueante (marca `desempenho`): o scrypt roda nos dois casos. Compara medianas com folga grande."""
    eq = equipe_semeada

    def mede(fn) -> float:
        t = time.perf_counter()
        erro_de(fn)
        return time.perf_counter() - t

    entrar_ok = lambda i: entrar(eq, "a1", agora=AGORA + i, senha="Senha-errada-123456")  # noqa: E731
    desconhecido = [mede(lambda i=i: entrar(eq, email=f"nao{i}@orbita.test", agora=AGORA + i)) for i in range(4)]
    errada = [mede(lambda i=i: entrar_ok(i)) for i in range(4)]
    a, b = statistics.median(desconhecido), statistics.median(errada)
    assert 0.33 < a / b < 3.0, (a, b)


# --- ARES-SEC-048: a fase 3 de todo 401 faz o MESMO trabalho (ciclo 3, 04/12/2026) -------------------------------------------
# Antes, a fase 3 da "senha certa + segundo fator recusado" gravava uma linha (COMMIT com escrita, ~1,6 ms) e a da senha errada, a
# do e-mail inexistente, a da rede trancada e a do fator trancado não gravavam nada (~45 us): o tempo separava a senha certa da
# errada (CWE-208). Agora, abaixo dos limites, toda falha muda EXATAMENTE 1 linha na fase 3 (a linha provisória da fase 1,
# convertida ou apagada). Os testes só usam símbolos que já existiam: `ide.transacao`, `ide._verificar_credenciais` e
# `rotinas.limpar_login_equipe`. A medida é `con.total_changes` por transação (o mesmo instrumento do V1c).

def medir_fases(eq, monkeypatch, fn):
    """Roda `fn` com `ide.transacao` trocada por um invólucro que guarda, a cada transação confirmada, quantas linhas ela mudou
    (`con.total_changes` depois menos antes). Devolve `(linhas_mudadas_por_fase, resultado(fn))`: a fase 1 é o item 0, a fase 3 o
    último."""
    from contextlib import contextmanager

    original = ide.transacao
    fases: list[int] = []

    @contextmanager
    def espia(banco):
        antes = banco.con.total_changes
        with original(banco) as con:
            yield con
        fases.append(banco.con.total_changes - antes)

    with monkeypatch.context() as m:
        m.setattr(ide, "transacao", espia)
        res = resultado(fn)
    return fases, res


def depois_da_fase_2(monkeypatch, acao):
    """Roda `acao()` logo depois do scrypt e do TOTP (fase 2), antes da fase 3: o 'entre a fase 1 e a 3' dos testes."""
    original = ide._verificar_credenciais

    def envolto(*a, **k):
        r = original(*a, **k)
        acao()
        return r

    monkeypatch.setattr(ide, "_verificar_credenciais", envolto)


def linhas_fora_do_desenho(eq, ips) -> list[dict]:
    """Linhas de `equipe_tentativas` que não são de IP, de rede (`.../sha(rede:..)`), do teto (64 hex da conta+área) nem do fator
    (`.../sha("fator")`): sobra aqui qualquer linha provisória que ninguém fechou."""
    conhecidas = {sha("ip:" + ip) for ip in ips} | {sha(f"conta:{i}:{a}") for i in ("a1", "f1", "s1") for a in ("suporte", "admin")}
    return [t for t in eq.banco.todos("SELECT * FROM equipe_tentativas") if "/" not in t["chave_hash"] and t["chave_hash"] not in conhecidas]


CASOS_ENTRAR_401 = [
    "email_inexistente",
    "senha_errada_codigo_certo",
    "senha_errada_codigo_errado",
    "totp_errado",
    "totp_fora_de_formato",
    "passo_repetido",
    "recuperacao_errada",
    "recuperacao_fora_de_formato",
    "corrida_perdida",
    "rede_trancada_senha_errada",
    "rede_trancada_codigo_certo",
    "rede_trancada_codigo_errado",
    "fator_trancado_senha_errada",
    "fator_trancado_codigo_certo",
    "fator_trancado_codigo_errado",
    "email_inexistente_rede_trancada",
    "membro_removido_antes_da_fase_1",
    "membro_removido_entre_as_fases",
]


def preparar_entrar(eq, monkeypatch, caso):
    """Prepara o estado do caso (ANTES de ligar o espião) e devolve a chamada que será medida."""
    t = AGORA + 100
    if caso == "email_inexistente":
        return lambda: entrar(eq, email="fantasma@orbita.test", agora=t)
    if caso == "senha_errada_codigo_certo":
        return lambda: entrar(eq, "s1", agora=t, senha=ERRADA)
    if caso == "senha_errada_codigo_errado":
        return lambda: entrar(eq, "s1", agora=t, senha=ERRADA, codigo=codigo_errado(eq, "s1", t))
    if caso == "totp_errado":
        return lambda: entrar(eq, "s1", agora=t, codigo=codigo_errado(eq, "s1", t))
    if caso == "totp_fora_de_formato":
        return lambda: entrar(eq, "s1", agora=t, codigo="12ab56")
    if caso == "passo_repetido":
        usado = eq.codigo("s1", AGORA)
        entrar(eq, "s1", agora=AGORA, codigo=usado)  # gasta o passo
        return lambda: entrar(eq, "s1", agora=AGORA + 1, codigo=usado)
    if caso == "recuperacao_errada":
        return lambda: entrar(eq, "s1", agora=t, recuperacao="AAAA-BBBB-CCCC-DDDD")
    if caso == "recuperacao_fora_de_formato":
        return lambda: entrar(eq, "s1", agora=t, recuperacao="isto não é um código")
    if caso == "corrida_perdida":
        monkeypatch.setattr(ide.totp, "registrar_passo", lambda con, eid, passo: False)  # outro processo gastou o passo antes
        return lambda: entrar(eq, "s1", agora=t)
    if caso.startswith("rede_trancada_"):
        errar(eq, "s1", 5, ip=IP, inicio=AGORA)  # a rede de IP fica trancada (5 senhas erradas)
        if caso.endswith("senha_errada"):
            return lambda: entrar(eq, "s1", agora=AGORA + 10, senha=ERRADA)
        if caso.endswith("codigo_certo"):
            return lambda: entrar(eq, "s1", agora=AGORA + 10)
        return lambda: entrar(eq, "s1", agora=AGORA + 10, codigo=codigo_errado(eq, "s1", AGORA + 10))
    if caso.startswith("fator_trancado_"):
        errar_fator(eq, "s1", dez_redes(), inicio=AGORA)  # 10 chutes de 10 redes: o fator da conta+área fica trancado
        ip, u = ip_da_rede(11), AGORA + 20
        if caso.endswith("senha_errada"):
            return lambda: entrar(eq, "s1", ip=ip, agora=u, senha=ERRADA)
        if caso.endswith("codigo_certo"):
            return lambda: entrar(eq, "s1", ip=ip, agora=u)
        return lambda: entrar(eq, "s1", ip=ip, agora=u, codigo=codigo_errado(eq, "s1", u))
    if caso == "email_inexistente_rede_trancada":
        for i in range(5):
            assert resultado(lambda: entrar(eq, email="fantasma@orbita.test", agora=AGORA + i)) == (401, "credenciais_invalidas")
        return lambda: entrar(eq, email="fantasma@orbita.test", agora=AGORA + 10)
    if caso == "membro_removido_antes_da_fase_1":
        eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 's1'")
        return lambda: entrar(eq, "s1", agora=t)
    assert caso == "membro_removido_entre_as_fases", caso
    depois_da_fase_2(monkeypatch, lambda: eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 's1'"))
    return lambda: entrar(eq, "s1", agora=t)


@pytest.mark.parametrize("caso", CASOS_ENTRAR_401)
def test_ares_sec_048_fase_3_de_todo_401_muda_uma_linha(equipe_semeada, monkeypatch, caso):
    eq = equipe_semeada
    fn = preparar_entrar(eq, monkeypatch, caso)
    fases, res = medir_fases(eq, monkeypatch, fn)
    assert res == (401, "credenciais_invalidas"), res  # a resposta é a de sempre
    assert len(fases) == 2, fases  # fase 1 (reserva) e fase 3 (finalização)
    assert fases[1] == 1, (caso, fases)  # mesma escrita, mesmo COMMIT com escrita, em toda falha


CASOS_REAUTENTICAR_401 = [
    ("senha_errada", "credenciais_invalidas"),
    ("totp_errado", "credenciais_invalidas"),
    ("totp_fora_de_formato", "credenciais_invalidas"),
    ("passo_repetido", "credenciais_invalidas"),
    ("corrida_perdida", "credenciais_invalidas"),
    ("rede_trancada_codigo_certo", "credenciais_invalidas"),
    ("rede_trancada_codigo_errado", "credenciais_invalidas"),
    ("fator_trancado", "credenciais_invalidas"),
    ("sessao_morta_entre_as_fases", "sem_sessao_equipe"),
    ("membro_removido_entre_as_fases", "sem_sessao_equipe"),
]


def preparar_reautenticar(eq, monkeypatch, caso):
    r = entrar(eq, "a1", agora=AGORA)
    t = AGORA + 40
    if caso == "senha_errada":
        return lambda: reauth(eq, r.token, agora=t, senha=ERRADA)
    if caso == "totp_errado":
        return lambda: reauth(eq, r.token, agora=t, codigo=codigo_errado(eq, "a1", t))
    if caso == "totp_fora_de_formato":
        return lambda: reauth(eq, r.token, agora=t, codigo="12ab56")
    if caso == "passo_repetido":
        return lambda: reauth(eq, r.token, agora=AGORA + 5, codigo=eq.codigo("a1", AGORA))  # o código do login
    if caso == "corrida_perdida":
        monkeypatch.setattr(ide.totp, "registrar_passo", lambda con, eid, passo: False)
        return lambda: reauth(eq, r.token, agora=t)
    if caso.startswith("rede_trancada_"):
        for i in range(5):  # a rede de IP fica trancada por 5 senhas erradas na reautenticação
            assert resultado(lambda: reauth(eq, r.token, agora=AGORA + 10 + i, senha=ERRADA)) == (401, "credenciais_invalidas")
        if caso.endswith("codigo_certo"):
            return lambda: reauth(eq, r.token, agora=t)
        return lambda: reauth(eq, r.token, agora=t, codigo=codigo_errado(eq, "a1", t))
    if caso == "fator_trancado":
        for i, ip in enumerate(dez_redes()):  # 10 chutes de 10 redes: o fator da conta+área da SESSÃO fica trancado
            u = AGORA + 10 + i
            assert resultado(lambda: reauth(eq, r.token, agora=u, ip=ip, codigo=codigo_errado(eq, "a1", u))) == (401, "credenciais_invalidas")
        return lambda: reauth(eq, r.token, agora=AGORA + 100, ip=ip_da_rede(11))
    if caso == "sessao_morta_entre_as_fases":
        depois_da_fase_2(monkeypatch, lambda: eq.banco.executar("DELETE FROM equipe_sessoes"))
        return lambda: reauth(eq, r.token, agora=t)
    assert caso == "membro_removido_entre_as_fases", caso
    depois_da_fase_2(monkeypatch, lambda: eq.banco.executar("UPDATE equipe SET removido_em = datetime('now') WHERE id = 'a1'"))
    return lambda: reauth(eq, r.token, agora=t)


@pytest.mark.parametrize("caso,codigo_esperado", CASOS_REAUTENTICAR_401, ids=[c for c, _ in CASOS_REAUTENTICAR_401])
def test_ares_sec_048_reautenticar_fase_3_de_todo_401_muda_uma_linha(equipe_semeada, monkeypatch, caso, codigo_esperado):
    eq = equipe_semeada
    fn = preparar_reautenticar(eq, monkeypatch, caso)
    fases, res = medir_fases(eq, monkeypatch, fn)
    assert res == (401, codigo_esperado), res
    assert len(fases) == 2, fases
    assert fases[1] == 1, (caso, fases)


def test_ares_sec_048_fase_1_igual_por_estado(equipe_semeada, monkeypatch):
    """A fase 1 não depende da senha: membro livre = 4 linhas em todo caminho (IP, rede, teto, provisória); membro com a rede ou o
    fator trancado = 3 (sem a linha da rede); e-mail inexistente = a do membro MENOS 1 (sem o teto, D-R14)."""
    eq = equipe_semeada
    f1 = lambda fn: medir_fases(eq, monkeypatch, fn)  # noqa: E731
    obtido: dict[str, tuple] = {}

    # membro livre, uma rede nova por caso (nenhuma chega a 5)
    obtido["livre_senha_errada"] = f1(lambda: entrar(eq, "s1", ip=ip_da_rede(1), agora=AGORA + 1, senha=ERRADA))
    obtido["livre_totp_errado"] = f1(lambda: entrar(eq, "s1", ip=ip_da_rede(2), agora=AGORA + 2, codigo=codigo_errado(eq, "s1", AGORA + 2)))
    obtido["livre_recuperacao_errada"] = f1(lambda: entrar(eq, "s1", ip=ip_da_rede(3), agora=AGORA + 3, recuperacao="AAAA-BBBB-CCCC-DDDD"))
    r = entrar(eq, "a1", ip=ip_da_rede(4), agora=AGORA + 4)
    obtido["livre_reautenticar"] = f1(lambda: reauth(eq, r.token, agora=AGORA + 50, ip=ip_da_rede(5), senha=ERRADA))
    obtido["email_inexistente_livre"] = f1(lambda: entrar(eq, email="fantasma@orbita.test", ip=ip_da_rede(6), agora=AGORA + 6))

    # membro com a rede trancada, com o fator trancado e e-mail inexistente com a rede trancada
    errar(eq, "s1", 5, ip=ip_da_rede(7), inicio=AGORA + 100)
    obtido["rede_trancada"] = f1(lambda: entrar(eq, "s1", ip=ip_da_rede(7), agora=AGORA + 120))
    errar_fator(eq, "f1", dez_redes(20), inicio=AGORA + 200)
    obtido["fator_trancado"] = f1(lambda: entrar(eq, "f1", ip=ip_da_rede(40), agora=AGORA + 230))
    for i in range(5):
        assert resultado(lambda: entrar(eq, email="fantasma@orbita.test", ip=ip_da_rede(8), agora=AGORA + 300 + i)) == (401, "credenciais_invalidas")
    obtido["email_inexistente_trancado"] = f1(lambda: entrar(eq, email="fantasma@orbita.test", ip=ip_da_rede(8), agora=AGORA + 320))

    assert all(len(fases) == 2 and res == (401, "credenciais_invalidas") for fases, res in obtido.values()), obtido
    assert {k: fases[0] for k, (fases, _) in obtido.items()} == {
        "livre_senha_errada": 4, "livre_totp_errado": 4, "livre_recuperacao_errada": 4, "livre_reautenticar": 4,
        "email_inexistente_livre": 3,
        "rede_trancada": 3, "fator_trancado": 3,
        "email_inexistente_trancado": 2,
    }


def test_ares_sec_048_linha_provisoria_orfa_vence_na_limpeza(equipe_semeada, monkeypatch):
    """Se o processo cai (ou a fase 2 levanta erro) entre as fases, a linha provisória fica órfã: nenhuma busca a lê, e a limpeza de
    30 dias (`rotinas.limpar_login_equipe`, por `quando`) a apaga."""
    from app import rotinas

    eq = equipe_semeada

    def quebra(*a, **k):
        raise RuntimeError("falha simulada na fase 2")

    monkeypatch.setattr(ide, "_verificar_credenciais", quebra)
    with pytest.raises(RuntimeError):
        entrar(eq, "s1", agora=AGORA)
    assert len(linhas_fora_do_desenho(eq, [IP])) == 1  # só a provisória: IP, rede e teto são das buscas, e o fator não foi tocado
    assert linhas_do_fator(eq) == 0
    rotinas.limpar_login_equipe(eq.banco, AGORA + 29 * 86400)
    assert len(linhas_fora_do_desenho(eq, [IP])) == 1  # ainda não venceu
    rotinas.limpar_login_equipe(eq.banco, AGORA + 31 * 86400)
    assert linhas_fora_do_desenho(eq, [IP]) == [] and eq.banco.todos("SELECT * FROM equipe_tentativas") == []


def test_ares_sec_048_eventos_de_limite_sao_os_unicos_que_mudam_mais(equipe_semeada, monkeypatch):
    """T-a (5ª falha da rede, em W, R e E) e T-c (10ª tentativa contada do fator, em R) mudam mais de 1 linha na fase 3; as
    tentativas 1..4 e 1..9 mudam exatamente 1 (D-R15: documenta o desenho, não o iguala)."""
    eq = equipe_semeada
    ips = {"W": ip_da_rede(1), "R": ip_da_rede(2), "E": ip_da_rede(3)}

    def tentativa(tipo, k):
        t = AGORA + k
        if tipo == "W":
            fn = lambda: entrar(eq, "s1", ip=ips["W"], agora=t, senha=ERRADA)  # noqa: E731
        elif tipo == "R":
            fn = lambda: entrar(eq, "s1", ip=ips["R"], agora=t, codigo=codigo_errado(eq, "s1", t))  # noqa: E731
        else:
            fn = lambda: entrar(eq, email="fantasma@orbita.test", ip=ips["E"], agora=t)  # noqa: E731
        fases, res = medir_fases(eq, monkeypatch, fn)
        assert res == (401, "credenciais_invalidas") and len(fases) == 2, (tipo, k, fases, res)
        return fases[1]

    for tipo in ("W", "R", "E"):
        assert [tentativa(tipo, k) for k in range(1, 5)] == [1, 1, 1, 1], tipo
        assert tentativa(tipo, 5) > 1, tipo  # T-a: grava o bloqueio, apaga as 5 linhas (e, no membro, audita e enfileira o aviso)

    # T-c: 10 redes diferentes, senha certa e código errado, de um membro que nenhuma das de cima tocou
    def contada(k):
        t = AGORA + 100 + k
        fases, res = medir_fases(eq, monkeypatch, lambda: entrar(eq, "f1", ip=ip_da_rede(10 + k), agora=t, codigo=codigo_errado(eq, "f1", t)))
        assert res == (401, "credenciais_invalidas") and len(fases) == 2, (k, fases, res)
        return fases[1]

    assert [contada(k) for k in range(1, 10)] == [1] * 9
    assert contada(10) > 1  # tranca o fator da conta+área em todas as redes, audita e avisa os Admins
    assert len(bloqueios_do_fator(eq, "conta:f1:suporte")) == 1


def test_ares_sec_048_nenhuma_linha_provisoria_fica_depois_do_pedido(equipe_semeada):
    """Guarda: depois de qualquer pedido (W, R, E, acerto, reautenticação) as linhas que sobram são só de IP, rede, teto e fator."""
    eq = equipe_semeada
    ips = [IP, ip_da_rede(1), ip_da_rede(2)]
    erro_de(lambda: entrar(eq, "s1", agora=AGORA, senha=ERRADA))  # W
    assert linhas_fora_do_desenho(eq, ips) == []
    erro_de(lambda: entrar(eq, "s1", ip=ip_da_rede(1), agora=AGORA + 1, codigo=codigo_errado(eq, "s1", AGORA + 1)))  # R
    assert linhas_fora_do_desenho(eq, ips) == []
    erro_de(lambda: entrar(eq, email="fantasma@orbita.test", ip=ip_da_rede(2), agora=AGORA + 2))  # E
    assert linhas_fora_do_desenho(eq, ips) == []
    r = entrar(eq, "a1", agora=AGORA + 40)  # acerto
    assert linhas_fora_do_desenho(eq, ips) == []
    erro_de(lambda: reauth(eq, r.token, agora=AGORA + 100, senha=ERRADA))  # reautenticação que falha
    assert linhas_fora_do_desenho(eq, ips) == []
    reauth(eq, r.token, agora=AGORA + 140)  # reautenticação que acerta
    assert linhas_fora_do_desenho(eq, ips) == []
