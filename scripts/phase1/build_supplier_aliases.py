"""Task 1.5: map every supplier name variant to an SAP vendor ID.

Output: docs/phase1/supplier_aliases.csv (one row per distinct spelling).
The `reviewed` column is filled by hand once; a re-run keeps those values.

Run: python scripts/build_supplier_aliases.py
"""
from __future__ import annotations

import csv
from collections import defaultdict

import _common  # noqa: F401
import config
from p1lib import oldbom, pricelists, sap
from p1lib.suppliers import MARGIN, THRESHOLD, match

OUT = config.DOCS_DIR / "supplier_aliases.csv"
FIELDS = ["alias", "normalised", "vendor_id", "vendor_name", "method", "score", "runner_up", "runner_up_score",
          "status", "occurrences", "in_price_lists", "in_old_boms", "example_source", "reviewed", "review_note"]


def main() -> None:
    v = sap.vendors(config.EXPORT_DIR)
    vendors = list(zip(v.vendor_id, v.vendor_name))

    seen: dict[str, dict] = defaultdict(lambda: {"n": 0, "pl": set(), "ob": set(), "ex": None})
    for f in pricelists.read_all(config.PRICE_LIST_DIR):
        for e in f.entries:
            s = seen[e.supplier_raw]
            s["n"] += 1
            s["pl"].add(e.material_id)
            s["ex"] = s["ex"] or f"{e.source_file}!{e.sheet}!{e.row}"
    for b in oldbom.read_all(config.OLD_BOM_DIR):
        for p in b.supplier_prices:
            s = seen[p.supplier_raw]
            s["n"] += 1
            s["ob"].add(p.product_id)
            s["ex"] = s["ex"] or f"{p.source_file}!{p.sheet}!{p.row}"
    for _, name in vendors:  # the canonical names map to themselves
        seen[name]

    previous = {}
    if OUT.exists():
        with open(OUT, newline="", encoding="utf-8") as f:
            previous = {r["alias"]: r for r in csv.DictReader(f)}

    rows = []
    for alias in sorted(seen, key=str.upper):
        m = match(alias, vendors)
        s = seen[alias]
        prev = previous.get(alias, {})
        rows.append({
            "alias": alias, "normalised": m.normalised, "vendor_id": m.vendor_id or "",
            "vendor_name": m.vendor_name or "", "method": m.method, "score": m.score,
            "runner_up": m.runner_up or "", "runner_up_score": m.runner_up_score, "status": m.status,
            "occurrences": s["n"], "in_price_lists": " ".join(sorted(s["pl"])),
            "in_old_boms": " ".join(sorted(s["ob"])), "example_source": s["ex"] or "LFA1",
            "reviewed": prev.get("reviewed", ""), "review_note": prev.get("review_note", ""),
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)

    flagged = [r for r in rows if r["status"] == "flagged"]
    print(f"{len(rows)} spellings -> {OUT}  (threshold {THRESHOLD}, margin {MARGIN})")
    for meth in ("exact", "prefix", "fuzzy", "unmatched"):
        print(f"  {meth:9s} {sum(r['method'] == meth for r in rows)}")
    for r in flagged:
        print(f"  FLAGGED {r['alias']!r} ({r['occurrences']} rows, items {r['in_price_lists']}) "
              f"best guess {r['runner_up']!r} {r['runner_up_score']}")


if __name__ == "__main__":
    main()
