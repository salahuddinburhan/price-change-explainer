"""Task 1.7: cross-check SAP price conditions against the item manager's price lists.

Key: vendor x material x effective date (= SAP 'Valid from').
For every pair: does the price agree? SAP shows Net price rounded to 2 dp, so the
price-list price is rounded half-up to 2 dp before comparing. Currency and Per are
compared too (Per only where the price-list layout has a Per column).

Categories (column `category` in docs/phase1/sap_vs_pricelist.csv):
  match                  price, currency (and per) agree
  PRICE_CONFLICT         same key, different price                -> flag (Part C)
  CURRENCY_CONFLICT      same key, different currency             -> flag
  PER_CONFLICT           same key, different Per                  -> flag
  PL_ONLY_FUTURE         price-list quote effective after the SAP run date (2027) - expected
  PL_ONLY_NO_REPLY       yellow row / no price yet                - expected
  PL_ONLY_UNKNOWN_VENDOR supplier not in LFA1                      -> flag
  PL_ONLY_SAME_PRICE     no SAP record on that date, but the price equals the SAP price in force
                         (SAP only creates a record when the price changes) - consistent
  PL_ONLY_MISSING_IN_SAP effective on/before the run date, but SAP has no record -> flag
  SAP_ONLY               SAP record with no price-list row         -> flag
Ambiguous dd/mm vs mm/dd dates are also checked: which reading SAP confirms.

Run: python scripts/check_sap_vs_pricelist.py
"""
from __future__ import annotations

import csv
from collections import Counter
from datetime import date

import _common  # noqa: F401
import config
from p1lib import sap
from p1lib.costing import round2
from p1lib.load import price_list_entries

OUT = config.DOCS_DIR / "sap_vs_pricelist.csv"
RUN_DATE = config.COSTING_DATE  # 'Run date: 01.12.2026' on every SAP export


def main() -> None:
    pc = sap.price_conditions(config.EXPORT_DIR)
    pl = price_list_entries(config.PRICE_LIST_DIR, config.DOCS_DIR / "supplier_aliases.csv")
    sap_keys = {(r.vendor_id, r.material_id, r.valid_from): r for r in pc.itertuples()}
    sap_by_vm: dict[tuple, list] = {}
    for r in pc.itertuples():
        sap_by_vm.setdefault((r.vendor_id, r.material_id), []).append(r)
    used = set()
    out = []

    for e in pl.itertuples():
        ref = f"{e.source_file}!{e.sheet}!{e.row}"
        base = {"material_id": e.material_id, "vendor_id": e.vendor_id if isinstance(e.vendor_id, str) else "", "supplier_raw": e.supplier_raw,
                "effective_date": e.effective_date, "date_raw": e.date_raw, "pl_currency": e.currency,
                "pl_price": e.price, "pl_per": e.per if e.per == e.per else "", "remark": e.remark_raw,
                "pl_source": ref}
        if not isinstance(e.vendor_id, str):
            out.append({**base, "category": "PL_ONLY_UNKNOWN_VENDOR",
                        "detail": "supplier not in SAP LFA1 (see supplier_aliases.csv)"})
            continue
        key = (e.vendor_id, e.material_id, e.effective_date)
        s = sap_keys.get(key)
        date_note = ""
        if e.date_ambiguous:
            d = e.effective_date
            swapped = date(d.year, d.day, d.month)
            alt = sap_keys.get((e.vendor_id, e.material_id, swapped))
            if s is not None:
                date_note = "ambiguous date: dd/mm confirmed by SAP"
            elif alt is not None:
                date_note = f"ambiguous date: SAP has mm/dd reading {swapped}"
            else:
                date_note = "ambiguous date: SAP confirms neither reading"
        if s is None:
            if e.no_reply or e.price is None:
                cat, detail = "PL_ONLY_NO_REPLY", "yellow / no price yet"
            elif e.effective_date and e.effective_date > RUN_DATE:
                cat, detail = "PL_ONLY_FUTURE", "quote effective after the SAP run date"
            elif (cur := next((r for r in sap_by_vm.get((e.vendor_id, e.material_id), [])
                                if r.valid_from <= e.effective_date <= r.valid_to), None)) is not None \
                    and e.price is not None and round2(e.price) == cur.net_price and e.currency == cur.currency:
                cat = "PL_ONLY_SAME_PRICE"
                detail = (f"price unchanged: SAP keeps its record from {cur.valid_from} "
                          f"(line {cur.source_line}); SAP creates a record only when the price changes")
            else:
                near = [r.valid_from for r in sap_by_vm.get((e.vendor_id, e.material_id), [])]
                cat = "PL_ONLY_MISSING_IN_SAP"
                detail = ("SAP has this vendor/material only from " + ", ".join(map(str, sorted(near)))) if near \
                    else "SAP has no info record for this vendor and material"
            out.append({**base, "category": cat, "detail": "; ".join(x for x in (detail, date_note) if x)})
            continue
        used.add(key)
        problems = []
        if e.currency != s.currency:
            problems.append(("CURRENCY_CONFLICT", f"SAP {s.currency}"))
        if e.price is not None and round2(e.price) != s.net_price:
            problems.append(("PRICE_CONFLICT", f"SAP {s.net_price} vs price list {e.price}"))
        if e.per == e.per and e.per is not None and int(e.per) != s.per:
            problems.append(("PER_CONFLICT", f"SAP per {s.per} vs price list {int(e.per)}"))
        cat = problems[0][0] if problems else "match"
        detail = "; ".join(p[1] for p in problems)
        out.append({**base, "category": cat, "sap_price": s.net_price, "sap_currency": s.currency, "sap_per": s.per,
                    "sap_valid_to": s.valid_to, "sap_source": f"SAP_EXPORT_PRICE_CONDITIONS.csv line {s.source_line}",
                    "detail": "; ".join(x for x in (detail, date_note) if x)})

    for key, s in sap_keys.items():
        if key not in used:
            out.append({"material_id": s.material_id, "vendor_id": s.vendor_id, "supplier_raw": s.vendor_name,
                        "effective_date": s.valid_from, "category": "SAP_ONLY", "sap_price": s.net_price,
                        "sap_currency": s.currency, "sap_per": s.per, "sap_valid_to": s.valid_to,
                        "sap_source": f"SAP_EXPORT_PRICE_CONDITIONS.csv line {s.source_line}",
                        "detail": "no price-list row for this vendor, material and date"})

    fields = ["category", "material_id", "vendor_id", "supplier_raw", "effective_date", "date_raw", "pl_currency",
              "pl_price", "pl_per", "sap_currency", "sap_price", "sap_per", "sap_valid_to", "detail", "remark",
              "pl_source", "sap_source"]
    out.sort(key=lambda r: (r["category"] == "match", r["category"], r["material_id"], str(r["effective_date"])))
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    c = Counter(r["category"] for r in out)
    print(f"{len(pl)} price-list rows, {len(pc)} SAP conditions")
    for k, v in sorted(c.items()):
        print(f"  {k:24s} {v}")
    amb = Counter(r["detail"].split("; ")[-1] for r in out if "ambiguous" in r.get("detail", ""))
    print("  ambiguous dates:", dict(amb))
    for r in out:
        if r["category"] not in ("match", "PL_ONLY_FUTURE", "PL_ONLY_NO_REPLY", "PL_ONLY_SAME_PRICE") or "mm/dd" in r.get("detail", ""):
            print(f"  {r['category']:24s} {r['material_id']} {r['vendor_id'] or '-':6s} {r['supplier_raw'][:28]:28s} "
                  f"{r['effective_date']} {r['detail']}  [{r.get('pl_source') or r.get('sap_source')}]")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
