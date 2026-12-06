"""Normalização e validação de CNPJ (função única, reutilizável).

Nunca expõe o CNPJ completo: use ``mascarar`` em logs e mensagens.
"""

from __future__ import annotations

import re

_PESOS_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PESOS_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


def normalizar(valor: object) -> str:
    """Remove máscara/espaços e devolve 14 dígitos (zeros à esquerda preservados)."""
    return re.sub(r"\D", "", str(valor or ""))


def _digito(base: str, pesos: tuple[int, ...]) -> str:
    total = sum(int(digito) * peso for digito, peso in zip(base, pesos))
    resto = total % 11
    return "0" if resto < 2 else str(11 - resto)


def valido(valor: object) -> bool:
    """Valida comprimento, não-zerado e ambos os dígitos verificadores."""
    cnpj = normalizar(valor)
    if len(cnpj) != 14 or not cnpj.isdigit():
        return False
    if len(set(cnpj)) == 1:
        return False
    return _digito(cnpj[:12], _PESOS_1) + _digito(cnpj[:12] + _digito(cnpj[:12], _PESOS_1), _PESOS_2) == cnpj[12:]


def motivo_invalido(valor: object) -> str:
    """Motivo curto, seguro para logs (sem o valor)."""
    cnpj = normalizar(valor)
    if len(cnpj) != 14:
        return f"comprimento invalido ({len(cnpj)} digitos, esperado 14)"
    if not cnpj.isdigit():
        return "contem caracteres nao numericos"
    if len(set(cnpj)) == 1:
        return "CNPJ todo zerado/constante"
    return "digito verificador (DV) invalido"


def mascarar(valor: object) -> str:
    """Máscara segura para logs: 12.***.***/0001-**."""
    cnpj = normalizar(valor)
    if len(cnpj) != 14:
        return "***"
    return f"{cnpj[:2]}.***.***/{cnpj[8:12]}-**"
