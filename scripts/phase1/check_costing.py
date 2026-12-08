"""Task 1.6: reverse-engineer how SAP costs a BOM, and test the rule.

Rule under test (hypothesis from phase1.md):
  unit cost = simple average over every vendor price valid on the costing date of
              price / per x FX(currency -> MYR, TCURR rate valid on that date), 5 dp

Tests
  1a SAP costed BOM (01.12.2026) from the SAP price-conditions export ONLY
  1b same, with each SAP price replaced by its full-precision price-list value
     (the export shows Net price rounded to 2 dp)
  2a Old BOM (FY2025) from the sheet's own supplier rows and its own FX sheet
  2b Old BOM from SAP price history + TCURR on its costing date (31.12.2025)
  3  totals: material vs material, labour 8 %, overhead 12 %, FX sheet vs TCURR

Output: docs/phase1/costing_check.csv (one row per line per test) + console summary
quoted in docs/phase1/costing_rule.md.

Run: python scripts/check_costing.py
"""
from __future__ import annotations

import csv
from collections import Counter
from decimal import Decimal

import _common  # noqa: F401
import config
from p1lib import sap
from p1lib.costing import line_cost, precise_unit_cost, round4, round5, unit_cost
from p1lib.load import old_boms, price_list_entries

TOL = Decimal("0.0001")
OUT = config.DOCS_DIR / "costing_check.csv"
ALIASES = config.DOCS_DIR / "supplier_aliases.csv"


def status(diff: Decimal | None) -> str:
    if diff is None:
        return "NO-PRICE"
    return "exact" if diff == 0 else ("within-tolerance" if abs(diff) <= TOL else "MISMATCH")


def main() -> None:
    pc = sap.price_conditions(config.EXPORT_DIR)
    fx = sap.fx_rates(config.EXPORT_DIR)
    cb, footer = sap.costed_bom(config.EXPORT_DIR)
    sap_totals = sap.costed_bom_totals(footer)
    pl = price_list_entries(config.PRICE_LIST_DIR, ALIASES)
    boms, _, _ = old_boms(config.OLD_BOM_DIR, ALIASES)
    rows: list[dict] = []
    counts: dict[str, Counter] = {k: Counter() for k in ("1a", "1b", "2a", "2b")}
    value_ok: dict[str, list[Decimal]] = {"1b": [], "2a": []}

    def add(test, product_id, item_no, material_id, prices_txt, expected_unit, avg, expected_value, source, notes=""):
        calc = round5(avg) if avg is not None else None
        diff = calc - expected_unit if calc is not None else None
        st = status(diff)
        counts[test][st] += 1
        rows.append({"test": test, "product_id": product_id, "item_no": item_no, "material_id": material_id,
                     "prices_used": prices_txt, "expected_unit": expected_unit, "calc_unit": calc, "diff": diff,
                     "status": st, "expected_value": expected_value, "notes": notes, "source": source})
        return calc

    on = config.COSTING_DATE
    for r in cb.itertuples():
        src = f"SAP_EXPORT_COSTED_BOM.csv line {r.source_line}"
        avg, vps = unit_cost(pc, fx, r.component_id, on)
        add("1a", r.product_id, r.item_no, r.component_id,
            " ".join(f"{v.vendor_id}:{v.net_price} {v.currency}/{v.per}@{v.fx}" for v in vps),
            r.unit_cost, avg, r.value, src)
        avg, vps = precise_unit_cost(pc, fx, pl, r.component_id, on)
        add("1b", r.product_id, r.item_no, r.component_id,
            " ".join(f"{v.vendor_id}:{v.net_price} {v.currency}/{v.per}@{v.fx}[{v.price_source}]" for v in vps),
            r.unit_cost, avg, r.value, src, "; ".join(f"{v.vendor_id}: {v.note}" for v in vps if v.note))
        _, _, val = line_cost([v.myr_per_unit for v in vps], r.qty)
        value_ok["1b"].append(val - r.value)

    t3 = []
    for b in boms:
        by_item: dict[str, list] = {}
        for p in b.supplier_prices:
            by_item.setdefault(p.item_no, []).append(p)
        for line in b.lines:
            sps = by_item[line.item_no]
            src = f"{b.path.name}!{line.sheet}!{line.row}"
            myr = [p.price / p.per * (b.fx[p.currency] if p.currency != "MYR" else 1) for p in sps]
            add("2a", b.product_id, line.item_no, line.material_id,
                " ".join(f"{p.supplier_raw}:{p.price} {p.currency}/{p.per}" for p in sps),
                line.unit_cost, sum(myr) / len(myr), line.ext_cost, src)
            _, _, val = line_cost(myr, line.qty)
            value_ok["2a"].append(val - line.ext_cost)
            avg, vps = precise_unit_cost(pc, fx, pl, line.material_id, b.costing_date)
            sheet_vendors = sorted(str(p.supplier_raw) for p in sps)
            add("2b", b.product_id, line.item_no, line.material_id,
                " ".join(f"{v.vendor_id}:{v.net_price} {v.currency}/{v.per}@{v.fx}[{v.price_source}]" for v in vps),
                line.unit_cost, avg, line.ext_cost, src,
                f"{len(vps)} SAP vendors vs {len(sheet_vendors)} sheet rows" if len(vps) != len(sps) else "")
        lab = round4(b.totals["material"] * Decimal("0.08"))
        ovh = round4(b.totals["material"] * Decimal("0.12"))
        t3.append({
            "product_id": b.product_id, "old_material": b.totals["material"],
            "lines_sum_ok": sum(ln.ext_cost for ln in b.lines) == b.totals["material"],
            "labour_ok": lab == b.totals["labour"], "overhead_ok": ovh == b.totals["overhead"],
            "product_ok": b.totals["material"] + b.totals["labour"] + b.totals["overhead"] == b.totals["product"],
            "fx_same_as_tcurr": all(sap.fx_on(fx, c, b.costing_date) == v for c, v in b.fx.items()),
            "sap_material_now": sap_totals[b.product_id],
        })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    labels = {"1a": f"SAP costed BOM {on}, SAP export prices (2 dp)",
              "1b": f"SAP costed BOM {on}, full-precision prices",
              "2a": "Old BOM FY2025, sheet's own rows + FX sheet",
              "2b": "Old BOM FY2025, SAP history + TCURR on 2025-12-31"}
    for t, c in counts.items():
        n = sum(c.values())
        ok = c["exact"] + c["within-tolerance"]
        print(f"TEST {t}  {labels[t]}: {ok}/{n} = {ok / n:.1%} within ±{TOL} (exact {c['exact']})")
    for t in ("1b", "2a"):
        d = value_ok[t]
        print(f"   value/ext = round4(qty x unit): {sum(x == 0 for x in d)}/{len(d)} exact, "
              f"max |diff| {max(abs(x) for x in d)}")
    print("   lines of 1b that use a SAP price instead of the price list:")
    for r in rows:
        if r["test"] == "1b" and r["notes"]:
            print(f"     {r['product_id']} {r['item_no']} {r['material_id']} [{r['status']}] {r['notes']}")
    print("   lines of 1a outside tolerance:", sum(1 for r in rows if r["test"] == "1a" and r["status"] == "MISMATCH"))
    print("TEST 3  totals (MYR, material only on both sides)")
    for t in t3:
        print(f"   {t['product_id']} FY2025 material {t['old_material']} -> SAP now {t['sap_material_now']} "
              f"({t['sap_material_now'] - t['old_material']:+})  lines-sum/labour/overhead/product ok: "
              f"{t['lines_sum_ok']}/{t['labour_ok']}/{t['overhead_ok']}/{t['product_ok']}  "
              f"FX sheet = TCURR: {t['fx_same_as_tcurr']}")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
