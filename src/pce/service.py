"""One product, end to end without AI: compare (2.4) + reasons (2.5) + cost check vs SAP.

`analyse_product` returns every number and every remark the page and the AI step need.
Each remark gets a source ID (S1, S2, ...) that maps to file › sheet › row.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pandas as pd

from .compare import ItemChange, ItemSide, VendorSide, compare_product
from .costing import current_vendor_prices, line_cost
from .model.build import Dataset
from .reasons import ReasonEntry, SupplierReasons, entries_for, item_reason_status, to_entry

ZERO = Decimal(0)


class ProductError(Exception):
    """This product cannot be compared (plain-language message)."""


@dataclass
class ItemResult:
    change: ItemChange
    suppliers: list[SupplierReasons]
    reason_status: str  # unchanged | explained | vague | unexplained | fx_only
    unexplained_suppliers: list[str] = field(default_factory=list)
    vendor_changes: list = field(default_factory=list)  # compare.VendorChange, for the breakdown

    @property
    def fx_notes(self) -> list[str]:
        """Suppliers that kept their own price: the change is the exchange rate (calculated, not a remark)."""
        out = []
        for v in self.vendor_changes:
            if v.price_effect == 0 and v.fx_effect and v.currency != "MYR":
                name = next((s.vendor_name for s in self.suppliers if s.vendor_id == v.vendor_id), v.vendor_id)
                out.append(f"{self.change.material_id} {self.change.description}: {name} kept its price at "
                           f"{v.currency} {v.new_price}; the {v.currency} rate moved {v.old_fx} → {v.new_fx} "
                           f"(RM {v.fx_effect:+.4f}).")
        return out

    @property
    def material_id(self) -> str:
        return self.change.material_id

    @property
    def arrow(self) -> str:
        return {"up": "↑", "down": "↓", "added": "＋", "removed": "−"}.get(self.change.status, "=")


@dataclass
class CostCheck:
    lines: int
    unit_ok: int
    value_ok: int
    mismatches: list[str]

    @property
    def ok(self) -> bool:
        return self.unit_ok == self.lines and self.value_ok == self.lines


@dataclass
class ProductAnalysis:
    product_id: str
    product_desc: str
    costing_date: date
    old_costing_date: date
    old_total: Decimal
    new_total: Decimal
    items: list[ItemResult]
    sources: dict[str, ReasonEntry]
    warnings: list[str]
    cost_check: CostCheck
    contributions_sum: Decimal

    @property
    def change(self) -> Decimal:
        return self.new_total - self.old_total

    @property
    def pct(self) -> Decimal | None:
        return (self.change / self.old_total * 100) if self.old_total else None

    @property
    def adds_up(self) -> bool:
        return self.contributions_sum == self.change

    @property
    def changed_items(self) -> list[ItemResult]:
        return [i for i in self.items if i.change.status != "unchanged"]

    @property
    def unexplained(self) -> list[ItemResult]:
        return [i for i in self.items if i.reason_status == "unexplained"]

    @property
    def fx_notes(self) -> list[str]:
        return [n for i in sorted(self.changed_items, key=lambda i: -abs(i.change.contribution)) for n in i.fx_notes]

    @property
    def next_changes(self) -> list[tuple[ItemResult, ReasonEntry]]:
        return [(i, e) for i in self.items for s in i.suppliers for e in s.next_change]


def products(ds: Dataset) -> list[dict]:
    return [{"product_id": r.product_id, "product_desc": r.product_desc, "has_old_bom": bool(r.has_old_bom)}
            for r in ds.products.sort_values("product_id").itertuples()]


def _old_items(ds: Dataset, product_id: str) -> tuple[list[ItemSide], Decimal, date]:
    tot = ds.old_bom_totals[ds.old_bom_totals.product_id == product_id]
    if tot.empty:
        raise ProductError(f"Product {product_id} has no old product BOM, so there is nothing to compare with.")
    t = tot.iloc[0]
    if t.material is None or pd.isna(t.material):
        raise ProductError(f"The old BOM of {product_id} has no 'Total material' line.")
    fx = ds.fx_rates[ds.fx_rates.source == f"OLD:{product_id}"]
    rate = dict(zip(fx.from_currency, fx.rate))
    lines = ds.old_bom_lines[ds.old_bom_lines.product_id == product_id]
    vp = ds.old_bom_vendor_prices[ds.old_bom_vendor_prices.product_id == product_id]
    items = []
    for ln in lines.itertuples():
        vs = []
        for p in vp[vp.item_no == ln.item_no].itertuples():
            r = Decimal(1) if p.currency == "MYR" else rate.get(p.currency)
            if r is None:
                raise ProductError(f"The old BOM of {product_id} has no {p.currency} rate on its FX sheet.")
            vid = p.vendor_id if isinstance(p.vendor_id, str) else f"?{p.supplier_raw}"
            vs.append(VendorSide(vid, p.currency, p.price, int(p.per or 1), r, p.price / (p.per or 1) * r,
                                 f"{p.source_file}!{p.sheet}!{p.row}"))
        items.append(ItemSide(ln.material_id, ln.item_no, ln.description, ln.qty, ln.unit_cost, ln.ext_cost, vs,
                              f"{ln.source_file}!{ln.sheet}!{ln.row}"))
    return items, t.material, t.costing_date


def _new_items(ds: Dataset, product_id: str) -> tuple[list[ItemSide], Decimal, CostCheck]:
    on = ds.costing_date
    lines = ds.bom_lines[ds.bom_lines.product_id == product_id]
    tot = ds.products[ds.products.product_id == product_id].iloc[0].material_cost
    items, unit_ok, value_ok, bad = [], 0, 0, []
    for r in lines.itertuples():
        vps = current_vendor_prices(ds.sap_prices, ds.fx_rates, ds.pricelist_entries, r.component_id, on)
        if vps:
            _, unit, value = line_cost([v.myr_per_unit for v in vps], r.qty)
            unit_ok += unit == r.unit_cost
            value_ok += abs(value - r.value) <= Decimal("0.0001")
            if unit != r.unit_cost:
                bad.append(f"{r.component_id}: our unit cost {unit} vs SAP {r.unit_cost}")
        else:
            bad.append(f"{r.component_id}: no SAP price valid on {on}")
        vs = [VendorSide(v.vendor_id, v.currency, v.net_price, v.per, v.fx, v.myr_per_unit, v.source) for v in vps]
        items.append(ItemSide(r.component_id, r.item_no, r.component_desc, r.qty, r.unit_cost, r.value, vs,
                              f"{r.source_file} line {r.source_line}"))
    return items, tot, CostCheck(len(lines), unit_ok, value_ok, bad)


def analyse_product(ds: Dataset, product_id: str) -> ProductAnalysis:
    prow = ds.products[ds.products.product_id == product_id]
    if prow.empty:
        raise ProductError(f"Product {product_id} is not in the SAP costed BOM.")
    old_items, old_total, old_date = _old_items(ds, product_id)
    new_items, new_total, check = _new_items(ds, product_id)
    comp = compare_product(product_id, old_items, new_items, old_total, new_total)
    vname = dict(zip(ds.vendors.vendor_id, ds.vendors.vendor_name))
    pl = ds.pricelist_entries
    on = ds.costing_date
    after = old_date or date(on.year - 1, 12, 31)

    # biggest impact first, so S1 is the most important source
    ordered = sorted(comp.items, key=lambda i: (-abs(i.contribution), i.item_no))
    sources: dict[str, ReasonEntry] = {}
    results, warnings = [], []

    def sid() -> str:
        return f"S{len(sources) + 1}"

    for it in ordered:
        sups = []
        changed = it.status != "unchanged"
        for v in it.vendors:
            s = SupplierReasons(v.vendor_id, vname.get(v.vendor_id, v.vendor_id), v.old_price, v.new_price,
                                v.currency, v.contribution, v.price_effect, v.fx_effect)
            if changed:
                vid = v.vendor_id if not v.vendor_id.startswith("?") else None
                reason_rows, next_rows = entries_for(pl, it.material_id, vid, after, on)
                for r in reason_rows:
                    e = to_entry(r, sid(), "reason")
                    sources[e.source_id] = e
                    s.entries.append(e)
                for r in next_rows:
                    e = to_entry(r, sid(), "next_change")
                    sources[e.source_id] = e
                    s.next_change.append(e)
            sups.append(s)
        status = item_reason_status(sups, changed)
        gaps = [s.vendor_name for s in sups if changed and s.price_moved and not any(e.usable for e in s.entries)]
        results.append(ItemResult(it, sups, status, gaps, it.vendors))
        if not changed:
            continue
        name = f"{it.material_id} {it.description}"
        if status in ("explained", "vague") and gaps:
            warnings.append(f"{name}: no reason recorded for {', '.join(gaps)} although its price moved.")
        if status == "unexplained" and any(s.best_status == "vague" for s in sups):
            warnings.append(f"{name}: the only remark is vague; it does not say why the price moved.")
        for f in it.flags:
            warnings.append(f"{name}: {f.replace('-', ' ')}.")
        for s in sups:
            for e in s.entries:
                if "sap-price-conflict" in e.flags:
                    warnings.append(f"{name}: {s.vendor_name} price list says {e.price} from {e.effective_date}, "
                                    f"SAP has a different price; the cost uses SAP [{e.source_id}].")

                if any(f.startswith("remark-says-") for f in e.flags):
                    warnings.append(f"{name}: {s.vendor_name}'s remark does not match the direction the price moved "
                                    f"[{e.source_id}].")
                if "date-ambiguous" in e.flags:
                    warnings.append(f"{name}: the date '{e.date_raw}' could be read day/month or month/day; "
                                    f"read as {e.effective_date} [{e.source_id}].")
        for s in sups:
            for e in s.next_change:
                if "sap-missing-in-sap" in e.flags:
                    warnings.append(f"{name}: {s.vendor_name} price {e.price} from {e.effective_date} is in the "
                                    f"price list but not in SAP yet, so it is not in today's cost; shown under "
                                    f"likely next change [{e.source_id}].")
        # price-list suppliers SAP does not know: shown, never used in the cost
        unk = pl[(pl.material_id == it.material_id) & pl.vendor_id.isna() & pl.supplier_raw.ne("")]
        for supplier in sorted(set(unk.supplier_raw)):
            warnings.append(f"{name}: the price list mentions supplier '{supplier}', which is not in SAP; "
                            "it is not part of the cost.")
    if not check.ok:
        warnings.insert(0, f"Our recalculated cost does not match SAP on {check.lines - check.unit_ok} line(s): "
                           + "; ".join(check.mismatches[:5]))
    if comp.contributions_sum != comp.total_change:
        warnings.insert(0, f"The item contributions add up to {comp.contributions_sum}, not to the total change "
                           f"{comp.total_change}.")
    by_item = sorted(results, key=lambda r: r.change.item_no)
    return ProductAnalysis(product_id, prow.iloc[0].product_desc, on, old_date, old_total, new_total, by_item,
                           sources, warnings, check, comp.contributions_sum)
