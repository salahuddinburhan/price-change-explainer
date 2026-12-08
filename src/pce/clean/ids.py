"""ID and text cleaning."""
from __future__ import annotations


def strip(value) -> str:
    """str() of a cell value with outer whitespace removed; None -> ''."""
    if value is None:
        return ""
    return str(value).strip()


def strip_zeros(sap_id) -> str:
    """'000000000000200001' -> '200001' (one key format for every source)."""
    s = strip(sap_id)
    return s.lstrip("0") or "0"


def item_no(value) -> str:
    """BOM item number as 4 digits: 10, '10', '0010' -> '0010'."""
    s = strip(value)
    if s.endswith(".0"):
        s = s[:-2]
    return s.zfill(4) if s.isdigit() else s


def origin(value) -> str | None:
    """'L' / 'Local' -> 'Local', 'OS' / 'Overseas' -> 'Overseas'; '(FIXED)' marks a single fixed supplier."""
    s = strip(value).upper().replace("(FIXED)", "").strip()
    if s in {"L", "LOCAL"}:
        return "Local"
    if s in {"OS", "OVERSEAS"}:
        return "Overseas"
    return s or None


def is_fixed_supplier(value) -> bool:
    return "(FIXED)" in strip(value).upper()


FORMULA_PREFIXES = ("=", "+", "-", "@")


def safe_text(value: str) -> str:
    """Text for CSV/Excel export: a leading = + - @ is prefixed with ' so a spreadsheet
    never runs it as a formula (CSV/formula injection)."""
    s = "" if value is None else str(value)
    return "'" + s if s.startswith(FORMULA_PREFIXES) else s
