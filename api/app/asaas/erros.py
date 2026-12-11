"""Frases fixas para os erros do Asaas (PLAN-015 C4, D-F).

O texto de um erro do Asaas (ou de um proxy no caminho) NUNCA vai para a resposta da API nem para o log: só o código, que precisa
ter cara de código, vira uma frase do mapa fechado abaixo; o resto recebe a frase genérica. [Lista de códigos a confirmar no sandbox, PLAN-016.]
"""
from __future__ import annotations

import re

FRASE_GENERICA = "Não foi possível concluir com o meio de pagamento agora. Tente de novo em instantes."

FRASES: dict[str, str] = {
    "invalid_creditCard": "Transação não autorizada. Verifique os dados do cartão de crédito e tente novamente.",
    "invalid_creditCardHolderInfo": "Confira os dados do titular do cartão e tente de novo.",
    "invalid_cpfCnpj": "O CPF ou CNPJ informado é inválido.",
    "invalid_billingType": "Forma de pagamento inválida.",
    "invalid_value": "O valor da cobrança é inválido.",
    "invalid_cycle": "A periodicidade da cobrança é inválida.",
    "invalid_action": "Esta ação não é permitida para o estado atual da cobrança.",
    "not_found": "Registro não encontrado no meio de pagamento.",
}

_CODIGO_BOM = re.compile(r"[A-Za-z0-9_.-]{1,64}")


def codigo_valido(codigo: object) -> bool:
    return isinstance(codigo, str) and _CODIGO_BOM.fullmatch(codigo) is not None


def frase_do_codigo(codigo: str) -> str:
    return FRASES.get(codigo, FRASE_GENERICA)
