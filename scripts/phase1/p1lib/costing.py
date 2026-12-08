"""The costing rule found in Phase 1 (docs/phase1/costing_rule.md).

unit cost (MYR) = simple average over every vendor price valid on the costing date of
                  net_price / per * FX(currency -> MYR, valid on the costing date)
value           = qty * unit cost
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from .sap import fx_on

Q5 = Decimal("0.00001")
Q4 = Decimal("0.0001")


def round5(x: Decimal) -> Decimal:
    return x.quantize(Q5, rounding=ROUND_HALF_UP)


def round4(x: Decimal) -> Decimal:
    return x.quantize(Q4, rounding=ROUND_HALF_UP)


@dataclass
class VendorPrice:
    vendor_id: str
    net_price: Decimal
    currency: str
    per: int
    fx: Decimal
    myr_per_unit: Decimal  # unrounded
    source_line: int


def valid_conditions(pc: pd.DataFrame, material_id: str, on: date) -> pd.DataFrame:
    return pc[(pc.material_id == material_id) & (pc.valid_from <= on) & (pc.valid_to >= on)]


def unit_cost(pc: pd.DataFrame, fx: pd.DataFrame, material_id: str, on: date) -> tuple[Decimal | None, list[VendorPrice]]:
    rows = valid_conditions(pc, material_id, on)
    vps = []
    for r in rows.itertuples():
        rate = fx_on(fx, r.currency, on)
        vps.append(VendorPrice(r.vendor_id, r.net_price, r.currency, r.per, rate,
                               r.net_price / r.per * rate, r.source_line))
    if not vps:
        return None, []
    return sum(v.myr_per_unit for v in vps) / len(vps), vps


# ---------------------------------------------------------------------------
# Full-precision prices.
# SAP_EXPORT_PRICE_CONDITIONS.csv shows Net price rounded to 2 decimals
# (0.6513 -> '0,65'), but SAP costs with the full price. The full price is in the
# item manager's price list. Rule: for each SAP condition, use the price-list
# entry of the same vendor, material and effective date whose price rounds
# (half-up, 2 dp) to the SAP price; if there is none, fall back to the SAP price
# and record why (a conflict to flag, see data_issues.md section 1.7).
# ---------------------------------------------------------------------------
Q2 = Decimal("0.01")


def round2(x: Decimal) -> Decimal:
    return x.quantize(Q2, rounding=ROUND_HALF_UP)


@dataclass
class PreciseVendorPrice(VendorPrice):
    price_source: str = "sap"  # price_list | sap
    note: str = ""
    pl_ref: str = ""  # source_file!sheet!row of the price-list entry used


def precise_unit_cost(pc: pd.DataFrame, fx: pd.DataFrame, pl: pd.DataFrame, material_id: str, on: date,
                      fx_override: dict[str, Decimal] | None = None):
    """Same rule as unit_cost(), but each SAP price is replaced by its full-precision
    price-list value when one agrees with it. `pl` must have a vendor_id column
    (supplier names mapped via supplier_aliases.csv). Returns (unrounded avg, prices)."""
    rows = valid_conditions(pc, material_id, on)
    out = []
    cand_all = pl[(pl.material_id == material_id) & pl.price.notna()]
    for r in rows.itertuples():
        rate = (fx_override or {}).get(r.currency) if r.currency != "MYR" else Decimal(1)
        if rate is None:
            rate = fx_on(fx, r.currency, on)
        cand = cand_all[(cand_all.vendor_id == r.vendor_id) & (cand_all.effective_date == r.valid_from)]
        agree = cand[cand.price.map(round2) == r.net_price]
        if len(agree):
            e = agree.iloc[0]
            price, src, note = e.price, "price_list", ""
            ref = f"{e.source_file}!{e.sheet}!{e.row}"
        else:
            price, src, ref = r.net_price, "sap", ""
            if len(cand):
                note = "price list differs: " + ", ".join(f"{p} ({f}!{rw})" for p, f, rw in zip(cand.price, cand.source_file, cand.row))
            else:
                note = "no price-list entry for this vendor and date"
        out.append(PreciseVendorPrice(r.vendor_id, price, r.currency, r.per, rate, price / r.per * rate,
                                      r.source_line, src, note, ref))
    if not out:
        return None, []
    return sum(v.myr_per_unit for v in out) / len(out), out


def line_cost(myr_per_unit: list[Decimal], qty: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """unit cost = simple average of the vendors' (unrounded) MYR/unit, rounded to 5 dp
    (exact on all 214 SAP lines and all 214 FY2025 lines). value = qty x unit, rounded
    to 4 dp (within +-0.0001 of the stated Value / Ext. Cost on every line; the source
    systems' last-digit rounding is not reproducible, so comparisons use the stated
    values). Returns (unrounded avg, unit, value)."""
    avg = sum(myr_per_unit) / len(myr_per_unit)
    unit = round5(avg)
    return avg, unit, round4(qty * unit)
