"""Frozen FY2025 costing sheets: `Old Product Bom/OldBOM_FY<yyyy>_<product>_<NAME>.xlsx`.

Sheet 'Costing FY2025': category headings, item rows (Item in column A) followed by
one row per extra supplier (column A empty, often merged), sub-totals, a totals block.
Sheet 'FX Rates': the MYR rates used. Sheet 'Summary': redundant (not used).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl

from ..clean.ids import item_no, origin, strip
from ..clean.issues import IssueLog
from ..clean.numbers import excel_per, excel_price
from ._excel import is_formula

FILE_RE = re.compile(r"^OldBOM_FY(\d{4})_(\d+)_(.+)\.xlsx$", re.I)
HEADER = ["Item", "Part No", "Part Description", "Qty", "UoM", "Supplier", "Origin", "Cur", "Price", "Per",
          "MYR / unit", "Unit Cost (avg)", "Ext. Cost", "% of Matl"]


@dataclass
class OldVendorPrice:
    product_id: str
    item_no: str
    material_id: str
    supplier_raw: str
    origin: str | None
    currency: str
    price: Decimal | None
    per: int | None
    myr_per_unit: Decimal | None
    source_file: str
    sheet: str
    row: int
    vendor_id: str | None = None

    def as_dict(self):
        return asdict(self)


@dataclass
class OldLine:
    product_id: str
    item_no: str
    material_id: str
    description: str
    category: str
    qty: Decimal | None
    uom: str
    unit_cost: Decimal | None
    ext_cost: Decimal | None
    source_file: str
    sheet: str
    row: int
    n_suppliers: int = 0

    def as_dict(self):
        return asdict(self)


@dataclass
class OldBom:
    path: Path
    product_id: str
    product_desc: str
    costing_date: date | None
    lines: list[OldLine]
    vendor_prices: list[OldVendorPrice]
    totals: dict[str, Decimal]
    fx: dict[str, Decimal]
    fx_valid_from: date | None
    merged_ranges: int = 0
    notes: list[str] = field(default_factory=list)


def _num(v) -> Decimal | None:
    return excel_price(v).value


def read_old_bom(path: Path, issues: IssueLog) -> OldBom:
    m = FILE_RE.match(path.name)
    if not m:
        raise ValueError("file name is not OldBOM_FY<year>_<product>_<NAME>.xlsx")
    wb = openpyxl.load_workbook(path, data_only=False)
    sheet_name = next((s for s in wb.sheetnames if s.lower().startswith("costing")), None)
    if sheet_name is None:
        raise ValueError(f"no 'Costing' sheet (sheets: {wb.sheetnames})")
    ws = wb[sheet_name]
    where = {"source_file": path.name, "sheet": ws.title}
    for row in ws.iter_rows():
        for c in row:
            if is_formula(c):
                issues.add("formula-cell", "warning", f"cell {c.coordinate} holds a formula; kept as text, not run",
                           row=c.row, value=str(c.value)[:60], **where)

    header_row = next((r[0].row for r in ws.iter_rows(max_row=25) if [strip(c.value) for c in r][:14] == HEADER), None)
    if header_row is None:
        raise ValueError("no costing header row (Item / Part No / ... / % of Matl)")
    product_id = strip(ws["C2"].value)
    if product_id != m.group(2):
        issues.add("product-id-mismatch", "warning", f"file name says {m.group(2)}, sheet says {product_id}", **where)
    cd = ws["G3"].value
    costing_date = cd.date() if isinstance(cd, datetime) else None

    lines: list[OldLine] = []
    prices: list[OldVendorPrice] = []
    totals: dict[str, Decimal] = {}
    category, current = "", None
    for row in ws.iter_rows(min_row=header_row + 1):
        v = [c.value for c in row] + [None] * (14 - len(row))
        a = strip(v[0])
        r = row[0].row
        if not any(strip(x) for x in v):
            continue
        low = a.lower()
        if low.startswith("sub-total"):
            continue
        for key, label in (("material", "total material"), ("labour", "assembly labour"),
                           ("overhead", "factory overhead"), ("product", "total product")):
            if low.startswith(label):
                totals[key] = _num(v[12])
                break
        else:
            if low.startswith("unit cost ="):
                continue
            if a and not any(strip(x) for x in v[1:]):  # category heading
                category = a.title()
                continue
            if a:
                current = OldLine(product_id, item_no(a), strip(v[1]), strip(v[2]), category, _num(v[3]),
                                  strip(v[4]), _num(v[11]), _num(v[12]), path.name, ws.title, r)
                lines.append(current)
            elif current is None or not strip(v[5]):
                issues.add("unexpected-row", "warning", "row is not an item, supplier, sub-total or total; skipped",
                           row=r, value=" | ".join(strip(x) for x in v if strip(x))[:80], **where)
                continue
            per, _ = excel_per(v[9])
            prices.append(OldVendorPrice(product_id, current.item_no, current.material_id, strip(v[5]),
                                         origin(v[6]), strip(v[7]).upper(), _num(v[8]), per, _num(v[10]),
                                         path.name, ws.title, r))
            current.n_suppliers += 1
    for key in ("material", "labour", "overhead", "product"):
        if key not in totals:
            issues.add("total-missing", "warning", f"no {key} total found", **where)

    fx, fx_from = {}, None
    if "FX Rates" in wb.sheetnames:
        for row in wb["FX Rates"].iter_rows(min_row=3, values_only=True):
            if row and strip(row[0]):
                fx[strip(row[0]).upper()] = _num(row[1])
                if isinstance(row[2], datetime):
                    fx_from = row[2].date()
    else:
        issues.add("fx-sheet-missing", "error", "no 'FX Rates' sheet", source_file=path.name)
    merged = len(ws.merged_cells.ranges)
    wb.close()
    return OldBom(path, product_id, strip(ws["F2"].value), costing_date, lines, prices, totals, fx, fx_from, merged)
