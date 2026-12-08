"""Number cleaning: SAP European decimals, Excel prices (sometimes text), 'Per' values.

Money is always decimal.Decimal, never float (floats are converted via repr so
0.5602 stays exactly 0.5602)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .ids import strip

CURRENCIES = {"MYR", "USD", "EUR", "CNY"}


def eu_decimal(text) -> Decimal | None:
    """SAP European number: '1.000' -> 1000, '0,70012' -> 0.70012, '3,45-' -> -3.45
    (SAP writes the minus sign AFTER the number)."""
    s = strip(text)
    if not s:
        return None
    if s.endswith("-"):
        s = "-" + s[:-1]
    s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"not a European number: {text!r}") from exc


@dataclass
class ParsedPrice:
    value: Decimal | None
    raw: str
    kind: str  # number | text-with-currency | text-number | blank | unparsed
    currency_in_text: str | None = None


_CUR_NUM = re.compile(r"^([A-Z]{3})\s*([0-9]+(?:\.[0-9]+)?)$")


def excel_price(value) -> ParsedPrice:
    """A price cell: a number, or text like 'CNY 3.74'."""
    if value is None or strip(value) == "":
        return ParsedPrice(None, "", "blank")
    if isinstance(value, bool):
        return ParsedPrice(None, str(value), "unparsed")
    if isinstance(value, (int, float)):
        return ParsedPrice(Decimal(repr(value)), repr(value), "number")
    if isinstance(value, Decimal):
        return ParsedPrice(value, str(value), "number")
    s = strip(value)
    m = _CUR_NUM.match(s)
    if m:
        return ParsedPrice(Decimal(m.group(2)), s, "text-with-currency", m.group(1))
    try:
        return ParsedPrice(Decimal(s), s, "text-number")
    except InvalidOperation:
        return ParsedPrice(None, s, "unparsed")


def excel_per(value) -> tuple[int | None, str]:
    """'Per' / 'UOM Qty' cell: 1, 100, 1000, or the text 'pc' (= per 1 piece)."""
    s = strip(value)
    if s == "":
        return None, "blank"
    if s.lower() in {"pc", "pcs", "ea"}:
        return 1, "text-pc"
    try:
        return int(Decimal(s)), "number"
    except (InvalidOperation, ValueError):
        return None, "unparsed"


def quantize(x: Decimal, places: int) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def round2(x: Decimal) -> Decimal:
    return quantize(x, 2)


def round4(x: Decimal) -> Decimal:
    return quantize(x, 4)


def round5(x: Decimal) -> Decimal:
    return quantize(x, 5)
