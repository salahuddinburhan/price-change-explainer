"""Task 2.12: cut the real folders down to the 3 sample products and only their items.

Same folder layout and file formats as the real data, so the app reads it unchanged:
  sample_data/exports/            6 SAP files (only the sample products' rows)
  sample_data/company_files/price_lists/        price lists of the sample products' items
  sample_data/company_files/Old Product Bom/    old BOMs of the sample products
The evaluation products (200003, 200008, 200011) are never included; the script checks it.
The course data is fictional (SUBMISSION.md 3.6), so this cut can ship with the installer.

Run: python sample_data/make_sample.py --exports <real exports> --company <real company_files>
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

SAMPLE_PRODUCTS = ["200005", "200009", "200012"]
EVAL_PRODUCTS = ["200003", "200008", "200011"]
HERE = Path(__file__).resolve().parent


def sap_id(s: str) -> str:
    return s.strip().lstrip("0")


def cut_report(src: Path, dst: Path, keep_row, group_of_footer) -> int:
    """Keep header/page lines, data rows where keep_row(cells) is True, group footers whose
    group still has rows (count recomputed), and the grand total (recomputed)."""
    out, counts, kept = [], {}, 0
    lines = src.read_text(encoding="utf-8-sig").splitlines()
    for ln in lines:
        cells = ln.split(";")
        if ln[:1].isdigit():
            if keep_row(cells):
                out.append(ln)
                kept += 1
                g = group_of_footer(None, cells)
                counts[g] = counts.get(g, 0) + 1
        elif ln.startswith("**"):
            out.append(re.sub(r";\d+;", f";{kept};", ln, count=1))
        elif ln.startswith("*"):
            g = group_of_footer(ln, None)
            if counts.get(g):
                out.append(re.sub(r":;\d+;", f":;{counts[g]};", ln, count=1))
        else:
            out.append(ln)
    dst.write_text("\n".join(out) + "\n", encoding="utf-8")
    return kept


def cut_se16(src: Path, dst: Path, keep) -> int:
    lines = src.read_text(encoding="utf-8-sig").splitlines()
    start = next(i for i, ln in enumerate(lines) if "\t" in ln)
    rows = [ln for ln in lines[start + 1:] if ln.strip() and keep(ln.split("\t"))]
    head = [re.sub(r"(Number of entries selected:\s+)\d+", rf"\g<1>{len(rows)}", ln) for ln in lines[:start + 1]]
    dst.write_text("\n".join(head + rows) + "\n", encoding="utf-8")
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exports", required=True, type=Path)
    ap.add_argument("--company", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=HERE)
    a = ap.parse_args()
    assert not set(SAMPLE_PRODUCTS) & set(EVAL_PRODUCTS)
    exp_out, com_out = a.out / "exports", a.out / "company_files"
    for d in (exp_out, com_out):
        if d.exists():
            shutil.rmtree(d)
    (com_out / "price_lists").mkdir(parents=True)
    (com_out / "Old Product Bom").mkdir(parents=True)
    exp_out.mkdir(parents=True)
    prods = set(SAMPLE_PRODUCTS)

    # BOM rows of the sample products -> their items
    items = set()
    for ln in (a.exports / "SAP_EXPORT_BOM.csv").read_text(encoding="utf-8-sig").splitlines():
        c = ln.split(";")
        if ln[:1].isdigit() and sap_id(c[0]) in prods:
            items.add(sap_id(c[3]))

    def prod_group(ln, cells):
        return sap_id(cells[0]) if cells else sap_id(re.search(r"(\d{6,})", ln).group(1))

    n_bom = cut_report(a.exports / "SAP_EXPORT_BOM.csv", exp_out / "SAP_EXPORT_BOM.csv",
                       lambda c: sap_id(c[0]) in prods, prod_group)
    n_cost = cut_report(a.exports / "SAP_EXPORT_COSTED_BOM.csv", exp_out / "SAP_EXPORT_COSTED_BOM.csv",
                        lambda c: sap_id(c[0]) in prods, prod_group)
    vendors = set()

    def keep_cond(c):
        ok = sap_id(c[2]) in items
        if ok:
            vendors.add(sap_id(c[0]))
        return ok

    n_cond = cut_report(a.exports / "SAP_EXPORT_PRICE_CONDITIONS.csv", exp_out / "SAP_EXPORT_PRICE_CONDITIONS.csv",
                        keep_cond, prod_group)
    n_mara = cut_se16(a.exports / "SE16_MARA.txt", exp_out / "SE16_MARA.txt",
                      lambda c: sap_id(c[0]) in items | prods)
    n_lfa1 = cut_se16(a.exports / "SE16_LFA1.txt", exp_out / "SE16_LFA1.txt", lambda c: sap_id(c[0]) in vendors)
    shutil.copy2(a.exports / "SE16_TCURR.txt", exp_out / "SE16_TCURR.txt")

    n_pl = 0
    for p in sorted((a.company / "price_lists").glob("PriceList_*.xlsx")):
        if p.name.split("_")[1] in items:
            shutil.copy2(p, com_out / "price_lists" / p.name)
            n_pl += 1
    n_ob = 0
    for p in sorted((a.company / "Old Product Bom").glob("OldBOM_FY*_*.xlsx")):
        pid = p.name.split("_")[2]
        assert pid not in EVAL_PRODUCTS or pid not in prods
        if pid in prods:
            shutil.copy2(p, com_out / "Old Product Bom" / p.name)
            n_ob += 1

    # guard: no evaluation product anywhere in the cut
    for f in exp_out.iterdir():
        text = f.read_text(encoding="utf-8")
        for pid in EVAL_PRODUCTS:
            assert not re.search(rf"(^|;)0*{pid};", text, re.M), f"{pid} leaked into {f.name}"
    assert not any(pid in p.name for pid in EVAL_PRODUCTS for p in (com_out / "Old Product Bom").iterdir())
    print(f"products {sorted(prods)}: {len(items)} items, BOM {n_bom}, costed {n_cost}, conditions {n_cond}, "
          f"MARA {n_mara}, LFA1 {n_lfa1}, price lists {n_pl}, old BOMs {n_ob} -> {a.out}")


if __name__ == "__main__":
    main()
