"""Matriz de permissões da equipe: ação × papel × área (DESIGN 2.2; PLAN-010 seção 7, D-01/D-02).

Puro: sem FastAPI e sem banco. A dependência `exige(acao)` das rotas (F1-T6) e os serviços da Fase 2 usam este módulo.
Nega por padrão: ação, papel ou área desconhecidos (ou que não sejam texto) nunca passam.

Decisões de representação:
- "Só no reembolso" (`ver_plugin_uso` para Financeiro e Admin em `suporte.`): a ação geral `ver_plugin_uso` NÃO
  libera esses papéis; existe uma sub-ação separada, `ver_plugin_uso_no_reembolso`, que libera Financeiro e Admin em
  `suporte.` (e Admin em `admin.`). Quem chama a tela de reembolso pede a sub-ação; qualquer outro lugar pede a geral
  e é negado. Assim a condição é uma chave testável e não um texto livre.
- "Por ação" (`equipe_auditoria_seguranca_painel`): uma só linha, só Admin em `admin.`, com o mais restrito dos
  dois campos (reauth sim, motivo obrigatório). Ações mais leves dessa família (por exemplo só ver o painel) exigem
  uma sub-ação nova, acrescentada por um plano novo; até lá vale o rigor máximo. O PLAN-014 (D-16) acrescentou duas:
  `ver_auditoria` e `conferir_cadeia_auditoria` (leituras, sem reauth nem motivo, só Admin em `admin.`).
- Na área `admin.` só o papel `admin` entra (Suporte e Financeiro não entram), e `decidir_reembolso` não vale lá:
  o Admin em `admin.` recebe um link para o `suporte.` (D-01).
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Mapping

from .base import Ator, ErroDeNegocio

PAPEIS = frozenset({"suporte", "financeiro", "admin"})
AREAS = frozenset({"suporte", "admin"})

Motivo = Literal["nao", "obrigatorio"]


@dataclass(frozen=True, eq=False)
class Regra:
    """Uma ação da matriz: quem pode em cada área, se exige confirmação (D-15: senha + código do app no corpo da própria ação, sem janela;
    antes, "reautenticação recente") e se exige motivo (no corpo, D-08)."""

    papeis_por_area: Mapping[str, frozenset[str]]
    reauth: bool
    motivo: Motivo


def _regra(suporte: set[str] | None, admin: set[str] | None, reauth: bool, motivo: Motivo) -> Regra:
    papeis = {"suporte": frozenset(suporte or ()), "admin": frozenset(admin or ())}
    return Regra(MappingProxyType(papeis), reauth, motivo)


_TODOS = {"suporte", "financeiro", "admin"}
_FIN_ADM = {"financeiro", "admin"}
_ADM = {"admin"}

ACOES: Mapping[str, Regra] = MappingProxyType(
    {
        # Identidade: todos, nas duas áreas.
        "ver_propria_sessao": _regra(_TODOS, _ADM, False, "nao"),
        "sair": _regra(_TODOS, _ADM, False, "nao"),
        "reautenticar": _regra(_TODOS, _ADM, False, "nao"),
        # Leituras básicas (auditadas, mas sem motivo digitado, D-05).
        "buscar_cliente": _regra(_TODOS, _ADM, False, "nao"),
        "ver_ficha_resumida": _regra(_TODOS, _ADM, False, "nao"),
        "ver_plugin_resumo": _regra(_TODOS, _ADM, False, "nao"),
        # Perguntas e dias de uso: geral só Admin em admin.; no reembolso, também Financeiro/Admin em suporte.
        "ver_plugin_uso": _regra(None, _ADM, False, "nao"),
        "ver_plugin_uso_no_reembolso": _regra(_FIN_ADM, _ADM, False, "nao"),
        "ver_documento_inteiro": _regra(None, _ADM, True, "obrigatorio"),
        "ver_assinatura_faturas": _regra(_FIN_ADM, _ADM, False, "nao"),
        "chamados_ler_responder": _regra(_TODOS, _ADM, False, "nao"),
        # PLAN-014 C6 (D-15): passou a exigir confirmação (senha + código do app no corpo da própria ação); era sem reauth.
        "encerrar_sessoes_cliente": _regra(_TODOS, _ADM, True, "obrigatorio"),
        # Reembolso vive no suporte.; no admin. nem o Admin decide (D-01).
        # PLAN-012 Q-01: ler a fila e o detalhe (leitura auditada, sem reauth nem motivo). Só no `suporte.`, mesma regra de área.
        "ver_reembolsos": _regra(_FIN_ADM, None, False, "nao"),
        "decidir_reembolso": _regra(_FIN_ADM, None, True, "obrigatorio"),
        "suspender_reativar_apagar": _regra(None, _ADM, True, "obrigatorio"),
        "equipe_auditoria_seguranca_painel": _regra(None, _ADM, True, "obrigatorio"),
        # PLAN-014 C3 (MD-2, D-G): o CPF/CNPJ mascarado na ficha sai do Suporte (Financeiro e Admin em suporte., Admin em admin.);
        # a situação de pagamento (`quitacao`: situação, próxima cobrança, último pagamento e faturas só com datas) é só do Suporte.
        "ver_documento_mascarado": _regra(_FIN_ADM, _ADM, False, "nao"),
        "ver_quitacao": _regra({"suporte"}, None, False, "nao"),
        # PLAN-014 C4 (D-16, D-H): as sub-ações leves da família `equipe_auditoria_seguranca_painel` que o comentário do topo previa.
        # Ler a lista da auditoria e conferir a cadeia são leituras: só Admin no `admin.`, sem reauth e sem motivo (D-15), mas auditadas (D-05).
        "ver_auditoria": _regra(None, _ADM, False, "nao"),
        "conferir_cadeia_auditoria": _regra(None, _ADM, False, "nao"),
        # PLAN-014 C8 (D-12): pedir o bilhete de troca de área. Todos, nas duas áreas, sem confirmação nem motivo; QUEM pode ir para o `admin.` é
        # decidido pelo serviço (papel relido do banco + `ADMIN_IPS`), não por esta linha.
        "trocar_area": _regra(_TODOS, _ADM, False, "nao"),
    }
)


def pode(papel: object, area: object, acao: object) -> bool:
    """True só se a matriz libera a ação para o papel na área. Qualquer valor desconhecido ou que não seja texto: False."""
    if not (isinstance(papel, str) and isinstance(area, str) and isinstance(acao, str)):
        return False
    regra = ACOES.get(acao)
    if regra is None or papel not in PAPEIS or area not in AREAS:
        return False
    return papel in regra.papeis_por_area.get(area, frozenset())


def _negar() -> ErroDeNegocio:
    # Mensagem única: não diz se faltou papel, área ou se a ação existe.
    return ErroDeNegocio(403, "sem_permissao", "Você não tem permissão para esta ação.")


def conferir(ator: Ator, acao: str) -> Regra:
    """Garante que o `ator` da equipe, com área, pode a `acao`. Devolve a `Regra` para o chamador aplicar reauth e
    motivo. Pronta para a Fase 2; os serviços atuais não a chamam. Cliente, sistema e equipe sem área ou papel: 403."""
    if ator.tipo != "equipe" or not pode(ator.papel, ator.area, acao):
        raise _negar()
    return ACOES[acao]


def _conferir_papel_conhecido(papel: object) -> None:
    if not isinstance(papel, str) or papel not in PAPEIS:
        raise ErroDeNegocio(422, "papel_invalido", "Esse papel não existe.")


def _ultimo_admin(papel_atual_alvo: str, admins_ativos: int) -> bool:
    # Contagem inconsistente (< 1) conta como "último": na dúvida, nega.
    return papel_atual_alvo == "admin" and admins_ativos <= 1


def conferir_mudanca_de_papel(
    ator: Ator, alvo_id: str, novo_papel: object, papel_atual_alvo: str, admins_ativos: int
) -> None:
    """Regras puras da troca de papel: ninguém muda o próprio papel; não rebaixar o último Admin ativo.

    Recebe os dados já lidos (papel atual do alvo e quantos Admins ativos existem) em vez de um `Banco`: a função
    fica sem I/O e testável, e a rota da Fase 3 lê esses números na mesma transação da mudança. A permissão de
    quem pede (`conferir(ator, ...)`) é conferida à parte pelo chamador."""
    if ator.id == alvo_id:
        raise ErroDeNegocio(403, "proprio_papel", "Ninguém muda o próprio papel.")
    _conferir_papel_conhecido(novo_papel)
    if novo_papel != "admin" and _ultimo_admin(papel_atual_alvo, admins_ativos):
        raise ErroDeNegocio(409, "ultimo_admin", "É preciso manter pelo menos um Admin ativo.")


def conferir_remocao(ator: Ator, alvo_id: str, papel_atual_alvo: str, admins_ativos: int) -> None:
    """Regras puras da remoção de uma pessoa da equipe: não remover a si mesma nem o último Admin ativo."""
    if ator.id == alvo_id:
        raise ErroDeNegocio(403, "proprio_papel", "Ninguém remove a si mesmo.")
    if _ultimo_admin(papel_atual_alvo, admins_ativos):
        raise ErroDeNegocio(409, "ultimo_admin", "É preciso manter pelo menos um Admin ativo.")
