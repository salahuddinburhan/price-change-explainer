"""Date cleaning: SAP dd.mm.yyyy, TCURR inverted dates, mixed Excel date cells."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from .ids import strip

OPEN_END = date(9999, 12, 31)


def sap_date(text) -> date | None:
    """'31.12.9999' -> date(9999,12,31) (= no end date)."""
    s = strip(text)
    if not s:
        return None
    return datetime.strptime(s, "%d.%m.%Y").date()


def inverted_date(gdatu) -> date:
    """SAP TCURR GDATU = 99999999 - yyyymmdd. '79759898' -> 2024-01-01."""
    return datetime.strptime(str(99999999 - int(strip(gdatu))), "%Y%m%d").date()


@dataclass
class ParsedDate:
    value: date | None
    raw: str
    kind: str  # excel | dd-Mon-yy | slash | iso | blank | unparsed
    ambiguous: bool = False  # slash date where dd/mm and mm/dd are both valid and differ


_MON = re.compile(r"^\d{1,2}-[A-Za-z]{3}-\d{2}$")
_SLASH = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def excel_date(value) -> ParsedDate:
    """Real Excel dates, '01-Jan-27', '01/10/2025', '2026-01-01'.

    Slash dates are read as dd/mm/yyyy (Malaysian convention; the sheets' 'Updated:
    01/12/2026' matches the SAP run date). When dd/mm and mm/dd are both valid and
    differ, `ambiguous` is set so the row is flagged and confirmed against SAP -
    never silently trusted."""
    if value is None or strip(value) == "":
        return ParsedDate(None, "", "blank")
    if isinstance(value, datetime):
        return ParsedDate(value.date(), value.date().isoformat(), "excel")
    if isinstance(value, date):
        return ParsedDate(value, value.isoformat(), "excel")
    s = strip(value)
    try:
        if _MON.match(s):
            return ParsedDate(datetime.strptime(s, "%d-%b-%y").date(), s, "dd-Mon-yy")
        m = _SLASH.match(s)
        if m:
            a, b, y = map(int, m.groups())
            return ParsedDate(date(y, b, a), s, "slash", a <= 12 and b <= 12 and a != b)
        if _ISO.match(s):
            return ParsedDate(date.fromisoformat(s), s, "iso")
    except ValueError:
        pass
    return ParsedDate(None, s, "unparsed")
