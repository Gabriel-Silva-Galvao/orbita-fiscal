"""Acesso ao plugin por plano (PLAN-009, B3): credencial opaca vinculada ao plano, aparelhos (conexões) e limite de vagas.

Serviço sem FastAPI: recebe o `Ator` e o `Banco`, levanta `ErroDeNegocio` e devolve dicionários. As rotas (B4) só
validam a entrada e chamam estas funções.

Tudo o que decide acesso está aqui, num lugar só:

- `plano_efetivo`: pago com `tem_acesso` ganha; senão Demo vigente (com `demo_habilitado`); a conta precisa estar ativa.
  É a regra única para link de download, status, validação e emissão (a B4 troca os `tem_acesso` das rotas por ela).
- `emitir_credencial`: nova conexão. Menor vaga livre dentro do limite do plano; o índice único parcial
  `plugin_aparelhos_vaga_viva` arbitra a corrida (uma nova tentativa; sem vaga, 409 com a lista).
- `validar`: ordem FIXA da §5.1 do plano; mesma resposta para credencial inexistente, revogada ou vencida.
- `renovar`: rotação (a antiga morre, nasce outra no mesmo aparelho); reuso fora da graça revoga o aparelho.
- `listar_aparelhos`, `contagem`, `liberar_aparelho`, `revogar_tudo`, `liberar_parados`, `limpar`.

A credencial é `secrets.token_urlsafe(32)` (256 bits); só o SHA-256 vai ao banco; o token nunca é logado nem registrado no
histórico. Datas em epoch (float); toda função com tempo recebe `agora` (o teste injeta; sem ele vale `time.time()`).
Sem IP, sem User-Agent e sem e-mail em log.

O QUE A B4 DEVE CHAMAR (ganchos; nada disto foi ligado nas rotas nesta rodada):

- `POST /plugin/acesso` -> `validar(banco, token, ia)`; `POST /plugin/credenciais/renovar` -> `renovar(banco, token)`.
  Ambas levantam `ErroDeNegocio(status, codigo, mensagem)`; a rota do módulo plugin responde `{"codigo", "descricao"}`
  (descricao = `mensagem`). Códigos: `token_invalido` 401, `token_desatualizado` 401, `conta_suspensa` 403,
  `demo_encerrado` 403, `sem_acesso` 403, `renovacao_em_andamento` 409.
- `GET /plugin/aparelhos` -> `listar_aparelhos(banco, usuario_id)`; `DELETE /plugin/aparelhos/{id}` ->
  `liberar_aparelho(banco, Ator.cliente(uid), uid, id)` (404 `aparelho_inexistente`, 429 `muitas_desconexoes`).
- `GET /plugin/status` -> `contagem(banco, uid)` (`aparelhos: {usados, limite}`) e `plano_efetivo`;
  `POST /plugin/link` -> `plano_efetivo` (e `situacao_de_acesso` para o motivo da recusa).
- `POST /plugin/simular-conexao` -> `emitir_credencial(...)`; no 409 o erro é `ErroLimiteDeAparelhos` (tem `.aparelhos`,
  a lista que a resposta traz na chave `aparelhos`).
- `contas.excluir` -> `revogar_tudo(banco, uid, "conta_excluida")` ANTES de apagar o login (import local na função, para
  não criar ciclo contas -> acesso_plugin -> plugin -> contas).
- `rotinas.py` -> `liberar_parados(banco, agora)` (diária) e `limpar(banco, agora)` dentro da limpeza.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator

from app.config import get_settings
from app.db import Banco
from app.servicos.assinaturas import tem_acesso
from app.servicos.base import Ator, ErroDeNegocio
from app.servicos.registro import registrar

DIA = 86400
PLANOS_PAGOS = ("bronze", "prata", "ouro")

# DN-06 (padrão provisório): Demo 1; pagos 2. Constante de configuração num lugar só.
LIMITE_APARELHOS = {"demo": 1, "bronze": 2, "prata": 2, "ouro": 2}
# DN-07 (padrão provisório): todas as bases; recursos do Ouro só no Ouro; limite de perguntas "a definir" (None):
# a API NÃO aplica nenhum número até o dono decidir.
RECURSOS: dict[str, dict] = {
    "demo": {"bases": "todas", "alertas_por_tema": False, "resumo_semanal": False, "limite_de_perguntas": None},
    "bronze": {"bases": "todas", "alertas_por_tema": False, "resumo_semanal": False, "limite_de_perguntas": None},
    "prata": {"bases": "todas", "alertas_por_tema": False, "resumo_semanal": False, "limite_de_perguntas": None},
    "ouro": {"bases": "todas", "alertas_por_tema": True, "resumo_semanal": True, "limite_de_perguntas": None},
}
CREDENCIAL_DIAS = 30  # validade da credencial de plano pago (renovada por rotação)
GRACA_ROTACAO = 30  # segundos em que a credencial recém-rotacionada ainda aparece sem ser tratada como reuso
LIBERACOES_MAX, LIBERACOES_JANELA = 3, 30 * DIA  # DN-04: desconexões feitas pelo cliente
APARELHO_PARADO_DIAS = 30  # DN-05
GUARDA_DIAS = 90  # RF-C05: conexões liberadas e credenciais mortas
ULTIMO_USO_PASSO = 60  # grava o último uso no máximo 1x por minuto por credencial (RNF-02)
FUSO_BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019; só para exibir datas

NOMES_IA = {"claude": "Claude", "chatgpt": "ChatGPT", "copilot": "Copilot", "gemini": "Gemini"}

MSG_INVALIDA = "Credencial inválida ou vencida. Conecte a Órbita de novo."
MSG_SUSPENSA = "Esta conta está suspensa. Fale com o suporte da Órbita."
MSG_DESATUALIZADA = "O plano mudou. Conecte a Órbita de novo para continuar."
MSG_DESCONEXOES = "Você já desconectou 3 aparelhos nos últimos 30 dias. Fale com o suporte para liberar outro."
MSG_APARELHO_INEXISTENTE = "Esse aparelho não foi encontrado ou já foi desconectado."

# Motivos aceitos por `revogar_tudo` (todos valem para `plugin_aparelhos.motivo_liberacao` e `plugin_credenciais.motivo_revogacao`).
MOTIVOS_REVOGAR_TUDO = frozenset({"fim_do_demo", "conta_excluida", "equipe", "parado"})


class ErroLimiteDeAparelhos(ErroDeNegocio):
    """409 `limite_de_aparelhos`. A lista dos aparelhos vivos (id, nome, ia, conectado_em, ultimo_uso) vai em `.aparelhos`
    para a rota devolvê-la na chave `aparelhos`."""

    def __init__(self, mensagem: str, aparelhos: list[dict]):
        super().__init__(409, "limite_de_aparelhos", mensagem)
        self.aparelhos = aparelhos


@dataclass(frozen=True)
class Efetivo:
    plano: str  # demo | bronze | prata | ouro
    demo_termina_em: float | None = None  # só no Demo


@dataclass(frozen=True)
class Avaliacao:
    """O resultado completo da regra de acesso: o plano efetivo (ou o motivo de não haver)."""

    efetivo: Efetivo | None
    motivo: str | None  # None | "conta_inexistente" | "conta_suspensa" | "sem_acesso"
    status_assinatura: str | None  # para o texto de "sem_acesso"
    demo_termina_em: float | None  # se a conta tem (ou teve) Demo
    demo_encerrado: bool  # há Demo e ele não está vigente (encerrado ou vencido), ignorando a chave demo_habilitado


# ---------- infraestrutura ----------
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _agora(agora: float | None) -> float:
    return time.time() if agora is None else agora


@contextmanager
def transacao(banco: Banco) -> Iterator[sqlite3.Connection]:
    """Uma transação de escrita no padrão do `Banco` (trava do processo + `con`), com `BEGIN IMMEDIATE`: pega o bloqueio de
    escrita do ARQUIVO já no começo (espera até o `busy_timeout`), então leitura e escrita da regra não se intercalam com outra
    conexão (outro processo da API). Erro -> rollback e nada fica. Não aninhar, e não chamar `registrar`/`banco.executar`
    de dentro (eles confirmam a transação): registre depois que o bloco terminou."""
    with banco.trava:
        con = banco.con
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            con.rollback()
            raise
        con.commit()


def _brasilia(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=FUSO_BRASILIA).strftime("%d/%m/%Y")


def _invalida() -> ErroDeNegocio:
    return ErroDeNegocio(401, "token_invalido", MSG_INVALIDA)


def _ia_valida(ia: str | None) -> str | None:
    from app.servicos.plugin import IAS  # import local: servicos.plugin importa contas (evita ciclo)

    return ia if isinstance(ia, str) and ia in IAS else None


def _avisar(banco: Banco, usuario_id: str, tipo: str, assunto: str, texto: str) -> None:
    """E-mail de serviço pela fila existente. Nunca loga o endereço."""
    from app import correio
    from app.servicos import emails

    u = banco.um("SELECT email FROM usuarios WHERE id = ?", usuario_id)
    if u:
        emails.enviar_agora(banco, correio.texto_simples(u["email"], assunto, texto), tipo)


# ---------- a regra de acesso (§3) ----------
def avaliar(banco: Banco, usuario_id: str, agora: float | None = None) -> Avaliacao:
    """Plano efetivo e, se não houver, o motivo. Uma consulta só (conta + assinatura + Demo)."""
    agora = _agora(agora)
    l = banco.um(
        "SELECT u.situacao, a.plano, a.status_acesso, a.acesso_ate, d.termina_em, d.encerrado_em"
        " FROM usuarios u LEFT JOIN assinaturas a ON a.usuario_id = u.id LEFT JOIN demos d ON d.usuario_id = u.id"
        " WHERE u.id = ?",
        usuario_id,
    )
    if not l:
        return Avaliacao(None, "conta_inexistente", None, None, False)
    termina, encerrado_em = l["termina_em"], l["encerrado_em"]
    demo_existe = termina is not None
    demo_vigente = demo_existe and encerrado_em is None and agora < termina
    demo_encerrado = demo_existe and not demo_vigente
    if l["situacao"] != "ativa":
        return Avaliacao(None, "conta_suspensa", l["status_acesso"], termina, demo_encerrado)
    if l["plano"] in PLANOS_PAGOS and l["status_acesso"] is not None:
        hoje = datetime.fromtimestamp(agora).date()  # a data do relógio injetado, não a do computador
        if tem_acesso({"status_acesso": l["status_acesso"], "acesso_ate": l["acesso_ate"]}, hoje):
            return Avaliacao(Efetivo(l["plano"]), None, l["status_acesso"], termina, demo_encerrado)
    if demo_vigente and get_settings().demo_habilitado:
        return Avaliacao(Efetivo("demo", termina), None, l["status_acesso"], termina, False)
    return Avaliacao(None, "sem_acesso", l["status_acesso"], termina, demo_encerrado)


def plano_efetivo(banco: Banco, usuario_id: str, agora: float | None = None) -> Efetivo | None:
    return avaliar(banco, usuario_id, agora).efetivo


def situacao_de_acesso(banco: Banco, usuario_id: str, agora: float | None = None) -> Avaliacao:
    """Para a B4 (link, status): `efetivo` ou o `motivo` da recusa, sem repetir a regra."""
    return avaliar(banco, usuario_id, agora)


def _texto_sem_acesso(status: str | None) -> str:
    if status in ("cancelado", "reembolsado", "ativo"):  # "ativo" aqui = cancelada a pedido e o período pago acabou
        return "Sua assinatura foi encerrada. Para voltar a usar a Órbita, escolha um plano em orbitafiscal.com.br/planos."
    if status == "reembolso_em_analise":
        return "Seu pedido de reembolso está em análise. O acesso fica suspenso até a resposta da equipe."
    if status == "pendente":
        return "O pagamento da sua assinatura ainda não foi confirmado. O acesso é liberado assim que for."
    if status in ("suspenso", "atrasado"):
        return "Há um problema com o pagamento da sua assinatura. Regularize em Plano e pagamento para voltar a usar a Órbita."
    return "Sua conta não tem um plano ativo. Escolha um plano em orbitafiscal.com.br/planos."


def _expira_em(efetivo: Efetivo, agora: float) -> float:
    return efetivo.demo_termina_em if efetivo.plano == "demo" else agora + CREDENCIAL_DIAS * DIA


# ---------- aparelhos ----------
def _vagas_ocupadas(con: sqlite3.Connection, usuario_id: str) -> set[int]:
    return {r[0] for r in con.execute("SELECT vaga FROM plugin_aparelhos WHERE usuario_id = ? AND liberado_em IS NULL", (usuario_id,))}


def _alocar(con: sqlite3.Connection, usuario_id: str, limite: int, ia: str | None, nome: str, agora: float) -> str | None:
    """Menor vaga livre (1..limite). Se o INSERT bater no índice único (outra conexão ocupou a vaga entre a leitura e a
    escrita), relê e tenta mais uma vez; sem vaga, devolve None."""
    for _ in range(2):
        ocupadas = _vagas_ocupadas(con, usuario_id)
        if len(ocupadas) >= limite:
            return None
        vaga = next((v for v in range(1, limite + 1) if v not in ocupadas), None)
        if vaga is None:
            return None
        aparelho_id = secrets.token_hex(8)  # não sequencial
        con.execute("SAVEPOINT vaga")
        try:
            con.execute(
                "INSERT INTO plugin_aparelhos (id, usuario_id, vaga, nome, ia, conectado_em) VALUES (?, ?, ?, ?, ?, ?)",
                (aparelho_id, usuario_id, vaga, nome, ia, agora),
            )
        except sqlite3.IntegrityError:
            con.execute("ROLLBACK TO vaga")
            con.execute("RELEASE vaga")
            continue
        con.execute("RELEASE vaga")
        return aparelho_id
    return None


def _lista_viva(banco: Banco, usuario_id: str) -> list[dict]:
    return banco.todos(
        "SELECT id, nome, ia, conectado_em, ultimo_uso FROM plugin_aparelhos WHERE usuario_id = ? AND liberado_em IS NULL ORDER BY vaga",
        usuario_id,
    )


def _liberar(con: sqlite3.Connection, ids: list[str], motivo_aparelho: str, motivo_credencial: str, agora: float) -> int:
    """Libera as vagas e revoga as credenciais vivas dos aparelhos, na transação do chamador. Devolve quantos liberou."""
    n = 0
    for i in ids:
        n += con.execute(
            "UPDATE plugin_aparelhos SET liberado_em = ?, motivo_liberacao = ? WHERE id = ? AND liberado_em IS NULL", (agora, motivo_aparelho, i)
        ).rowcount
        con.execute(
            "UPDATE plugin_credenciais SET revogada_em = ?, motivo_revogacao = ? WHERE aparelho_id = ? AND revogada_em IS NULL",
            (agora, motivo_credencial, i),
        )
    return n


def contagem(banco: Banco, usuario_id: str, agora: float | None = None) -> dict:
    """`{"usados", "limite"}` (o `aparelhos` do GET /plugin/status). Sem plano efetivo o limite é 0."""
    ef = plano_efetivo(banco, usuario_id, agora)
    usados = banco.um("SELECT COUNT(*) AS n FROM plugin_aparelhos WHERE usuario_id = ? AND liberado_em IS NULL", usuario_id)["n"]
    return {"usados": usados, "limite": LIMITE_APARELHOS[ef.plano] if ef else 0}


def listar_aparelhos(banco: Banco, usuario_id: str, agora: float | None = None) -> dict:
    """GET /plugin/aparelhos: só os da conta; nunca token, hash nem id de usuário."""
    c = contagem(banco, usuario_id, agora)
    lista = _lista_viva(banco, usuario_id)
    return {"limite": c["limite"], "usados": len(lista), "aparelhos": lista}


def emitir_credencial(banco: Banco, ator: Ator, usuario_id: str, *, ia: str | None, agora: float | None = None) -> tuple[str, str]:
    """Nova conexão do plugin: devolve `(token, aparelho_id)`. O token só existe aqui (a B4/OAuth o entrega uma única vez).

    Exige conta ativa e plano efetivo. Aloca a menor vaga livre dentro do limite do plano; sem vaga, 409
    `limite_de_aparelhos` (`ErroLimiteDeAparelhos`, com a lista). A credencial vale até o fim do Demo (Demo) ou
    30 dias (pago). Registra `conectou_aparelho` ({"ia"}) ou, no 409, `limite_de_aparelhos` (só a contagem).
    Nenhuma rota pública a chama nesta rodada (DN-16)."""
    ator.pode_agir_sobre(usuario_id)
    agora = _agora(agora)
    ia = _ia_valida(ia)
    nome = NOMES_IA.get(ia or "", "Outra IA")
    token = secrets.token_urlsafe(32)
    sem_vaga: list[dict] | None = None
    aparelho_id: str | None = None
    with transacao(banco) as con:
        av = avaliar(banco, usuario_id, agora)
        if av.efetivo is None:
            if av.motivo == "conta_inexistente":
                raise ErroDeNegocio(404, "conta_inexistente", "Conta não encontrada.")
            if av.motivo == "conta_suspensa":
                raise ErroDeNegocio(403, "conta_suspensa", MSG_SUSPENSA)
            raise ErroDeNegocio(403, "sem_acesso", _texto_sem_acesso(av.status_assinatura))
        aparelho_id = _alocar(con, usuario_id, LIMITE_APARELHOS[av.efetivo.plano], ia, nome, agora)
        if aparelho_id is None:
            sem_vaga = _lista_viva(banco, usuario_id)
        else:
            con.execute(
                "INSERT INTO plugin_credenciais (token_hash, aparelho_id, usuario_id, plano, emitida_em, expira_em) VALUES (?, ?, ?, ?, ?, ?)",
                (_hash(token), aparelho_id, usuario_id, av.efetivo.plano, agora, _expira_em(av.efetivo, agora)),
            )
    if sem_vaga is not None:
        registrar(banco, ator, usuario_id, "limite_de_aparelhos", {"conectados": len(sem_vaga)})
        n = len(sem_vaga)
        raise ErroLimiteDeAparelhos(
            f"Você já tem {n} {'aparelho conectado' if n == 1 else 'aparelhos conectados'}. Desconecte um para conectar este.", sem_vaga
        )
    registrar(banco, ator, usuario_id, "conectou_aparelho", {"ia": ia})
    return token, aparelho_id  # type: ignore[return-value]


# ---------- validação (a ordem fixa da §5.1) ----------
def _reuso(banco: Banco, c: dict, agora: float) -> None:
    """Credencial já rotacionada, usada fora da graça: revoga o aparelho (e a credencial viva dele), registra e avisa o
    titular. Só age uma vez: se o aparelho já foi liberado, nada se repete."""
    with transacao(banco) as con:
        viva = con.execute("SELECT 1 FROM plugin_aparelhos WHERE id = ? AND liberado_em IS NULL", (c["aparelho_id"],)).fetchone()
        agiu = bool(viva) and _liberar(con, [c["aparelho_id"]], "reuso_de_credencial", "reuso", agora) == 1
    if agiu:
        registrar(banco, Ator.sistema("acesso_plugin"), c["usuario_id"], "credencial_reutilizada")
        _avisar(
            banco, c["usuario_id"], "credencial_reutilizada", "Um aparelho foi desconectado da sua conta · Órbita",
            "Olá,\n\nUma conexão antiga do plugin da Órbita foi usada depois de ter sido substituída. Por segurança, "
            "desconectamos esse aparelho.\nSe foi você, é só conectar a Órbita de novo. Se não foi, fale com a gente "
            "para protegermos a conta.\n\nEquipe Órbita\n",
        )


def _conferir(banco: Banco, token: object, agora: float) -> tuple[dict, Avaliacao]:
    """Passos 1 a 6 da §5.1, nesta ordem. Devolve a credencial (linha) e a avaliação de acesso; levanta o erro do passo que falhar."""
    if not isinstance(token, str) or not token or len(token) > 256:
        raise _invalida()
    h = _hash(token)
    c = banco.um(
        "SELECT c.*, a.liberado_em AS ap_liberado_em, a.ultimo_uso AS ap_ultimo_uso FROM plugin_credenciais c"
        " JOIN plugin_aparelhos a ON a.id = c.aparelho_id WHERE c.token_hash = ?",
        h,
    )
    # 1) inexistente, revogada (motivo diferente de rotação) ou vencida em plano pago: a MESMA resposta (sem oráculo).
    if not c or not hmac.compare_digest(c["token_hash"], h):
        raise _invalida()
    vencida_paga = c["plano"] != "demo" and c["expira_em"] <= agora
    if c["revogada_em"] is not None:
        if c["motivo_revogacao"] != "rotacao" or vencida_paga:
            raise _invalida()
        # 2) rotacionada: dentro da graça, 401 sem efeito; fora dela, é reuso.
        if agora - c["revogada_em"] > GRACA_ROTACAO:
            _reuso(banco, c, agora)
        raise _invalida()
    if vencida_paga or c["ap_liberado_em"] is not None:
        raise _invalida()
    av = avaliar(banco, c["usuario_id"], agora)
    if av.motivo == "conta_inexistente":
        raise _invalida()
    # 3) conta suspensa
    if av.motivo == "conta_suspensa":
        raise ErroDeNegocio(403, "conta_suspensa", MSG_SUSPENSA)
    # 4) Demo encerrado/vencido (a data é a do fim, em horário de Brasília). Com o Demo desligado, ou com o plano pago
    #    valendo, a resposta correta é outra (5 ou 6): não se diz "terminou em" quando não terminou ou quando a pessoa já assinou.
    if c["plano"] == "demo" and av.efetivo is None and av.demo_encerrado and get_settings().demo_habilitado:
        raise ErroDeNegocio(
            403, "demo_encerrado",
            f"Seu Demo da Órbita terminou em {_brasilia(av.demo_termina_em)}. Para continuar, escolha um plano em orbitafiscal.com.br/planos.",
        )
    # 5) sem plano efetivo (atraso, cancelado, reembolsado, em análise, pendente)
    if av.efetivo is None:
        raise ErroDeNegocio(403, "sem_acesso", _texto_sem_acesso(av.status_assinatura))
    # 6) o plano mudou desde a emissão
    if av.efetivo.plano != c["plano"]:
        raise ErroDeNegocio(401, "token_desatualizado", MSG_DESATUALIZADA)
    return c, av


def validar(banco: Banco, token: str, ia: str | None, agora: float | None = None) -> dict:
    """POST /plugin/acesso (servidor MCP). Passos 1 a 6 em `_conferir`; 7) atualiza `ultimo_uso` (no máximo 1x por 60 s),
    conta a pergunta (`registrar_conexao`, que segue alimentando `plugin_conexoes` e `plugin_uso_ia`) e devolve
    `{plano, recursos, expira_em, aparelho_id}` (sem e-mail, sem nome)."""
    from app.servicos.plugin import registrar_conexao

    agora = _agora(agora)
    c, _ = _conferir(banco, token, agora)
    if c["ap_ultimo_uso"] is None or c["ap_ultimo_uso"] < agora - ULTIMO_USO_PASSO:
        banco.executar("UPDATE plugin_aparelhos SET ultimo_uso = ? WHERE id = ?", agora, c["aparelho_id"])
    registrar_conexao(banco, c["usuario_id"], ia)
    return {"plano": c["plano"], "recursos": dict(RECURSOS[c["plano"]]), "expira_em": c["expira_em"], "aparelho_id": c["aparelho_id"]}


def renovar(banco: Banco, token: str, agora: float | None = None) -> dict:
    """POST /plugin/credenciais/renovar (servidor MCP). Confere como `validar` (passos 1 a 6); na MESMA transação revoga a
    antiga (`motivo='rotacao'`, só se ainda estiver viva) e grava a nova no mesmo aparelho, com o plano efetivo ATUAL.
    Devolve `{token, expira_em}`; o token novo sai uma única vez (resposta perdida = nova autorização)."""
    agora = _agora(agora)
    c, av = _conferir(banco, token, agora)
    plano = av.efetivo.plano  # type: ignore[union-attr]
    novo = secrets.token_urlsafe(32)
    expira = _expira_em(av.efetivo, agora)  # type: ignore[arg-type]
    resultado = "ok"
    with transacao(banco) as con:
        n = con.execute(
            "UPDATE plugin_credenciais SET revogada_em = ?, motivo_revogacao = 'rotacao' WHERE token_hash = ? AND revogada_em IS NULL",
            (agora, c["token_hash"]),
        ).rowcount
        if n == 1:
            con.execute(
                "INSERT INTO plugin_credenciais (token_hash, aparelho_id, usuario_id, plano, emitida_em, expira_em) VALUES (?, ?, ?, ?, ?, ?)",
                (_hash(novo), c["aparelho_id"], c["usuario_id"], plano, agora, expira),
            )
        else:  # outra renovação (ou uma revogação) passou na frente entre a conferência e esta escrita
            atual = con.execute("SELECT revogada_em, motivo_revogacao FROM plugin_credenciais WHERE token_hash = ?", (c["token_hash"],)).fetchone()
            if atual and atual[1] == "rotacao":
                resultado = "andamento" if agora - atual[0] <= GRACA_ROTACAO else "reuso"
            else:
                resultado = "invalida"
    if resultado == "andamento":
        raise ErroDeNegocio(409, "renovacao_em_andamento", "Esta credencial acabou de ser renovada. Use a nova.")
    if resultado == "reuso":
        _reuso(banco, c, agora)
    if resultado != "ok":
        raise _invalida()
    return {"token": novo, "expira_em": expira}


# ---------- desconectar, revogar, liberar parados, limpar ----------
def liberar_aparelho(banco: Banco, ator: Ator, usuario_id: str, aparelho_id: str, agora: float | None = None) -> None:
    """DELETE /plugin/aparelhos/{id}. Dono: `WHERE id = ? AND usuario_id = ?`; de outra conta, inexistente ou já liberado,
    a mesma resposta 404 `aparelho_inexistente` (e a conferência do dono vem ANTES do limite, para o 429 não servir de
    oráculo de ids). O cliente tem 3 desconexões em 30 dias (`plugin_liberacoes`, no banco: vale entre processos); a equipe
    não tem limite e não gasta o do cliente. Revoga a credencial e libera a vaga na mesma transação."""
    ator.pode_agir_sobre(usuario_id)
    agora = _agora(agora)
    cliente = ator.tipo == "cliente"
    motivo = "cliente" if cliente else "equipe"
    if not isinstance(aparelho_id, str) or len(aparelho_id) > 64:
        raise ErroDeNegocio(404, "aparelho_inexistente", MSG_APARELHO_INEXISTENTE)
    with transacao(banco) as con:
        if not con.execute(
            "SELECT 1 FROM plugin_aparelhos WHERE id = ? AND usuario_id = ? AND liberado_em IS NULL", (aparelho_id, usuario_id)
        ).fetchone():
            raise ErroDeNegocio(404, "aparelho_inexistente", MSG_APARELHO_INEXISTENTE)
        if cliente:
            feitas = con.execute(
                "SELECT COUNT(*) FROM plugin_liberacoes WHERE usuario_id = ? AND quando > ?", (usuario_id, agora - LIBERACOES_JANELA)
            ).fetchone()[0]
            if feitas >= LIBERACOES_MAX:
                raise ErroDeNegocio(429, "muitas_desconexoes", MSG_DESCONEXOES)
        _liberar(con, [aparelho_id], motivo, motivo, agora)
        if cliente:
            con.execute("INSERT INTO plugin_liberacoes (usuario_id, quando) VALUES (?, ?)", (usuario_id, agora))
    registrar(banco, ator, usuario_id, "desconectou_aparelho", {"aparelho": aparelho_id})


def revogar_tudo(banco: Banco, usuario_id: str, motivo: str, agora: float | None = None, ator: Ator | None = None) -> int:
    """Libera todos os aparelhos vivos da conta e revoga as credenciais. `motivo` em `MOTIVOS_REVOGAR_TUDO` (senão
    `ValueError`, sem tocar em nada). Devolve quantos liberou; só registra (`revogou_aparelhos`) quando houve efeito.
    Usada por: fim do Demo, exclusão da conta (B4: `contas.excluir`) e a equipe."""
    if motivo not in MOTIVOS_REVOGAR_TUDO:
        raise ValueError("motivo de revogação desconhecido")
    agora = _agora(agora)
    with transacao(banco) as con:
        ids = [r[0] for r in con.execute("SELECT id FROM plugin_aparelhos WHERE usuario_id = ? AND liberado_em IS NULL", (usuario_id,))]
        n = _liberar(con, ids, motivo, motivo, agora)
    if n:
        registrar(banco, ator or Ator.sistema("acesso_plugin"), usuario_id, "revogou_aparelhos", {"quantos": n, "motivo": motivo})
    return n


def liberar_parados(banco: Banco, agora: float | None = None) -> dict:
    """Rotina diária (DN-05): aparelho sem pergunta há MAIS de 30 dias (ou nunca usado e conectado há mais de 30 dias) é
    liberado, com histórico e e-mail ao titular. Idempotente (a condição vai no UPDATE: duas rotinas ao mesmo tempo
    liberam e avisam uma vez só). Não gasta o limite de desconexões do cliente."""
    agora = _agora(agora)
    corte = agora - APARELHO_PARADO_DIAS * DIA
    candidatos = banco.todos(
        "SELECT id, usuario_id, nome FROM plugin_aparelhos WHERE liberado_em IS NULL AND COALESCE(ultimo_uso, conectado_em) < ?", corte
    )
    liberados = 0
    for c in candidatos:
        with transacao(banco) as con:
            n = con.execute(
                "UPDATE plugin_aparelhos SET liberado_em = ?, motivo_liberacao = 'parado'"
                " WHERE id = ? AND liberado_em IS NULL AND COALESCE(ultimo_uso, conectado_em) < ?",
                (agora, c["id"], corte),
            ).rowcount
            if n == 1:
                con.execute(
                    "UPDATE plugin_credenciais SET revogada_em = ?, motivo_revogacao = 'parado' WHERE aparelho_id = ? AND revogada_em IS NULL",
                    (agora, c["id"]),
                )
        if n == 1:
            liberados += 1
            registrar(banco, Ator.sistema("acesso_plugin"), c["usuario_id"], "aparelho_liberado_por_inatividade", {"dias": APARELHO_PARADO_DIAS})
            _avisar(
                banco, c["usuario_id"], "aparelho_parado", "Uma conexão da Órbita foi desconectada por falta de uso",
                f"Olá,\n\nA conexão \"{c['nome']}\" ficou {APARELHO_PARADO_DIAS} dias sem uso e foi desconectada para liberar a vaga. "
                "Para usá-la de novo, conecte a Órbita outra vez.\n\nEquipe Órbita\n",
            )
    return {"liberados": liberados}


def limpar(banco: Banco, agora: float | None = None) -> dict:
    """Limpeza (RF-C05), chamada pela rotina de limpeza (B4): apaga conexões liberadas e credenciais mortas (revogadas ou
    vencidas) há mais de 90 dias e as desconexões fora da janela de 30 dias. Conexão viva nunca é apagada. Idempotente."""
    agora = _agora(agora)
    corte = agora - GUARDA_DIAS * DIA
    with transacao(banco) as con:
        creds = con.execute(
            "DELETE FROM plugin_credenciais WHERE (revogada_em IS NOT NULL AND revogada_em < ?) OR expira_em < ?"
            " OR aparelho_id IN (SELECT id FROM plugin_aparelhos WHERE liberado_em IS NOT NULL AND liberado_em < ?)",
            (corte, corte, corte),
        ).rowcount
        aparelhos = con.execute("DELETE FROM plugin_aparelhos WHERE liberado_em IS NOT NULL AND liberado_em < ?", (corte,)).rowcount
        liberacoes = con.execute("DELETE FROM plugin_liberacoes WHERE quando < ?", (agora - LIBERACOES_JANELA,)).rowcount
    return {"aparelhos": aparelhos, "credenciais": creds, "liberacoes": liberacoes}
