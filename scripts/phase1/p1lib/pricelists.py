"""Reader for the item manager's Excel price lists (49 files, 4 layouts).

Each data row becomes one `price_list_entries` record that keeps its source
file, sheet and row, so every reason can be traced back (README requirement).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl

from .parsing import (
    YELLOW,
    excel_date,
    excel_per,
    excel_price,
    fill_rgb,
    is_blank_remark,
    origin,
    strip,
)

# header text (first header cell .. ) -> layout code
LAYOUTS = {
    ("Date", "Supplier", "Cur", "Price", "Why"): "A",
    ("Eff. Date", "Supplier Name", "Origin", "CCY", "UOM Qty", "Unit Price", "chg %", "Supplier remarks", "Recv"): "B",
    ("No.", "Date", "Vendor", "Curr", "Before", "After", "Chg", "Remarks"): "C",
    ("Supplier", "Local/OS", "Effective", "Cur", "Per", "Old Price", "New Price", "%", "Reason (supplier)", "Date rec'd"): "D",
}

# layout -> target field -> header text
COLUMN_MAP = {
    "A": {"date": "Date", "supplier": "Supplier", "currency": "Cur", "price": "Price", "remark": "Why"},
    "B": {"date": "Eff. Date", "supplier": "Supplier Name", "origin": "Origin", "currency": "CCY", "per": "UOM Qty",
          "price": "Unit Price", "chg": "chg %", "remark": "Supplier remarks", "received": "Recv"},
    "C": {"seq": "No.", "date": "Date", "supplier": "Vendor", "currency": "Curr", "old_price": "Before",
          "price": "After", "chg": "Chg", "remark": "Remarks"},
    "D": {"supplier": "Supplier", "origin": "Local/OS", "date": "Effective", "currency": "Cur", "per": "Per",
          "old_price": "Old Price", "price": "New Price", "chg": "%", "remark": "Reason (supplier)", "received": "Date rec'd"},
}

_FILE_RE = re.compile(r"^PriceList_(\d+)_(.+)\.xlsx$")
_SEPARATOR = re.compile(r"^-+\s*\d{4}\s*-+$")


@dataclass
class PriceListEntry:
    material_id: str
    supplier_raw: str
    supplier_filled_down: bool
    effective_date: date | None
    date_raw: str
    date_kind: str
    date_ambiguous: bool
    currency: str
    price: Decimal | None
    price_raw: str
    price_kind: str
    price_currency_in_text: str | None
    per: int | None
    per_raw: str
    per_kind: str
    origin: str | None
    old_price: Decimal | None
    old_price_raw: str
    chg_raw: str
    remark_raw: str
    remark_blank: bool
    no_reply: bool  # row has yellow (FFF2CC) cells
    yellow_cells: str
    received_raw: str
    layout: str
    source_file: str
    sheet: str
    row: int
    issues: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["issues"] = ";".join(self.issues)
        return d


@dataclass
class PriceListFile:
    path: Path
    material_id_from_name: str
    material_id_in_sheet: str | None
    description_in_sheet: str | None
    layout: str
    sheet: str
    header_row: int
    max_row: int
    max_col: int
    merged: list[str]
    fills: dict[str, int]
    separator_rows: list[int]
    blank_rows: list[int]
    entries: list[PriceListEntry]


def detect_layout(ws) -> tuple[str, int, list[str]]:
    for row in ws.iter_rows(min_row=1, max_row=15):
        values = tuple(strip(c.value) for c in row if strip(c.value))
        if values in LAYOUTS:
            return LAYOUTS[values], row[0].row, [strip(c.value) for c in row]
    raise ValueError(f"{ws.parent} / {ws.title}: no known header row")


def _material_in_sheet(ws, header_row: int) -> tuple[str | None, str | None]:
    """The item code/description written above the header (each layout differs)."""
    code = desc = None
    for row in ws.iter_rows(min_row=1, max_row=header_row - 1):
        texts = [strip(c.value) for c in row]
        joined = " ".join(t for t in texts if t)
        if not joined:
            continue
        m = re.search(r"\b(1\d{5})\b", joined)
        if m and code is None:
            code = m.group(1)
        if texts[0] in {"Description", "Part Name:"}:
            desc = next((t for t in texts[1:] if t), None)
        elif joined.startswith("Price history:"):
            desc = joined.split(":", 1)[1].strip()
        elif re.match(r"^1\d{5}\s{2,}", joined):
            desc = re.split(r"\s{2,}", joined)[1]
    return code, desc


def read_price_list(path: Path) -> PriceListFile:
    m = _FILE_RE.match(path.name)
    if not m:
        raise ValueError(f"unexpected file name {path.name}")
    wb = openpyxl.load_workbook(path)  # not read_only: fills and merged cells are needed
    if len(wb.worksheets) != 1:
        raise ValueError(f"{path.name}: expected 1 sheet, found {wb.sheetnames}")
    ws = wb.worksheets[0]
    layout, header_row, header = detect_layout(ws)
    col = {name: header.index(text) for name, text in COLUMN_MAP[layout].items()}

    fills: dict[str, int] = {}
    for row in ws.iter_rows():
        for c in row:
            rgb = fill_rgb(c)
            if rgb:
                fills[rgb] = fills.get(rgb, 0) + 1

    code, desc = _material_in_sheet(ws, header_row)
    entries, separators, blanks = [], [], []
    current_supplier = ""
    for row in ws.iter_rows(min_row=header_row + 1):
        r = row[0].row
        cells = list(row) + [None] * (len(header) - len(row))
        val = lambda name: cells[col[name]].value if name in col and cells[col[name]] is not None else None  # noqa: E731
        texts = [strip(c.value) for c in row if c is not None]
        if not any(texts):
            blanks.append(r)
            continue
        if _SEPARATOR.match(texts[0]) and not any(texts[1:]):
            separators.append(r)
            continue

        issues: list[str] = []
        supplier = strip(val("supplier"))
        filled_down = False
        if layout == "D":  # supplier name only on the first row of its block (merged cells)
            if supplier:
                current_supplier = supplier
            else:
                supplier, filled_down = current_supplier, True
        if not supplier:
            issues.append("supplier-missing")

        d = excel_date(val("date"))
        if d.value is None:
            issues.append(f"date-{d.kind}")
        if d.ambiguous:
            issues.append("date-ambiguous-ddmm-mmdd")

        p = excel_price(val("price"))
        if p.value is None:
            issues.append(f"price-{p.kind}")
        if p.kind.startswith("text"):
            issues.append("price-stored-as-text")
        cur = strip(val("currency")).upper()
        if p.currency_in_text and p.currency_in_text != cur:
            issues.append("price-text-currency-differs")

        if "per" in col:
            per, per_kind = excel_per(val("per"))
            per_raw = strip(val("per"))
            if per_kind == "text-pc":
                issues.append("per-written-as-pc")
        else:
            per, per_kind, per_raw = None, "no-column", ""
            issues.append("per-not-in-layout")

        oldp = excel_price(val("old_price")) if "old_price" in col else None
        if oldp is not None and oldp.kind.startswith("text"):
            issues.append("old-price-stored-as-text")

        remark = strip(val("remark"))
        yellow = [c.coordinate for c in row if c is not None and fill_rgb(c) == YELLOW]
        if yellow:
            issues.append("no-reply-yellow")
        if is_blank_remark(remark):
            issues.append("remark-blank")

        entries.append(
            PriceListEntry(
                material_id=m.group(1),
                supplier_raw=supplier,
                supplier_filled_down=filled_down,
                effective_date=d.value,
                date_raw=d.raw,
                date_kind=d.kind,
                date_ambiguous=d.ambiguous,
                currency=cur,
                price=p.value,
                price_raw=p.raw,
                price_kind=p.kind,
                price_currency_in_text=p.currency_in_text,
                per=per,
                per_raw=per_raw,
                per_kind=per_kind,
                origin=origin(val("origin")) if "origin" in col else None,
                old_price=oldp.value if oldp else None,
                old_price_raw=oldp.raw if oldp else "",
                chg_raw=strip(val("chg")),
                remark_raw=remark,
                remark_blank=is_blank_remark(remark),
                no_reply=bool(yellow),
                yellow_cells=",".join(yellow),
                received_raw=strip(val("received")),
                layout=layout,
                source_file=path.name,
                sheet=ws.title,
                row=r,
                issues=issues,
            )
        )
    return PriceListFile(
        path=path,
        material_id_from_name=m.group(1),
        material_id_in_sheet=code,
        description_in_sheet=desc,
        layout=layout,
        sheet=ws.title,
        header_row=header_row,
        max_row=ws.max_row,
        max_col=ws.max_column,
        merged=[str(x) for x in ws.merged_cells.ranges],
        fills=fills,
        separator_rows=separators,
        blank_rows=blanks,
        entries=entries,
    )


def read_all(price_list_dir: Path) -> list[PriceListFile]:
    return [read_price_list(p) for p in sorted(price_list_dir.glob("PriceList_*.xlsx"))]
