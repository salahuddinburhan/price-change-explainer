"""The costing rule found in Phase 1 (docs/phase1/costing_rule.md).

unit cost (MYR) = round5( simple average over every vendor price valid on the costing date of
                          net_price / per * FX(currency -> MYR, valid on the costing date) )
value           = qty * unit cost  (the stated SAP / FY2025 values are used in comparisons)

SAP's price-conditions export shows the net price rounded to 2 dp; SAP costs with the full
price. The full price is the price-list entry of the same vendor, item and date that rounds to
the SAP price. If there is none, the SAP price is used and the reason is noted.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pandas as pd

from .clean.numbers import round2, round4, round5
from .ingest.se16 import fx_on


@dataclass
class VendorPrice:
    vendor_id: str
    net_price: Decimal
    currency: str
    per: int
    fx: Decimal
    myr_per_unit: Decimal  # unrounded
    source: str            # where the price came from (price list ref or SAP line)
    price_source: str      # price_list | sap
    note: str = ""


def valid_conditions(pc: pd.DataFrame, material_id: str, on: date) -> pd.DataFrame:
    return pc[(pc.material_id == material_id) & (pc.valid_from <= on) & (pc.valid_to >= on)]


def current_vendor_prices(pc: pd.DataFrame, fx: pd.DataFrame, pl: pd.DataFrame, material_id: str,
                          on: date) -> list[VendorPrice]:
    out = []
    cand_all = pl[(pl.material_id == material_id) & pl.price.notna()] if len(pl) else pl
    for r in valid_conditions(pc, material_id, on).itertuples():
        rate = fx_on(fx, r.currency, on)
        cand = cand_all[(cand_all.vendor_id == r.vendor_id) & (cand_all.effective_date == r.valid_from)] \
            if len(cand_all) else cand_all
        agree = cand[cand.price.map(round2) == r.net_price] if len(cand) else cand
        if len(agree):
            e = agree.iloc[0]
            price, src, note, ref = e.price, "price_list", "", f"{e.source_file}!{e.sheet}!{e.row}"
        else:
            price, src = r.net_price, "sap"
            ref = f"{r.source_file} line {r.source_line}"
            note = ("price list differs: " + ", ".join(f"{p} ({f}!{s}!{rw})" for p, f, s, rw in
                                                       zip(cand.price, cand.source_file, cand.sheet, cand.row))
                    if len(cand) else "no price-list entry for this vendor and date")
        out.append(VendorPrice(r.vendor_id, price, r.currency, int(r.per), rate, price / r.per * rate, ref, src,
                               note))
    return out


def line_cost(myr_per_unit: list[Decimal], qty: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """(unrounded average, unit cost round5, value round4)."""
    avg = sum(myr_per_unit) / len(myr_per_unit)
    unit = round5(avg)
    return avg, unit, round4(qty * unit)
