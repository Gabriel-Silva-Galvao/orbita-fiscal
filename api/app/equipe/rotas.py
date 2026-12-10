"""Rotas de identidade da API da equipe, `/equipe/v1` (PLAN-010 F1-T6; contrato na seção 6; RF-12 a RF-15, RF-18).

Rotas finas: validam a entrada (pydantic, `extra="forbid"`) e chamam `servicos/identidade_equipe.py`, que levanta
`ErroDeNegocio` (o app da equipe a transforma em `{"detail": {codigo, mensagem}}`). A área vem do `Origin` (login e logout) ou
da SESSÃO no servidor (reautenticação e `/eu`), nunca do corpo. O token só viaja no cookie `__Host-orbita_<area>`
(`HttpOnly`, sempre `Secure`, `SameSite=Strict`, `Path=/`, sem `Domain` e sem `Max-Age`), nunca no corpo da resposta.
O IP vem da conexão (`ip_do_cliente`; `X-Forwarded-For` não é lido, SEC-030).
"""
from __future__ import annotations

from typing import Literal

from fastapi import Depends, FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth import aparelho, ip_do_cliente
from app.equipe.sessao import COOKIE, MAXIMO_SEGUNDOS, OCIOSA_SEGUNDOS, area_do_pedido, exige
from app.servicos import identidade_equipe, permissoes
from app.servicos.base import Ator

P = "/equipe/v1"
CODIGO_6 = r"^[0-9]{6}$"  # ASCII de propósito (`\d` do Unicode aceitaria outros algarismos)


def _utf8(valor: str | None) -> str | None:
    """Texto com surrogate solto não vira UTF-8: quebraria o scrypt e o hash DEPOIS de a tentativa ser reservada (C16)."""
    if valor is not None:
        try:
            valor.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("texto inválido") from None
    return valor


class EntradaLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=254)
    senha: str = Field(max_length=128)
    codigo: str | None = Field(default=None, pattern=CODIGO_6)
    recuperacao: str | None = Field(default=None, max_length=24)

    texto_utf8 = field_validator("email", "senha", "recuperacao")(_utf8)

    @model_validator(mode="after")
    def _um_so(self) -> "EntradaLogin":
        if (self.codigo is None) == (self.recuperacao is None):
            raise ValueError("informe o código do app OU um código de recuperação")
        return self


class EntradaReautenticacao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    senha: str = Field(max_length=128)
    codigo: str = Field(pattern=CODIGO_6)

    texto_utf8 = field_validator("senha")(_utf8)


class EntradaTrocaDeArea(BaseModel):
    # PLAN-014 C8 (D-12): só o destino. QUEM pode ir para o `admin` e a área de origem o servidor decide (sessão e banco), nunca o corpo.
    model_config = ConfigDict(extra="forbid")

    destino: Literal["suporte", "admin"]


class EntradaResgate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bilhete: str = Field(min_length=1, max_length=64)

    texto_utf8 = field_validator("bilhete")(_utf8)


def _definir_cookie(resp: Response, area: str, token: str) -> None:
    resp.set_cookie(COOKIE[area], token, httponly=True, secure=True, samesite="strict", path="/")  # sem domain, sem max_age


def _expirar_cookie(resp: Response, area: str) -> None:
    resp.delete_cookie(COOKIE[area], path="/", secure=True, httponly=True, samesite="strict")


def instalar_rotas(app: FastAPI) -> None:
    """Registra as rotas DIRETO no app (sem `include_router`): no FastAPI 0.162 as rotas de um roteador incluído ficam
    aninhadas em `app.routes` e as varreduras dos testes (`test_equipe_rotas`) não as enxergariam."""
    r = app

    @r.post(P + "/sessao")
    def entrar(req: Request, corpo: EntradaLogin, resp: Response):
        """Login em uma requisição (DN-04): e-mail + senha + (código do app OU código de recuperação)."""
        area = area_do_pedido(req)
        res = identidade_equipe.entrar(
            req.app.state.banco, email=corpo.email, senha=corpo.senha, codigo=corpo.codigo, recuperacao=corpo.recuperacao,
            area=area, ip=ip_do_cliente(req), aparelho=aparelho(req.headers.get("user-agent", "")),
        )
        _definir_cookie(resp, res.area, res.token)
        saida = {"id": res.equipe_id, "nome": res.nome, "papel": res.papel, "area": res.area,
                 "expira_em": res.expira_em, "ociosa_ate": res.ociosa_ate}
        if res.codigos_restantes is not None:
            saida["codigos_restantes"] = res.codigos_restantes
        return saida

    @r.delete(P + "/sessao", status_code=204)
    def sair(req: Request):
        """Logout. Público: o cookie é opcional e a resposta é sempre 204 (idempotente). Só encerra a sessão DA ÁREA do pedido."""
        area = area_do_pedido(req)
        identidade_equipe.sair(
            req.app.state.banco, req.cookies.get(COOKIE[area]), area=area, ip=ip_do_cliente(req),
            aparelho=aparelho(req.headers.get("user-agent", "")),
        )
        resp = Response(status_code=204)
        _expirar_cookie(resp, area)
        return resp

    @r.post(P + "/sessao/area")
    def pedir_troca_de_area(req: Request, corpo: EntradaTrocaDeArea, ator: Ator = Depends(exige("trocar_area"))):
        """PLAN-014 C8 (D-12): pede o bilhete de uso único (60 s) para abrir a OUTRA área com o mesmo login. A área de origem é a da
        SESSÃO; o servidor confere papel (relido) e `ADMIN_IPS` para o `admin`. O bilhete só volta aqui, em claro, uma vez."""
        return identidade_equipe.pedir_troca(req.app.state.banco, req.state.sessao_equipe, corpo.destino, ip_do_cliente(req))

    @r.post(P + "/sessao/area/resgate")
    def resgatar_troca_de_area(req: Request, corpo: EntradaResgate, resp: Response):
        """PLAN-014 C8 (D-12): PÚBLICA por desenho (a área de destino ainda não tem cookie): quem autentica é o bilhete no corpo. A área é a do
        `Origin` e tem de ser a do bilhete. Resposta como a do login, com o cookie `__Host-` da área aberta; toda falha é 403 `troca_recusada`."""
        area = area_do_pedido(req)
        res = identidade_equipe.resgatar(
            req.app.state.banco, bilhete=corpo.bilhete, area=area, ip=ip_do_cliente(req), aparelho=aparelho(req.headers.get("user-agent", "")),
        )
        _definir_cookie(resp, res.area, res.token)
        return {"id": res.equipe_id, "nome": res.nome, "papel": res.papel, "area": res.area,
                "expira_em": res.expira_em, "ociosa_ate": res.ociosa_ate}

    @r.post(P + "/sessao/reautenticar")
    def reautenticar(req: Request, corpo: EntradaReautenticacao, resp: Response, ator: Ator = Depends(exige("reautenticar"))):
        """Senha + código do app de novo. Troca o token (cookie novo) e grava `reauth_ate`. A área é a da SESSÃO no servidor
        (C08): `exige` só entrega sessões da área do pedido, e o serviço lê a área da linha da sessão."""
        res = identidade_equipe.reautenticar(
            req.app.state.banco, token=req.cookies.get(COOKIE[ator.area], ""), senha=corpo.senha, codigo=corpo.codigo,
            ip=ip_do_cliente(req), aparelho=aparelho(req.headers.get("user-agent", "")),
        )
        _definir_cookie(resp, ator.area, res.token)
        return {"reauth_ate": res.reauth_ate}

    @r.get(P + "/eu")
    def eu(req: Request, ator: Ator = Depends(exige("ver_propria_sessao"))):
        s = req.state.sessao_equipe
        return {
            "id": ator.id, "nome": s["nome"], "papel": ator.papel, "area": ator.area,
            "expira_em": s["criada_em"] + MAXIMO_SEGUNDOS, "ociosa_ate": s["ultimo_uso"] + OCIOSA_SEGUNDOS,
            "reauth_ate": s["reauth_ate"],
            "acoes": [a for a in permissoes.ACOES if permissoes.pode(ator.papel, ator.area, a)],
        }

