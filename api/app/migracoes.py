"""Migrações numeradas do banco (preparação para suporte e admin, passo 1, 27/11/2026).

Antes, cada módulo criava as suas tabelas na subida e acrescentava colunas com `ALTER` soltos. Agora o banco guarda
em `migracoes` quais versões já foram aplicadas, e a API aplica as que faltam, em ordem, na subida.

Como acrescentar uma mudança no banco:
1. Acrescente uma entrada no fim de MIGRACOES com o próximo número, uma descrição curta e o SQL (ou uma função que
   recebe a conexão, quando precisar conferir algo antes).
2. Nunca edite uma migração já publicada: crie outra.
3. Teste em `tests/test_migracoes.py` que o banco antigo chega ao esquema novo sem perder dados.

A versão 1 é o esquema de 27/11/2026, igual ao que existia: em banco novo cria tudo; em banco antigo só completa o que
faltar (as colunas acrescentadas pelos itens 1, 7d e 9 e pelo questionário do reembolso).
"""
from __future__ import annotations

import sqlite3
from typing import Callable, Union

Passo = Union[str, Callable[[sqlite3.Connection], None]]


def _colunas(con: sqlite3.Connection, tabela: str) -> set[str]:
    return {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}


def _acrescentar(con: sqlite3.Connection, tabela: str, colunas: dict[str, str]) -> None:
    existentes = _colunas(con, tabela)
    for nome, tipo in colunas.items():
        if nome not in existentes:
            con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")


def _v1_esquema_inicial(con: sqlite3.Connection) -> None:
    # Importa aqui para não criar dependência circular (os módulos importam o banco).
    from app import alertas, auth, contato, db, plugin

    for esquema in (db.ESQUEMA, auth.ESQUEMA, plugin.ESQUEMA, contato.ESQUEMA, alertas.ESQUEMA):
        for comando in [c for c in esquema.split(";") if c.strip()]:
            con.execute(comando)
    # Bancos criados antes destas colunas existirem (o que os antigos ALTER soltos faziam).
    _acrescentar(con, "assinaturas", {c: "TEXT" for c in ("criada_em", "final_cartao", "cancelada_em", "acesso_ate", "reembolso_em")})
    _acrescentar(con, "assinantes", {"endereco": "TEXT"})
    _acrescentar(con, "reembolso_feedback", {"uso_plugin": "TEXT"})
    _acrescentar(con, "sessoes", auth.COLUNAS_SESSAO)
    con.execute("UPDATE sessoes SET id = lower(hex(randomblob(8))) WHERE id IS NULL")
    _acrescentar(con, "desafios", {"usuario_id": "TEXT"})


def _v3_historico_e_auditoria(con: sqlite3.Connection) -> None:
    from app.servicos.registro import ESQUEMA_V3

    for comando in ESQUEMA_V3:
        con.execute(comando)


def _v12_decisao_de_reembolso(con: sqlite3.Connection) -> None:
    """PLAN-012 (C1): só acréscimos. Colunas por `_acrescentar` (não falha se a reversão deixou as colunas, SQLite < 3.35)."""
    _acrescentar(con, "pedidos_reembolso", {
        "decisao_pendente": "TEXT CHECK (decisao_pendente IN ('aprovar','recusar'))",
        "decisao_chave": "TEXT",  # Idempotency-Key da decisão em curso
        "decisao_iniciada_em": "REAL",
        "decisao_por_equipe": "TEXT",  # equipe.id
        "decisao_estado": "TEXT CHECK (decisao_estado IN ('em_curso','nao_confirmado'))",
    })
    for comando in [c for c in _V12_TABELAS.split(";") if c.strip()]:
        con.execute(comando)


# Sem dado pessoal: `equipe_idempotencia.resposta` guarda só ids e situação; `equipe_uso` só id da pessoa, ação e hora.
_V12_TABELAS = (
    "CREATE INDEX pedidos_reembolso_fila ON pedidos_reembolso (situacao, decisao_pendente, prazo, id);"
    "CREATE INDEX pedidos_reembolso_decididos ON pedidos_reembolso (situacao, decidido_em, id)"
    " WHERE situacao IN ('aprovado','recusado');"
    "CREATE TABLE equipe_idempotencia ("
    " equipe_id TEXT NOT NULL, chave TEXT NOT NULL, rota TEXT NOT NULL, hash_pedido TEXT NOT NULL,"
    " estado TEXT NOT NULL CHECK (estado IN ('em_curso','concluido','sem_efeito','nao_confirmado')),"
    " status_http INTEGER, resposta TEXT, criada_em REAL NOT NULL, atualizada_em REAL NOT NULL,"
    " PRIMARY KEY (equipe_id, chave));"
    "CREATE INDEX equipe_idempotencia_idade ON equipe_idempotencia (criada_em);"
    "CREATE TABLE equipe_uso (id INTEGER PRIMARY KEY AUTOINCREMENT, equipe_id TEXT NOT NULL, acao TEXT NOT NULL,"
    " quando REAL NOT NULL);"
    "CREATE INDEX equipe_uso_janela ON equipe_uso (equipe_id, acao, quando)"
)
_V12_COLUNAS = ("decisao_pendente", "decisao_chave", "decisao_iniciada_em", "decisao_por_equipe", "decisao_estado")


def _reverter_12(con: sqlite3.Connection) -> None:
    """Recusa (ValueError, nada mexido: `reverter` dá ROLLBACK) enquanto houver decisão de reembolso em curso ou sem
    confirmação: o estorno pode ter saído no Asaas sem registro, e as colunas são o único rastro. Depois, desfaz a 12.
    SQLite < 3.35 não tem DROP COLUMN: as 5 colunas (nulas, inofensivas) ficam, e a 12 pode ser reaplicada."""
    # Três rastros de uma decisão não resolvida: o estado, a intenção (pode haver `decisao_pendente` com estado NULL) e a
    # chave de idempotência (a única memória de uma decisão que o Asaas já pode ter executado).
    abertas = con.execute(
        "SELECT (SELECT COUNT(*) FROM pedidos_reembolso WHERE decisao_estado IN ('em_curso','nao_confirmado')"
        " OR decisao_pendente IS NOT NULL)"
        " + (SELECT COUNT(*) FROM equipe_idempotencia WHERE estado IN ('em_curso','nao_confirmado'))").fetchone()[0]
    if abertas:
        raise ValueError(
            f"Há {abertas} registro(s) de decisão de reembolso em curso ou sem confirmação; resolva (reconciliação) antes de reverter a 12.")
    for comando in ("DROP TABLE equipe_uso", "DROP TABLE equipe_idempotencia", "DROP INDEX pedidos_reembolso_decididos",
                    "DROP INDEX pedidos_reembolso_fila"):
        con.execute(comando)
    if sqlite3.sqlite_version_info >= (3, 35, 0):
        for coluna in _V12_COLUNAS:
            con.execute(f"ALTER TABLE pedidos_reembolso DROP COLUMN {coluna}")


MIGRACOES: list[tuple[int, str, Passo]] = [
    (1, "Esquema inicial de 27/11/2026", _v1_esquema_inicial),
    (
        2,
        "Situação da conta e última atividade (passo 3 da preparação)",
        "ALTER TABLE usuarios ADD COLUMN situacao TEXT NOT NULL DEFAULT 'ativa';"
        "ALTER TABLE usuarios ADD COLUMN suspensa_em TEXT;"
        "ALTER TABLE usuarios ADD COLUMN suspensa_motivo TEXT;"
        "ALTER TABLE usuarios ADD COLUMN ultima_atividade REAL",
    ),
    (3, "Histórico da conta e auditoria só de inserção (passo 4 da preparação)", _v3_historico_e_auditoria),
    (
        4,
        "Fila de e-mail e rotinas agendadas (passo 5 da preparação)",
        "CREATE TABLE emails_saida (id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, destino TEXT NOT NULL,"
        " assunto TEXT, mensagem BLOB, situacao TEXT NOT NULL, tentativas INTEGER NOT NULL DEFAULT 0,"
        " proxima_tentativa REAL, ultimo_erro TEXT, criado_em REAL NOT NULL, enviado_em REAL);"
        "CREATE INDEX emails_saida_fila ON emails_saida (situacao, proxima_tentativa);"
        "CREATE TABLE rotinas_execucao (nome TEXT PRIMARY KEY, ultima REAL NOT NULL);"
        "CREATE TABLE rotinas_trava (id INTEGER PRIMARY KEY CHECK (id = 1), dono TEXT NOT NULL, ate REAL NOT NULL);"
        "CREATE TABLE online_contagens (momento INTEGER PRIMARY KEY, quantos INTEGER NOT NULL)",
    ),
    (
        5,
        "Reembolso como pedido aprovado pela equipe (passo 6 da preparação)",
        "CREATE TABLE pedidos_reembolso (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id TEXT NOT NULL,"
        " situacao TEXT NOT NULL, status_anterior TEXT NOT NULL, pedido_em TEXT NOT NULL DEFAULT (datetime('now')),"
        " prazo TEXT NOT NULL, feedback_id INTEGER, decidido_em TEXT, decidido_por_tipo TEXT, decidido_por_id TEXT,"
        " motivo_recusa TEXT);"
        "CREATE UNIQUE INDEX pedidos_reembolso_um_aberto ON pedidos_reembolso (usuario_id) WHERE situacao = 'em_analise';"
        "CREATE INDEX pedidos_reembolso_prazo ON pedidos_reembolso (situacao, prazo)",
    ),
    (
        6,
        "Equipe e sessões por área (passo 7 da preparação; o login vem depois)",
        "CREATE TABLE equipe (id TEXT PRIMARY KEY, nome TEXT NOT NULL, email TEXT NOT NULL UNIQUE,"
        " papel TEXT NOT NULL CHECK (papel IN ('suporte','financeiro','admin')), senha_hash TEXT, totp_segredo TEXT,"
        " criado_em TEXT NOT NULL DEFAULT (datetime('now')), removido_em TEXT);"
        "CREATE TABLE equipe_sessoes (token_hash TEXT PRIMARY KEY, equipe_id TEXT NOT NULL REFERENCES equipe(id),"
        " area TEXT NOT NULL CHECK (area IN ('suporte','admin')), criada_em REAL NOT NULL, ultimo_uso REAL NOT NULL,"
        " ip TEXT, aparelho TEXT, reauth_ate REAL);"
        "CREATE INDEX equipe_sessoes_pessoa ON equipe_sessoes (equipe_id)",
    ),
    (
        7,
        "Histórico de assinaturas e origem do reembolso (PLAN-002: SEC-021 e QA-022)",
        # assinaturas tem uma linha por conta (PK usuario_id): assinar de novo a substitui. A linha anterior é copiada
        # para cá antes (colunas explícitas, sem SELECT *). Sem FOREIGN KEY de propósito: o histórico sobrevive à conta.
        "CREATE TABLE assinaturas_anteriores (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id TEXT NOT NULL,"
        " subscription_id TEXT NOT NULL, plano TEXT NOT NULL, forma TEXT NOT NULL, status_acesso TEXT NOT NULL,"
        " criada_em TEXT, primeira_paga_em TEXT, cancelada_em TEXT, acesso_ate TEXT, reembolso_em TEXT,"
        " final_cartao TEXT, arquivada_em TEXT NOT NULL DEFAULT (datetime('now')));"
        "CREATE INDEX assinaturas_anteriores_usuario ON assinaturas_anteriores (usuario_id);"
        # A assinatura a que o pedido se refere e de onde veio: 'cliente' (pedido pelo Portal) ou 'externo' (reembolso
        # feito direto no Asaas e avisado pelo webhook). Pedidos antigos viram 'cliente'.
        "ALTER TABLE pedidos_reembolso ADD COLUMN subscription_id TEXT;"
        "ALTER TABLE pedidos_reembolso ADD COLUMN origem TEXT NOT NULL DEFAULT 'cliente'",
    ),
    (
        8,
        "Reembolso repetido vai para revisão manual da equipe (PLAN-005: SEC-021)",
        # 1 = pedido que a rotina de prazo não aprova sozinha: a equipe decide. Pedidos antigos ficam 0 (fluxo comum).
        # Só uma marca: o CPF/CNPJ não é copiado para cá, a comparação é feita por JOIN em `assinantes`.
        "ALTER TABLE pedidos_reembolso ADD COLUMN revisao_manual INTEGER NOT NULL DEFAULT 0",
    ),
    (
        9,
        "Plano Demo (PLAN-009)",
        # Um Demo por conta, para sempre (histórico sem dado pessoal). `demo_marcas` guarda só o HMAC do e-mail normalizado
        # (sobrevive à exclusão da conta); o UNIQUE de `chave` é a trava contra ativação dupla em corrida.
        "CREATE TABLE demos ("
        " usuario_id TEXT PRIMARY KEY, ativado_em REAL NOT NULL, termina_em REAL NOT NULL, encerrado_em REAL,"
        " motivo_fim TEXT CHECK (motivo_fim IN ('prazo','assinou','conta_excluida','equipe')),"
        " avisado_vespera INTEGER NOT NULL DEFAULT 0, CHECK (termina_em > ativado_em));"
        "CREATE INDEX demos_abertos ON demos (termina_em) WHERE encerrado_em IS NULL;"
        "CREATE TABLE demo_marcas (chave TEXT PRIMARY KEY, criada_em REAL NOT NULL, guardar_ate REAL NOT NULL)",
    ),
    (
        10,
        "Conexões do plugin e credenciais por plano (PLAN-009)",
        # Sem IP nem user-agent (LGPD, §4.4). Sem FOREIGN KEY para `usuarios`: o histórico sobrevive à conta.
        # O índice parcial único `plugin_aparelhos_vaga_viva` é a trava da corrida do limite de aparelhos; o
        # `plugin_credenciais_uma_viva` garante uma credencial viva por aparelho (rotação = revoga + insere).
        "CREATE TABLE plugin_aparelhos ("
        " id TEXT PRIMARY KEY, usuario_id TEXT NOT NULL, vaga INTEGER NOT NULL CHECK (vaga >= 1), nome TEXT NOT NULL,"
        " ia TEXT, conectado_em REAL NOT NULL, ultimo_uso REAL, liberado_em REAL,"
        " motivo_liberacao TEXT CHECK (motivo_liberacao IN"
        " ('cliente','fim_do_demo','parado','conta_excluida','reuso_de_credencial','equipe')));"
        "CREATE UNIQUE INDEX plugin_aparelhos_vaga_viva ON plugin_aparelhos (usuario_id, vaga) WHERE liberado_em IS NULL;"
        "CREATE INDEX plugin_aparelhos_usuario ON plugin_aparelhos (usuario_id);"
        "CREATE TABLE plugin_credenciais ("
        " token_hash TEXT PRIMARY KEY, aparelho_id TEXT NOT NULL REFERENCES plugin_aparelhos(id),"
        " usuario_id TEXT NOT NULL, plano TEXT NOT NULL CHECK (plano IN ('demo','bronze','prata','ouro')),"
        " emitida_em REAL NOT NULL, expira_em REAL NOT NULL, revogada_em REAL,"
        " motivo_revogacao TEXT CHECK (motivo_revogacao IN"
        " ('rotacao','cliente','fim_do_demo','parado','conta_excluida','reuso','equipe')),"
        " CHECK (expira_em > emitida_em));"
        "CREATE UNIQUE INDEX plugin_credenciais_uma_viva ON plugin_credenciais (aparelho_id) WHERE revogada_em IS NULL;"
        "CREATE INDEX plugin_credenciais_usuario ON plugin_credenciais (usuario_id);"
        "CREATE TABLE plugin_liberacoes (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id TEXT NOT NULL, quando REAL NOT NULL);"
        "CREATE INDEX plugin_liberacoes_janela ON plugin_liberacoes (usuario_id, quando)",
    ),
    (
        11,
        "Identidade da equipe (PLAN-010)",
        # Só tabelas novas; tempos em REAL (epoch), como na 9 e na 10. `equipe.totp_segredo` (migração 6) fica OBSOLETA:
        # não é lida nem gravada; o segredo do TOTP não fica no banco (só o `sal` de `equipe_fator`). A coluna não é
        # removida (migração publicada). `chave_hash` = SHA-256 de "conta:"+equipe_id, "email:"+e-mail normalizado ou
        # "ip:"+ip: nunca e-mail ou IP em claro. REFERENCES mantidos mesmo com foreign_keys OFF (documentam o vínculo).
        "CREATE TABLE equipe_fator ("
        " equipe_id TEXT PRIMARY KEY REFERENCES equipe(id), versao INTEGER NOT NULL DEFAULT 1, sal TEXT NOT NULL,"
        " ultimo_passo INTEGER NOT NULL DEFAULT 0, ativado_em REAL NOT NULL);"
        "CREATE TABLE equipe_recuperacao ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, equipe_id TEXT NOT NULL REFERENCES equipe(id),"
        " codigo_hash TEXT NOT NULL UNIQUE, criado_em REAL NOT NULL, usado_em REAL);"
        "CREATE INDEX equipe_recuperacao_vivos ON equipe_recuperacao (equipe_id) WHERE usado_em IS NULL;"
        # Um convite vivo por e-mail (índice parcial único); o fluxo web vem na Fase 3.
        "CREATE TABLE equipe_convites ("
        " token_hash TEXT PRIMARY KEY, email TEXT NOT NULL, nome TEXT,"
        " papel TEXT NOT NULL CHECK (papel IN ('suporte','financeiro','admin')),"
        " tipo TEXT NOT NULL CHECK (tipo IN ('novo','refazer_fator')), equipe_id TEXT,"
        " criado_por TEXT, criado_em REAL NOT NULL, expira REAL NOT NULL, usado_em REAL,"
        " CHECK (expira > criado_em));"
        "CREATE UNIQUE INDEX equipe_convites_um_vivo ON equipe_convites (email) WHERE usado_em IS NULL;"
        "CREATE TABLE equipe_tentativas ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, chave_hash TEXT NOT NULL,"
        " tipo TEXT NOT NULL CHECK (tipo IN ('conta','ip')), quando REAL NOT NULL);"
        "CREATE INDEX equipe_tentativas_janela ON equipe_tentativas (chave_hash, quando);"
        "CREATE TABLE equipe_bloqueios (chave_hash TEXT PRIMARY KEY, ate REAL NOT NULL, avisado_em REAL)",
    ),
    (12, "Decisão de reembolso pela equipe, idempotência e limites (PLAN-012)", _v12_decisao_de_reembolso),
    # PLAN-014 C4 (D-16, D-I): só índices na `auditoria` (a lista filtra por ação e por período; os gatilhos só barram UPDATE e DELETE, então
    # criar índice não os toca). Caminho de volta (manual, com a API parada e cópia do banco; está em REVERSOES[13] e em docs/admin.md):
    #   DROP INDEX auditoria_acao; DROP INDEX auditoria_quando; DELETE FROM migracoes WHERE versao = 13
    # (a tabela de controle é `migracoes`, coluna `versao`; `python -m app.migracoes --reverter-ate 12` faz tudo numa transação).
    (13, "Índices da auditoria para a tela Auditoria (PLAN-014)",
        "CREATE INDEX auditoria_acao ON auditoria (acao, id);"
        "CREATE INDEX auditoria_quando ON auditoria (quando, id)"),
    # PLAN-014 C8 (D-12, D-I): um login, duas áreas. `login_id` liga as sessões de um mesmo login (sessões antigas ficam com NULL e valem até
    # cair sozinhas); `equipe_trocas_area` guarda o bilhete de troca de área SÓ como hash (TTL 60 s no serviço, uso único por `usado_em`).
    # `rede` é `sha(rede:<rede>)` (nunca o IP). Caminho de volta (manual, com a API parada e cópia do banco; está em REVERSOES[14] e em docs/admin.md):
    #   DROP TABLE equipe_trocas_area; DROP INDEX equipe_sessoes_login; ALTER TABLE equipe_sessoes DROP COLUMN login_id;
    #   DELETE FROM migracoes WHERE versao = 14   (DROP COLUMN pede SQLite >= 3.35; `python -m app.migracoes --reverter-ate 13` faz tudo)
    (14, "Um login, duas áreas: login_id da sessão e bilhetes de troca de área (PLAN-014)",
        "ALTER TABLE equipe_sessoes ADD COLUMN login_id TEXT;"
        "CREATE INDEX equipe_sessoes_login ON equipe_sessoes (login_id);"
        "CREATE TABLE equipe_trocas_area ("
        " bilhete_hash TEXT PRIMARY KEY, equipe_id TEXT NOT NULL,"
        " area_destino TEXT NOT NULL CHECK (area_destino IN ('suporte','admin')),"
        " login_id TEXT NOT NULL, sessao_criada_em REAL NOT NULL, rede TEXT NOT NULL, criado_em REAL NOT NULL, usado_em REAL);"
        "CREATE INDEX equipe_trocas_area_criado ON equipe_trocas_area (criado_em)"),
    # PLAN-015 C5 (item 37): a intenção de assinar é gravada ANTES de chamar o Asaas (a `externalReference` leva o id dela), para achar a
    # assinatura que o Asaas criou mas a resposta se perdeu. Sem dado pessoal (só ids, plano e forma). Caminho de volta (manual, API parada e
    # cópia do banco; está em REVERSOES[15]): DROP TABLE cobranca_intencoes (leva o índice junto); DELETE FROM migracoes WHERE versao = 15
    # (`python -m app.migracoes --reverter-ate 14` faz tudo).
    (15, "Intenção de assinatura: assinar sem assinatura órfã (PLAN-015)",
        "CREATE TABLE cobranca_intencoes (id TEXT PRIMARY KEY, usuario_id TEXT NOT NULL,"
        " tipo TEXT NOT NULL CHECK (tipo IN ('assinar')),"
        " estado TEXT NOT NULL CHECK (estado IN ('em_curso','concluida','sem_efeito','incerta')),"
        " plano TEXT NOT NULL, forma TEXT NOT NULL, subscription_id TEXT, criada_em REAL NOT NULL, atualizada_em REAL NOT NULL);"
        "CREATE INDEX cobranca_intencoes_usuario ON cobranca_intencoes (usuario_id, estado)"),
    # PLAN-015 C6 (QA-046): o evento do webhook ganha situação (aplicado/pendente/falhou/ignorado), a assinatura a que se refere, tentativas e a hora
    # da última tentativa. Linhas antigas ficam `aplicado` (o que eram). O corpo do evento NÃO é guardado (tem dado do pagador). Caminho de volta
    # (manual, API parada e cópia do banco; está em REVERSOES[16]): DROP INDEX eventos_webhook_pendentes; DROP COLUMN das 4 colunas (SQLite >= 3.35;
    # antes, ficam inofensivas); DELETE FROM migracoes WHERE versao = 16 (`python -m app.migracoes --reverter-ate 15` faz tudo).
    (16, "Eventos do webhook com situação e reaplicação (PLAN-015)",
        "ALTER TABLE eventos_webhook ADD COLUMN situacao TEXT NOT NULL DEFAULT 'aplicado'"
        " CHECK (situacao IN ('aplicado','pendente','falhou','ignorado'));"
        "ALTER TABLE eventos_webhook ADD COLUMN subscription_id TEXT;"
        "ALTER TABLE eventos_webhook ADD COLUMN tentativas INTEGER NOT NULL DEFAULT 0;"
        "ALTER TABLE eventos_webhook ADD COLUMN atualizado_em REAL;"
        "CREATE INDEX eventos_webhook_pendentes ON eventos_webhook (situacao, subscription_id)"),
]

_V16_COLUNAS = ("situacao", "subscription_id", "tentativas", "atualizado_em")


def _reverter_16(con: sqlite3.Connection) -> None:
    """Desfaz a 16. SQLite < 3.35 não tem DROP COLUMN: as 4 colunas (com padrão) ficam, inofensivas, e a 16 pode ser reaplicada."""
    con.execute("DROP INDEX eventos_webhook_pendentes")
    if sqlite3.sqlite_version_info >= (3, 35, 0):
        for coluna in _V16_COLUNAS:
            con.execute(f"ALTER TABLE eventos_webhook DROP COLUMN {coluna}")

# Reversão manual (nunca roda na subida nem pela API). Só existe para as migrações do PLAN-009, PLAN-010, PLAN-012, PLAN-014 e PLAN-015 (9 a 16); as anteriores não
# têm reversão e `reverter` recusa descer abaixo da 8. Os índices caem junto com as tabelas.
REVERSOES: dict[int, Union[str, Callable[[sqlite3.Connection], None]]] = {
    16: _reverter_16,
    15: "DROP TABLE cobranca_intencoes",
    14: "DROP TABLE equipe_trocas_area; DROP INDEX equipe_sessoes_login; ALTER TABLE equipe_sessoes DROP COLUMN login_id",
    13: "DROP INDEX auditoria_acao; DROP INDEX auditoria_quando",
    12: _reverter_12,
    11: "DROP TABLE equipe_bloqueios; DROP TABLE equipe_tentativas; DROP TABLE equipe_convites;"
        " DROP TABLE equipe_recuperacao; DROP TABLE equipe_fator",
    10: "DROP TABLE plugin_liberacoes; DROP TABLE plugin_credenciais; DROP TABLE plugin_aparelhos",
    9: "DROP TABLE demo_marcas; DROP TABLE demos",
}


def aplicar(con: sqlite3.Connection) -> list[int]:
    """Aplica, em ordem, as migrações que faltam. Cada uma roda numa transação: se falhar, nada dela fica gravado e a
    API não sobe. Devolve os números aplicados agora."""
    con.execute(
        "CREATE TABLE IF NOT EXISTS migracoes ("
        " versao INTEGER PRIMARY KEY, descricao TEXT NOT NULL, aplicada_em TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    con.commit()
    feitas = {r[0] for r in con.execute("SELECT versao FROM migracoes")}
    numeros = [n for n, _, _ in MIGRACOES]
    assert numeros == sorted(set(numeros)), "Migrações fora de ordem ou com número repetido."
    aplicadas = []
    for numero, descricao, passo in MIGRACOES:
        if numero in feitas:
            continue
        # BEGIN IMMEDIATE pega a trava de escrita já aqui: dois processos subindo juntos (API e rotinas) se enfileiram
        # (busy_timeout) em vez de aplicarem a mesma versão. Quem entra depois relê `migracoes` dentro da trava e pula
        # o que o outro já aplicou. Cada comando roda com `execute` (nunca `executescript`, que faria COMMIT antes),
        # então tudo da migração fica nesta transação e o ROLLBACK desfaz tudo.
        con.execute("BEGIN IMMEDIATE")
        try:
            # Relê todas as versões de uma vez (dentro da trava): se outro processo já aplicou esta, é provável que
            # tenha aplicado as seguintes também, e as próximas voltas pulam sem pedir a trava de novo.
            feitas = {r[0] for r in con.execute("SELECT versao FROM migracoes")}
            if numero in feitas:
                con.execute("COMMIT")
                continue
            if callable(passo):
                passo(con)
            else:
                for comando in [c for c in passo.split(";") if c.strip()]:
                    con.execute(comando)
            con.execute("INSERT INTO migracoes (versao, descricao) VALUES (?, ?)", (numero, descricao))
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        aplicadas.append(numero)
    return aplicadas


def versao_atual(con: sqlite3.Connection) -> int:
    linha = con.execute("SELECT MAX(versao) FROM migracoes").fetchone()
    return linha[0] or 0


def reverter(con: sqlite3.Connection, ate: int) -> list[int]:
    """OPERAÇÃO MANUAL (faça cópia do banco antes, com a API parada). Desfaz, de cima para baixo, as migrações com
    número maior que `ate` e apaga a linha de cada uma em `migracoes`. Tudo numa só transação: se algo falhar, nada
    é desfeito. Recusa (sem mexer em nada) se alguma migração do intervalo não tiver reversão em REVERSOES.
    Devolve os números desfeitos. A subida (`aplicar`) nunca chama esta função."""
    feitas = sorted((r[0] for r in con.execute("SELECT versao FROM migracoes") if r[0] > ate), reverse=True)
    sem_reversao = [n for n in feitas if n not in REVERSOES]
    if sem_reversao:
        raise ValueError(f"Sem reversão para as migrações {sorted(sem_reversao)}; não é possível voltar até {ate}.")
    try:
        con.execute("BEGIN")
        for numero in feitas:
            reversao = REVERSOES[numero]
            if callable(reversao):
                reversao(con)
            else:
                for comando in [c for c in reversao.split(";") if c.strip()]:
                    con.execute(comando)
            con.execute("DELETE FROM migracoes WHERE versao = ?", (numero,))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return feitas


def _main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="python -m app.migracoes",
        description="Operação manual do dono: desfaz migrações acima de N (faça cópia do banco, com a API parada).")
    ap.add_argument("--reverter-ate", type=int, metavar="N", required=True,
                    help="versão que deve ficar como a atual (ex.: 8 desfaz a 10 e a 9)")
    args = ap.parse_args(argv)
    from app.config import get_settings
    from app.db import Banco

    banco = Banco(get_settings().database_path)
    with banco.trava:
        desfeitas = reverter(banco.con, args.reverter_ate)
    print(f"Desfeitas: {desfeitas or 'nenhuma'}. Versão atual: {versao_atual(banco.con)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
