"""Conferência de campos que o OCR costuma errar: CNPJ, CPF, datas e valores em reais.

Não corrige nada: só aponta o trecho para revisão humana. Um documento com CNPJ de dígito
verificador inválido pode ser um erro de leitura ou um erro do próprio documento.
"""

from __future__ import annotations

import re
from datetime import date

_CNPJ = re.compile(r"(?<![\d./-])\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?![\d])")
_CPF = re.compile(r"(?<![\d./-])\d{3}\.\d{3}\.\d{3}-\d{2}(?![\d])")
_DATE = re.compile(r"(?<![\d./])(\d{1,2})([/.])(\d{1,2})\2(\d{4})(?![\d])")
_MONEY = re.compile(r"R\$\s*([\d.,]*\d)")
_MONEY_OK = re.compile(r"^(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?$")


def _digit(nums: list[int], weights: list[int]) -> int:
    rest = sum(n * w for n, w in zip(nums, weights, strict=True)) % 11
    return 0 if rest < 2 else 11 - rest


def valid_cnpj(text: str) -> bool:
    d = [int(c) for c in text if c.isdigit()]
    if len(d) != 14 or len(set(d)) == 1:
        return False
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6, *w1]
    return d[12] == _digit(d[:12], w1) and d[13] == _digit(d[:13], w2)


def valid_cpf(text: str) -> bool:
    d = [int(c) for c in text if c.isdigit()]
    if len(d) != 11 or len(set(d)) == 1:
        return False
    return d[9] == _digit(d[:9], list(range(10, 1, -1))) and d[10] == _digit(
        d[:10], list(range(11, 1, -1))
    )


def check(text: str) -> list[dict]:
    """Lista de problemas: {"kind", "text", "reason"}."""
    issues: list[dict] = []

    def add(kind: str, found: str, reason: str) -> None:
        issues.append({"kind": kind, "text": found, "reason": reason})

    for m in _CNPJ.finditer(text):
        if not valid_cnpj(m.group()):
            add("cnpj", m.group(), "dígito verificador inválido")
    for m in _CPF.finditer(text):
        if not valid_cpf(m.group()):
            add("cpf", m.group(), "dígito verificador inválido")
    for m in _DATE.finditer(text):
        day, month, year = int(m.group(1)), int(m.group(3)), int(m.group(4))
        try:
            date(year, month, day)
            ok = 1900 <= year <= 2100
        except ValueError:
            ok = False
        if not ok:
            add("data", m.group(), "data inexistente")
    for m in _MONEY.finditer(text):
        if not _MONEY_OK.match(m.group(1)):
            add("valor", m.group(), "formato de valor em reais inválido")
    return issues
