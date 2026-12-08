"""Low-level value parsers shared by every reader.

Rule (docs/phase1/data_issues.md): a value with one fixed meaning is fixed here;
a value that could mean two things is returned with a flag, never guessed silently.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

YELLOW = "FFF2CC"  # "no reply yet from supplier"
GREY_HEADER = "D9D9D9"

CURRENCIES = {"MYR", "USD", "EUR", "CNY"}


def strip(value) -> str:
    """str() of a cell value with outer whitespace removed; None -> ''."""
    if value is None:
        return ""
    return str(value).strip()


def strip_zeros(sap_id: str) -> str:
    """'000000000000200001' -> '200001' (SAP IDs carry leading zeros)."""
    s = strip(sap_id)
    return s.lstrip("0") or "0"


def eu_decimal(text: str) -> Decimal | None:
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
    except InvalidOperation as exc:  # pragma: no cover - surfaced by profiling
        raise ValueError(f"not a European number: {text!r}") from exc


def sap_date(text: str) -> date | None:
    """'31.12.9999' -> date(9999,12,31) (means: no end date)."""
    s = strip(text)
    if not s:
        return None
    return datetime.strptime(s, "%d.%m.%Y").date()


def inverted_date(gdatu: str) -> date:
    """SAP TCURR GDATU: 99999999 - yyyymmdd. '79759898' -> 2024-01-01."""
    return datetime.strptime(str(99999999 - int(gdatu)), "%Y%m%d").date()


@dataclass
class ParsedDate:
    value: date | None
    raw: str
    kind: str  # excel | dd-Mon-yy | slash | blank | unparsed
    ambiguous: bool = False  # slash date where dd/mm and mm/dd are both valid and differ


_MON = re.compile(r"^\d{1,2}-[A-Za-z]{3}-\d{2}$")
_SLASH = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def excel_date(value) -> ParsedDate:
    """Mixed date cells: real Excel dates, '01-Jan-27', '01/10/2025'.

    Slash dates are read as dd/mm/yyyy (Malaysian convention; the sheets' own
    'Updated: 01/12/2026' matches the SAP run date 01.12.2026). When both parts
    are <= 12 and differ, the date is also flagged ambiguous so it can be
    confirmed against SAP (scripts/check_sap_vs_pricelist.py).
    """
    if value is None or strip(value) == "":
        return ParsedDate(None, "", "blank")
    if isinstance(value, datetime):
        return ParsedDate(value.date(), value.isoformat(), "excel")
    if isinstance(value, date):
        return ParsedDate(value, value.isoformat(), "excel")
    s = strip(value)
    if _MON.match(s):
        return ParsedDate(datetime.strptime(s, "%d-%b-%y").date(), s, "dd-Mon-yy")
    m = _SLASH.match(s)
    if m:
        a, b, y = map(int, m.groups())
        ambiguous = a <= 12 and b <= 12 and a != b
        return ParsedDate(date(y, b, a), s, "slash", ambiguous)
    return ParsedDate(None, s, "unparsed")


@dataclass
class ParsedPrice:
    value: Decimal | None
    raw: str
    kind: str  # number | text-with-currency | text-number | blank | unparsed
    currency_in_text: str | None = None


_CUR_NUM = re.compile(r"^([A-Z]{3})\s*([0-9]+(?:\.[0-9]+)?)$")


def excel_price(value) -> ParsedPrice:
    """Price cell: a number, or text like 'CNY 3.74'. Floats are converted via repr
    so 0.5602 stays exactly 0.5602 (no binary noise)."""
    if value is None or strip(value) == "":
        return ParsedPrice(None, "", "blank")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return ParsedPrice(Decimal(repr(value)), repr(value), "number")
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
    except InvalidOperation:
        return None, "unparsed"


def origin(value) -> str | None:
    """'L' / 'Local' -> 'Local', 'OS' / 'Overseas' -> 'Overseas'."""
    s = strip(value).upper()
    if s in {"L", "LOCAL"}:
        return "Local"
    if s in {"OS", "OVERSEAS"}:
        return "Overseas"
    return None if not s else s


BLANK_REMARKS = {"", "-", "--", "n/a", "na"}


def is_blank_remark(text: str) -> bool:
    return strip(text).lower() in BLANK_REMARKS


def fill_rgb(cell) -> str | None:
    """Solid fill colour of an openpyxl cell as 'RRGGBB', or None."""
    fill = cell.fill
    if fill is None or fill.fill_type != "solid":
        return None
    rgb = fill.fgColor.rgb if fill.fgColor is not None else None
    if not isinstance(rgb, str):
        return None  # theme/indexed colours: not used in these files
    return rgb[-6:].upper()
