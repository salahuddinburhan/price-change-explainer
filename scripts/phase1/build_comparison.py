"""Tasks 1.8 + 1.9 check: compare every product's FY2025 BOM with today's costed BOM,
attach each supplier's 2026 reasons, and check that the contributions add up.

Outputs (docs/phase1/):
  comparison_items.csv    one row per product x item
  comparison_vendors.csv  one row per product x item x supplier, with 2026 reasons
  reasons_all.csv         every price-list row classified by reason_rules.md

Run: python scripts/build_comparison.py
"""
from __future__ import annotations

from collections import Counter

import pandas as pd

import _common  # noqa: F401
import config
from p1lib import sap
from p1lib.compare import ItemSide, VendorSide, compare_product
from p1lib.costing import precise_unit_cost
from p1lib.load import old_boms, price_list_entries
from p1lib.reasons import NO_REASON, build_reasons

D = config.DOCS_DIR


def load_all():
    pc = sap.price_conditions(config.EXPORT_DIR)
    fx = sap.fx_rates(config.EXPORT_DIR)
    cb, footer = sap.costed_bom(config.EXPORT_DIR)
    totals = sap.costed_bom_totals(footer)
    pl = price_list_entries(config.PRICE_LIST_DIR, D / "supplier_aliases.csv")
    boms, _, _ = old_boms(config.OLD_BOM_DIR, D / "supplier_aliases.csv")
    return pc, fx, cb, totals, pl, boms


def comparisons(pc, fx, cb, totals, pl, boms):
    from p1lib.suppliers import load_aliases
    aliases = load_aliases(D / "supplier_aliases.csv")
    out = []
    for b in boms:
        by_item = {}
        for p in b.supplier_prices:
            by_item.setdefault(p.item_no, []).append(p)
        old_items = []
        for ln in b.lines:
            vs = []
            for p in by_item[ln.item_no]:
                rate = b.fx[p.currency] if p.currency != "MYR" else 1
                vs.append(VendorSide(aliases.get(p.supplier_raw) or f"?{p.supplier_raw}", p.currency, p.price, p.per,
                                     rate, p.price / p.per * rate, f"{p.source_file}!{p.sheet}!{p.row}"))
            old_items.append(ItemSide(ln.material_id, ln.item_no, ln.description, ln.qty, ln.unit_cost, ln.ext_cost,
                                      vs, f"{ln.source_file}!{ln.sheet}!{ln.row}"))
        new_items = []
        for r in cb[cb.product_id == b.product_id].itertuples():
            _, vps = precise_unit_cost(pc, fx, pl, r.component_id, config.COSTING_DATE)
            vs = [VendorSide(v.vendor_id, v.currency, v.net_price, v.per, v.fx, v.myr_per_unit,
                             v.pl_ref or f"SAP_EXPORT_PRICE_CONDITIONS.csv line {v.source_line}") for v in vps]
            new_items.append(ItemSide(r.component_id, r.item_no, r.component_desc, r.qty, r.unit_cost, r.value, vs,
                                      f"SAP_EXPORT_COSTED_BOM.csv line {r.source_line}"))
        out.append(compare_product(b.product_id, old_items, new_items, b.totals["material"], totals[b.product_id]))
    return out


def main() -> None:
    pc, fx, cb, totals, pl, boms = load_all()
    sap_check = pd.read_csv(D / "sap_vs_pricelist.csv", dtype=str)
    reasons = build_reasons(pl, sap_check)
    reasons.to_csv(D / "reasons_all.csv", index=False)

    comps = comparisons(pc, fx, cb, totals, pl, boms)
    items, vendors = [], []
    for c in comps:
        for it in c.items:
            items.append(it.as_dict())
            for v in it.vendors:
                d = v.as_dict()
                rs = reasons[(reasons.material_id == v.material_id) & (reasons.vendor_id == v.vendor_id)]
                r26 = rs[rs.role == "reason"].sort_values("effective_date")
                r27 = rs[rs.role == "next-change"].sort_values("effective_date")
                d["reasons_2026"] = " | ".join(
                    f"{x.effective_date} {x.price} '{x.reason_text}'" + (f" [{x.flags}]" if x.flags else "") + f" @{x.ref}"
                    for x in r26.itertuples()) or "no 2026 price-list row"
                d["next_change_2027"] = " | ".join(
                    f"{x.effective_date} {x.price} '{x.reason_text}'" + (f" [{x.flags}]" if x.flags else "") + f" @{x.ref}"
                    for x in r27.itertuples())
                vendors.append(d)
    pd.DataFrame(items).to_csv(D / "comparison_items.csv", index=False)
    pd.DataFrame(vendors).to_csv(D / "comparison_vendors.csv", index=False)

    print("product  FY2025 mat   now mat   change  sum(contrib)  adds up  up/down/same  biggest item")
    for c in comps:
        st = Counter(i.status for i in c.items)
        top = max(c.items, key=lambda i: abs(i.contribution))
        print(f"{c.product_id}  {c.old_total:>9}  {c.new_total:>8}  {c.total_change:+.4f}  {c.contributions_sum:+.4f}  "
              f"{str(c.adds_up):5s}  {st['up']}/{st['down']}/{st['unchanged']}  "
              f"{top.material_id} {top.description[:22]} {top.contribution:+.4f} ({top.pct_of_total_change:.0f}%)")
    r26 = reasons[reasons.role == "reason"]
    print(f"\nreasons: {len(r26)} price-list rows effective in 2026; "
          f"{(r26.reason_text == NO_REASON).sum()} are 'no reason recorded'")
    fl = Counter(f.split(":")[0] for s in r26["flags"] if isinstance(s, str) for f in s.split(";") if f)
    print("  2026 flags:", dict(fl))
    print(f"-> {D / 'comparison_items.csv'}, comparison_vendors.csv, reasons_all.csv")


if __name__ == "__main__":
    main()
