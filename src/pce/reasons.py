"""Task 2.5: which price-list remarks explain a change (docs/phase1/reason_rules.md).

R1 reasons come only from rows effective after the old costing date and on or before the
   costing date (the 2026 rows for the 01.12.2026 costing)
R2 an item with several suppliers gets each supplier's rows (one list per supplier)
R3 blank, '-', a pointer ('see email', 'TBC') -> 'no reason recorded'; yellow -> 'no reply yet'
R4 rows after the costing date are only the 'likely next change'
R5 a remark is kept exactly as written; flags say how far to trust it
R6 every row carries file, sheet and row
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal

import pandas as pd

from .clean.remarks import NO_REASON, theme_of

STATUS_LABEL = {"explained": "explained", "vague": NO_REASON, "none": NO_REASON, "no_reply": "no reply yet"}


@dataclass
class ReasonEntry:
    source_id: str
    material_id: str
    vendor_id: str | None
    supplier_raw: str
    effective_date: date | None
    date_raw: str
    previous_price: Decimal | None
    price: Decimal | None
    currency: str
    remark: str           # exactly as written in the price list (trimmed)
    status: str           # explained | vague | none | no_reply
    theme: str
    flags: list[str]
    source_file: str
    sheet: str
    row: int
    role: str             # reason | next_change

    @property
    def ref(self) -> str:
        return f"{self.source_file} › {self.sheet} › row {self.row}"

    @property
    def status_label(self) -> str:
        return STATUS_LABEL.get(self.status, self.status)

    @property
    def usable(self) -> bool:
        return self.status == "explained"

    def as_dict(self) -> dict:
        d = asdict(self)
        d["flags"] = ";".join(self.flags)
        d["ref"] = self.ref
        return d


@dataclass
class SupplierReasons:
    vendor_id: str
    vendor_name: str
    old_price: Decimal | None
    new_price: Decimal | None
    currency: str
    contribution: Decimal
    price_effect: Decimal | None
    fx_effect: Decimal | None
    entries: list[ReasonEntry] = field(default_factory=list)
    next_change: list[ReasonEntry] = field(default_factory=list)

    @property
    def price_moved(self) -> bool:
        if self.price_effect is not None:
            return self.price_effect != 0
        return self.old_price != self.new_price

    @property
    def best_status(self) -> str:
        order = ["explained", "vague", "no_reply", "none"]
        st = {e.status for e in self.entries} or {"none"}
        return next(s for s in order if s in st)


def entries_for(pl: pd.DataFrame, material_id: str, vendor_id: str | None, after: date, until: date
                ) -> tuple[list[dict], list[dict]]:
    """(reason rows, next-change rows) of one supplier for one item, oldest first."""
    rows = pl[(pl.material_id == material_id) & (pl.vendor_id == vendor_id)] if vendor_id else pl.iloc[0:0]
    rows = rows[rows.effective_date.notna()].sort_values(["effective_date", "row"])
    recs = rows.to_dict("records")
    # a price-list price SAP does not have yet is not part of today's cost: its remark is
    # the likely next change, not the reason for this change (SAP = cost, price list = reason)
    pending = [r for r in recs if r.get("sap_check") == "missing_in_sap"]
    reason = [r for r in recs if after < r["effective_date"] <= until and r not in pending]
    nxt = [r for r in recs if r["effective_date"] > until or r in pending]
    return reason, nxt


def to_entry(r: dict, source_id: str, role: str) -> ReasonEntry:
    flags = [f for f in (r.get("flags") or "").split(";") if f]
    return ReasonEntry(
        source_id=source_id, material_id=r["material_id"],
        vendor_id=r["vendor_id"] if isinstance(r["vendor_id"], str) else None, supplier_raw=r["supplier_raw"],
        effective_date=r["effective_date"], date_raw=str(r.get("date_raw") or ""),
        previous_price=r.get("previous_price"), price=r.get("price"),
        currency=r.get("currency") or "", remark=r.get("remark") or "", status=r["reason_status"],
        theme=theme_of(r.get("remark") or "") if r["reason_status"] in ("explained", "vague") else "",
        flags=flags, source_file=r["source_file"], sheet=r["sheet"], row=int(r["row"]), role=role,
    )


def item_reason_status(suppliers: list[SupplierReasons], item_changed: bool) -> str:
    """unchanged | explained | vague | unexplained | fx_only."""
    if not item_changed:
        return "unchanged"
    moved = [s for s in suppliers if s.price_moved]
    if not moved:
        return "fx_only"  # every supplier kept its own price; the exchange rate moved the cost
    st = {s.best_status for s in moved}
    if "explained" in st:
        return "explained"
    return "unexplained"
