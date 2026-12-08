"""Task 1.9: which price-list remark counts as 'the reason' (docs/phase1/reason_rules.md).

R1 reasons come only from price-list rows EFFECTIVE IN 2026 (01.01.2026 - 31.12.2026)
R2 an item with several suppliers gets each supplier's remarks (one list per supplier)
R3 blank, '-' or yellow (no reply) -> 'no reason recorded'; a pointer that is not a reason
   ('see email', 'TBC', 'Supplier to revert') -> also 'no reason recorded', with a flag
R4 2027 rows are only 'expected next change', never the reason
R5 a remark is kept as written (typos and all) and is never rewritten as fact; flags tell
   the reader how far to trust it: uncertain ('?'), direction conflicts with the price
   move, price not in SAP / differs from SAP, unknown supplier
R6 every reason carries file, sheet and row
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal

import pandas as pd

NO_REASON = "no reason recorded"
REASON_YEAR = 2026
POINTERS = {"see email", "tbc", "supplier to revert", "chasing, no reply yet"}

_UP = re.compile(r"\b(up|increase|increased|hike|surge|higher|surcharge|increment|cannot hold)\b", re.I)
_DOWN = re.compile(r"\b(down|reduced|reduce|discount|promo|lower|better price|competitive)\b", re.I)
_FLAT = re.compile(r"\b(no change|unchanged|same as last year|hold price)\b", re.I)


def remark_direction(text: str) -> str | None:
    """up | down | flat | None (cannot tell, e.g. 'Annual price review', 'Currency fluctuation')."""
    t = text or ""
    if _FLAT.search(t):
        return "flat"
    up, down = bool(_UP.search(t)), bool(_DOWN.search(t))
    if up and not down:
        return "up"
    if down and not up:
        return "down"
    return None


@dataclass
class Reason:
    material_id: str
    vendor_id: str | None
    supplier_raw: str
    effective_date: date
    price: Decimal | None
    previous_price: Decimal | None
    price_direction: str | None  # up | down | flat vs the supplier's previous price-list row
    remark_raw: str
    reason_text: str  # remark as written, or NO_REASON
    flags: list[str] = field(default_factory=list)
    source_file: str = ""
    sheet: str = ""
    row: int = 0

    @property
    def ref(self) -> str:
        return f"{self.source_file}!{self.sheet}!{self.row}"

    def as_dict(self):
        d = asdict(self)
        d["flags"] = ";".join(self.flags)
        d["ref"] = self.ref
        return d


def _direction(new: Decimal | None, old: Decimal | None) -> str | None:
    if new is None or old is None:
        return None
    return "up" if new > old else ("down" if new < old else "flat")


def build_reasons(pl: pd.DataFrame, sap_check: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per price-list entry with its reason classification.

    pl: price_list_entries with vendor_id. sap_check: docs/phase1/sap_vs_pricelist.csv
    (to flag remarks whose price SAP does not have)."""
    cat = {}
    if sap_check is not None:
        for r in sap_check.itertuples():
            if isinstance(r.pl_source, str):
                cat[r.pl_source] = (r.category, r.detail if isinstance(r.detail, str) else "")
    out = []
    pl = pl.sort_values(["material_id", "supplier_raw", "effective_date"])
    # previous price per (material, supplier identity)
    key = pl.vendor_id.where(pl.vendor_id.notna(), "?" + pl.supplier_raw)
    pl = pl.assign(_key=key)
    for (_, _), g in pl.groupby(["material_id", "_key"], sort=False):
        g = g.sort_values("effective_date")
        prev = None
        for e in g.itertuples():
            flags = []
            remark = e.remark_raw or ""
            low = remark.strip().lower().rstrip(" ?")
            if e.no_reply:
                text = NO_REASON
                flags.append("no-reply-yellow")
            elif e.remark_blank:
                text = NO_REASON
                flags.append("blank" if not remark.strip() else "dash")
            elif low in POINTERS:
                text = NO_REASON
                flags.append(f"pointer-not-reason:{remark.strip()}")
            else:
                text = remark.strip()
                if "?" in remark:
                    flags.append("uncertain-?")
            old_price = e.old_price if isinstance(e.old_price, Decimal) else prev
            direction = _direction(e.price, old_price)
            rd = remark_direction(text) if text != NO_REASON else None
            if rd and direction and rd != direction:
                flags.append(f"remark-says-{rd}-price-went-{direction}")
            if not isinstance(e.vendor_id, str):
                flags.append("supplier-unknown-to-SAP")
            c = cat.get(f"{e.source_file}!{e.sheet}!{e.row}")
            if c and c[0] in ("PRICE_CONFLICT", "PL_ONLY_MISSING_IN_SAP", "CURRENCY_CONFLICT", "PER_CONFLICT"):
                flags.append(f"sap-{c[0].lower()}")
            if e.date_ambiguous:
                flags.append("date-ambiguous")
            role = ("reason" if e.effective_date and e.effective_date.year == REASON_YEAR
                    else "next-change" if e.effective_date and e.effective_date.year > REASON_YEAR else "history")
            r = Reason(e.material_id, e.vendor_id if isinstance(e.vendor_id, str) else None, e.supplier_raw,
                       e.effective_date, e.price, old_price, direction, remark, text, flags,
                       e.source_file, e.sheet, e.row)
            d = r.as_dict()
            d["role"] = role
            out.append(d)
            if e.price is not None:
                prev = e.price
    return pd.DataFrame(out)
