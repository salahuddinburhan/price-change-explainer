"""Reader for the frozen FY2025 costing sheets (`Old Product Bom/OldBOM_FY2025_*.xlsx`).

Sheet 'Costing FY2025': category heading rows, item rows (Item in col A) followed
by one row per extra supplier (col A empty, often merged), sub-total rows and a
totals block (material, labour 8%, overhead 12%, product cost).
Sheet 'FX Rates': the MYR rates used. Sheet 'Summary': totals by category.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl

from .parsing import excel_per, excel_price, fill_rgb, origin, strip

_FILE_RE = re.compile(r"^OldBOM_FY(\d{4})_(\d+)_(.+)\.xlsx$")
HEADER = ["Item", "Part No", "Part Description", "Qty", "UoM", "Supplier", "Origin", "Cur", "Price", "Per",
          "MYR / unit", "Unit Cost (avg)", "Ext. Cost", "% of Matl"]


def _dec(v) -> Decimal | None:
    p = excel_price(v)
    return p.value


@dataclass
class OldBomSupplierPrice:
    product_id: str
    item_no: str
    material_id: str
    supplier_raw: str
    origin: str | None
    currency: str
    price: Decimal | None
    price_raw: str
    per: int | None
    per_raw: str
    myr_per_unit: Decimal | None
    source_file: str
    sheet: str
    row: int
    issues: list[str] = field(default_factory=list)

    def as_dict(self):
        d = asdict(self)
        d["issues"] = ";".join(self.issues)
        return d


@dataclass
class OldBomLine:
    product_id: str
    item_no: str
    material_id: str
    description: str
    category: str
    qty: Decimal | None
    uom: str
    unit_cost: Decimal | None
    ext_cost: Decimal | None
    pct_of_material: Decimal | None
    n_suppliers: int
    source_file: str
    sheet: str
    row: int
    issues: list[str] = field(default_factory=list)

    def as_dict(self):
        d = asdict(self)
        d["issues"] = ";".join(self.issues)
        return d


@dataclass
class OldBom:
    path: Path
    product_id: str
    product_desc: str
    costing_date: date | None
    header_row: int
    lines: list[OldBomLine]
    supplier_prices: list[OldBomSupplierPrice]
    subtotals: dict[str, Decimal]
    totals: dict[str, Decimal]  # material, labour, overhead, product
    fx: dict[str, Decimal]
    fx_valid_from: dict[str, date | None]
    summary: list[dict]
    rule_text: str
    merged: list[str]
    fills: dict[str, int]
    sheets: list[str]
    dims: dict[str, str]


def read_old_bom(path: Path) -> OldBom:
    m = _FILE_RE.match(path.name)
    if not m:
        raise ValueError(f"unexpected file name {path.name}")
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Costing FY2025"]
    fills: dict[str, int] = {}
    for row in ws.iter_rows():
        for c in row:
            rgb = fill_rgb(c)
            if rgb:
                fills[rgb] = fills.get(rgb, 0) + 1

    header_row = next(r[0].row for r in ws.iter_rows(max_row=20) if [strip(c.value) for c in r][:14] == HEADER)
    product_id = strip(ws["C2"].value)
    product_desc = strip(ws["F2"].value)
    cd = ws["G3"].value
    costing_date = cd.date() if isinstance(cd, datetime) else None

    lines: list[OldBomLine] = []
    prices: list[OldBomSupplierPrice] = []
    subtotals, totals = {}, {}
    category, current, rule_text = "", None, ""
    for row in ws.iter_rows(min_row=header_row + 1):
        v = [c.value for c in row] + [None] * (14 - len(row))
        a = strip(v[0])
        r = row[0].row
        if not any(strip(x) for x in v):
            continue
        if a.lower().startswith("sub-total"):
            subtotals[a] = _dec(v[12])
            continue
        if a.startswith("TOTAL MATERIAL"):
            totals["material"] = _dec(v[12]); continue
        if a.startswith("Assembly labour"):
            totals["labour"] = _dec(v[12]); continue
        if a.startswith("Factory overhead"):
            totals["overhead"] = _dec(v[12]); continue
        if a.startswith("TOTAL PRODUCT"):
            totals["product"] = _dec(v[12]); continue
        if a.startswith("Unit cost ="):
            rule_text = a; continue
        if a and not any(strip(x) for x in v[1:]):  # category heading, e.g. 'PLASTIC PARTS'
            category = a.title(); continue

        if a:  # new item line
            issues = []
            pid = strip(v[1])
            if not re.fullmatch(r"1\d{5}", pid):
                issues.append(f"part-no-unexpected:{pid}")
            current = OldBomLine(
                product_id=product_id, item_no=a.zfill(4), material_id=pid, description=strip(v[2]),
                category=category, qty=_dec(v[3]), uom=strip(v[4]), unit_cost=_dec(v[11]), ext_cost=_dec(v[12]),
                pct_of_material=_dec(v[13]), n_suppliers=0, source_file=path.name, sheet=ws.title, row=r,
                issues=issues,
            )
            lines.append(current)
        elif current is None or not strip(v[5]):
            raise ValueError(f"{path.name}:{r}: row outside an item: {v}")

        # every item row and continuation row carries one supplier price
        pp = excel_price(v[8])
        per, _ = excel_per(v[9])
        issues = []
        if pp.kind.startswith("text"):
            issues.append("price-stored-as-text")
        if pp.value is None:
            issues.append(f"price-{pp.kind}")
        prices.append(
            OldBomSupplierPrice(
                product_id=product_id, item_no=current.item_no, material_id=current.material_id,
                supplier_raw=strip(v[5]), origin=origin(v[6]), currency=strip(v[7]).upper(), price=pp.value,
                price_raw=pp.raw, per=per, per_raw=strip(v[9]), myr_per_unit=_dec(v[10]), source_file=path.name,
                sheet=ws.title, row=r, issues=issues,
            )
        )
        current.n_suppliers += 1

    fxs = wb["FX Rates"]
    fx, fx_from = {}, {}
    for row in fxs.iter_rows(min_row=3, values_only=True):
        if row and strip(row[0]):
            fx[strip(row[0])] = _dec(row[1])
            vf = row[2]
            fx_from[strip(row[0])] = vf.date() if isinstance(vf, datetime) else None

    summary = []
    sm = wb["Summary"]
    for row in sm.iter_rows(min_row=3, values_only=True):
        if row and strip(row[0]):
            summary.append({"category": strip(row[0]), "parts": row[1], "material_cost": _dec(row[2])})

    return OldBom(
        path=path, product_id=product_id, product_desc=product_desc, costing_date=costing_date,
        header_row=header_row, lines=lines, supplier_prices=prices, subtotals=subtotals, totals=totals,
        fx=fx, fx_valid_from=fx_from, summary=summary, rule_text=rule_text,
        merged=[str(x) for x in ws.merged_cells.ranges], fills=fills, sheets=wb.sheetnames,
        dims={s.title: s.dimensions for s in wb.worksheets},
    )


def read_all(old_bom_dir: Path) -> list[OldBom]:
    return [read_old_bom(p) for p in sorted(old_bom_dir.glob("OldBOM_FY*_*.xlsx"))]
