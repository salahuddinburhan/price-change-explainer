"""Item manager's Excel price lists: 4 layouts, detected from the header row.

Each data row keeps source_file / sheet / row so every reason can be traced.
Safety: the workbook is opened with openpyxl, which never calculates formulas.
It is opened with data_only=False on purpose: a formula cell then shows up as its
formula text (data_type 'f') and is kept as text and flagged, instead of silently
taking Excel's cached result. No cell content is ever executed.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl

from ..clean.dates import excel_date
from ..clean.ids import is_fixed_supplier, origin, strip
from ..clean.issues import IssueLog
from ..clean.numbers import excel_per, excel_price
from ..clean.remarks import clean_remark, reason_status
from ._excel import YELLOW, cell_text, fill_rgb, is_formula

LAYOUTS = {
    ("Date", "Supplier", "Cur", "Price", "Why"): "A",
    ("Eff. Date", "Supplier Name", "Origin", "CCY", "UOM Qty", "Unit Price", "chg %", "Supplier remarks", "Recv"): "B",
    ("No.", "Date", "Vendor", "Curr", "Before", "After", "Chg", "Remarks"): "C",
    ("Supplier", "Local/OS", "Effective", "Cur", "Per", "Old Price", "New Price", "%", "Reason (supplier)",
     "Date rec'd"): "D",
}
COLUMN_MAP = {
    "A": {"date": "Date", "supplier": "Supplier", "currency": "Cur", "price": "Price", "remark": "Why"},
    "B": {"date": "Eff. Date", "supplier": "Supplier Name", "origin": "Origin", "currency": "CCY", "per": "UOM Qty",
          "price": "Unit Price", "chg": "chg %", "remark": "Supplier remarks", "received": "Recv"},
    "C": {"seq": "No.", "date": "Date", "supplier": "Vendor", "currency": "Curr", "old_price": "Before",
          "price": "After", "chg": "Chg", "remark": "Remarks"},
    "D": {"supplier": "Supplier", "origin": "Local/OS", "date": "Effective", "currency": "Cur", "per": "Per",
          "old_price": "Old Price", "price": "New Price", "chg": "%", "remark": "Reason (supplier)",
          "received": "Date rec'd"},
}
FILE_RE = re.compile(r"^PriceList_(\d+)_(.+)\.xlsx$", re.I)
_SEPARATOR = re.compile(r"^-+\s*\d{4}\s*-+$")


@dataclass
class PriceListEntry:
    material_id: str
    supplier_raw: str
    effective_date: date | None
    date_raw: str
    date_ambiguous: bool
    currency: str
    price: Decimal | None
    price_raw: str
    per: int | None  # None = not in the layout, filled from SAP during cleaning
    per_source: str  # price list | SAP | none
    origin: str | None
    fixed_supplier: bool
    old_price: Decimal | None
    remark: str  # trimmed only; typos kept
    reason_status: str  # explained | vague | none | no_reply
    no_reply: bool
    received_raw: str
    layout: str
    source_file: str
    sheet: str
    row: int
    vendor_id: str | None = None  # set during cleaning
    flags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["flags"] = ";".join(self.flags)
        return d


@dataclass
class PriceListFile:
    path: Path
    material_id: str
    layout: str
    sheet: str
    header_row: int
    entries: list[PriceListEntry]
    yellow_cells: int
    merged_ranges: int
    separator_rows: int


def detect_layout(ws) -> tuple[str, int, list[str]]:
    for row in ws.iter_rows(min_row=1, max_row=15):
        values = tuple(strip(c.value) for c in row if strip(c.value))
        if values in LAYOUTS:
            return LAYOUTS[values], row[0].row, [strip(c.value) for c in row]
    raise ValueError("no known header row (expected one of the 4 price-list layouts)")


def read_price_list(path: Path, issues: IssueLog) -> PriceListFile:
    m = FILE_RE.match(path.name)
    if not m:
        raise ValueError("file name is not PriceList_<item>_<NAME>.xlsx")
    material_id = m.group(1)
    wb = openpyxl.load_workbook(path, data_only=False)
    ws = wb.worksheets[0]
    if len(wb.worksheets) > 1:
        issues.add("extra-sheets", "info", f"only the first sheet '{ws.title}' is read; also has {wb.sheetnames[1:]}",
                   source_file=path.name)
    layout, header_row, header = detect_layout(ws)
    col = {name: header.index(text) for name, text in COLUMN_MAP[layout].items()}
    where = {"source_file": path.name, "sheet": ws.title, "material_id": material_id}

    # the item code written in the sheet must agree with the file name
    above = " ".join(strip(c.value) for r in ws.iter_rows(max_row=header_row - 1) for c in r if c.value is not None)
    codes = set(re.findall(r"\b(1\d{5})\b", above))
    if codes and material_id not in codes:
        issues.add("item-code-mismatch", "warning", f"file name says {material_id}, sheet says {sorted(codes)}",
                   **where)

    entries: list[PriceListEntry] = []
    yellow_total, separators, current_supplier = 0, 0, ""
    for row in ws.iter_rows(min_row=header_row + 1):
        r = row[0].row
        cells = list(row) + [None] * (len(header) - len(row))

        def cell(name):
            return cells[col[name]] if name in col and cells[col[name]] is not None else None

        def val(name):
            c = cell(name)
            if c is None:
                return None
            if is_formula(c):
                issues.add("formula-cell", "warning", f"cell {c.coordinate} holds a formula; kept as text, not run",
                           row=r, value=str(c.value)[:60], **where)
                return str(c.value)
            return c.value

        texts = [cell_text(c) for c in row if c is not None]
        if not any(texts):
            continue
        if _SEPARATOR.match(texts[0]) and not any(texts[1:]):
            separators += 1
            continue
        flags: list[str] = []
        loc = {**where, "row": r}

        supplier = strip(val("supplier"))
        if layout == "D":  # supplier only on the first row of its block (merged cells): fill down
            if supplier:
                current_supplier = supplier
            else:
                supplier = current_supplier
        if not supplier:
            flags.append("supplier-missing")
            issues.add("supplier-missing", "warning", "row has no supplier name", **loc)

        d = excel_date(val("date"))
        if d.value is None:
            flags.append("date-unreadable")
            issues.add("date-unreadable", "warning", f"date '{d.raw}' could not be read", value=d.raw, **loc)
        if d.ambiguous:
            flags.append("date-ambiguous")
            issues.add("date-ambiguous", "warning",
                       f"'{d.raw}' could be day/month or month/day; read as {d.value} (day/month)", value=d.raw, **loc)

        cur = strip(val("currency")).upper()
        p = excel_price(val("price"))
        if p.kind.startswith("text"):
            flags.append("price-was-text")
            issues.add("price-text", "info", f"price stored as text '{p.raw}', read as {p.value}", value=p.raw, **loc)
        if p.currency_in_text and p.currency_in_text != cur:
            flags.append("price-currency-differs")
            issues.add("price-currency-differs", "warning",
                       f"price text says {p.currency_in_text}, currency column says {cur}", value=p.raw, **loc)
        if p.kind == "unparsed":
            flags.append("price-unreadable")
            issues.add("price-unreadable", "warning", f"price '{p.raw}' could not be read", value=p.raw, **loc)

        per, per_source = None, "none"
        if "per" in col:
            per, per_kind = excel_per(val("per"))
            per_source = "price list" if per is not None else "none"
            if per_kind == "text-pc":
                issues.add("per-pc", "info", "Per written as 'pc', read as 1", **loc)

        oldp = excel_price(val("old_price")) if "old_price" in col else None
        yellow = [c.coordinate for c in row if c is not None and fill_rgb(c) == YELLOW]
        yellow_total += len(yellow)
        remark = clean_remark(val("remark"))
        status = reason_status(remark, bool(yellow))
        if yellow:
            flags.append("no-reply")
            issues.add("no-reply", "warning", "yellow row: no reply yet from the supplier", value=remark, **loc)
        origin_raw = val("origin") if "origin" in col else None

        entries.append(PriceListEntry(
            material_id=material_id, supplier_raw=supplier, effective_date=d.value, date_raw=d.raw,
            date_ambiguous=d.ambiguous, currency=cur, price=p.value, price_raw=p.raw, per=per, per_source=per_source,
            origin=origin(origin_raw) if origin_raw is not None else None,
            fixed_supplier=is_fixed_supplier(origin_raw), old_price=oldp.value if oldp else None, remark=remark,
            reason_status=status, no_reply=bool(yellow), received_raw=cell_text(cell("received")), layout=layout,
            source_file=path.name, sheet=ws.title, row=r, flags=flags,
        ))
    wb.close()
    return PriceListFile(path, material_id, layout, ws.title, header_row, entries, yellow_total,
                         len(ws.merged_cells.ranges), separators)
