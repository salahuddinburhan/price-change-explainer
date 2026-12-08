"""SAP list-report CSV exports: BOM, costed BOM, price conditions.

Layout per page: title lines ('Run date ... Page n'), a ';;;' blank line, the
column header, a dashed rule, then data. The page header block REPEATS at every
page break, so anything that is not a data row (starts with an SAP ID) or a
footer ('*' group footer, '**' grand total) is skipped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from ..clean.dates import OPEN_END, sap_date
from ..clean.ids import item_no, strip, strip_zeros
from ..clean.issues import IssueLog
from ..clean.numbers import eu_decimal

BOM_FILE = "SAP_EXPORT_BOM.csv"
COSTED_FILE = "SAP_EXPORT_COSTED_BOM.csv"
CONDITIONS_FILE = "SAP_EXPORT_PRICE_CONDITIONS.csv"

_RULE = re.compile(r"^-+;")


@dataclass
class SapReport:
    file: str
    title_lines: list[str]
    header: list[str]
    rows: list[dict]  # raw strings + 'source_line'
    footer_lines: list[str]
    page_count: int
    skipped_lines: int


def read_report(path: Path, expected_header: list[str], issues: IssueLog) -> SapReport:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.splitlines()
    try:
        rule = next(i for i, ln in enumerate(lines) if _RULE.match(ln))
    except StopIteration as exc:
        raise ValueError(f"{path.name}: no dashed rule line under the column header") from exc
    header = [h.strip() for h in lines[rule - 1].split(";")]
    if header != expected_header:
        raise ValueError(f"{path.name}: unexpected columns {header}")
    rows, footer, skipped, pages = [], [], 0, 1
    for i, ln in enumerate(lines[rule + 1:], start=rule + 2):
        if ln.startswith("*"):
            footer.append(ln)
            continue
        if not ln[:1].isdigit():  # repeated page header block, blank ';;;' lines, rules
            skipped += 1
            pages += " Page " in ln
            continue
        cells = ln.split(";")
        if len(cells) != len(header):
            issues.add("sap-row-width", "error", f"line has {len(cells)} cells, expected {len(header)}; skipped",
                       source_file=path.name, row=i, value=ln[:80])
            continue
        row = {h: c for h, c in zip(header, cells)}
        row["source_line"] = i
        rows.append(row)
    return SapReport(path.name, lines[: rule - 1], header, rows, footer, pages, skipped)


def _footer_total(footer: list[str], label: str) -> int | None:
    for ln in footer:
        if ln.startswith("**") and label in ln:
            nums = [c for c in ln.split(";") if c.strip().isdigit()]
            return int(nums[0]) if nums else None
    return None


def _check_total(rep: SapReport, label: str, issues: IssueLog) -> None:
    total = _footer_total(rep.footer_lines, label)
    if total is not None and total != len(rep.rows):
        issues.add("sap-footer-count", "error", f"footer says {total} rows, {len(rep.rows)} were read",
                   source_file=rep.file)


def costing_date(rep: SapReport) -> date | None:
    """'Plant: 1000   Costing date: 01.12.2026' in the title block."""
    for ln in rep.title_lines:
        m = re.search(r"Costing date:\s*(\d{2}\.\d{2}\.\d{4})", ln)
        if m:
            return sap_date(m.group(1))
    return None


def run_date(rep: SapReport) -> date | None:
    for ln in rep.title_lines:
        m = re.search(r"Run date:\s*(\d{2}\.\d{2}\.\d{4})", ln)
        if m:
            return datetime.strptime(m.group(1), "%d.%m.%Y").date()
    return None


BOM_HEADER = ["Product", "Product description", "Item", "Component", "Component description", "Qty", "UoM",
              "Valid from"]
COSTED_HEADER = BOM_HEADER[:7] + ["Unit cost", "Value", "Crcy"]
CONDITIONS_HEADER = ["Vendor", "Vendor name", "Material", "Material description", "Net price", "Crcy", "Per", "UoM",
                     "Valid from", "Valid to", "Chg %"]


def read_bom(export_dir: Path, issues: IssueLog) -> pd.DataFrame:
    rep = read_report(export_dir / BOM_FILE, BOM_HEADER, issues)
    _check_total(rep, "Total lines", issues)
    return pd.DataFrame([{
        "product_id": strip_zeros(r["Product"]), "product_desc": strip(r["Product description"]),
        "item_no": item_no(r["Item"]), "component_id": strip_zeros(r["Component"]),
        "component_desc": strip(r["Component description"]), "qty": eu_decimal(r["Qty"]), "uom": strip(r["UoM"]),
        "valid_from": sap_date(r["Valid from"]), "source_file": BOM_FILE, "source_line": r["source_line"],
    } for r in rep.rows])


def read_costed_bom(export_dir: Path, issues: IssueLog) -> tuple[pd.DataFrame, pd.DataFrame, date | None]:
    """(lines, product totals from the '*' footers, costing date from the header)."""
    rep = read_report(export_dir / COSTED_FILE, COSTED_HEADER, issues)
    _check_total(rep, "Total lines", issues)
    lines = pd.DataFrame([{
        "product_id": strip_zeros(r["Product"]), "product_desc": strip(r["Product description"]),
        "item_no": item_no(r["Item"]), "component_id": strip_zeros(r["Component"]),
        "component_desc": strip(r["Component description"]), "qty": eu_decimal(r["Qty"]), "uom": strip(r["UoM"]),
        "unit_cost": eu_decimal(r["Unit cost"]), "value": eu_decimal(r["Value"]), "currency": strip(r["Crcy"]),
        "source_file": COSTED_FILE, "source_line": r["source_line"],
    } for r in rep.rows])
    totals = []
    for ln in rep.footer_lines:
        cells = ln.split(";")
        label = next((c for c in cells if "Material cost" in c), None)
        if label:
            totals.append({"product_id": strip_zeros(label.split()[-1].rstrip(":")),
                           "material_cost": eu_decimal(cells[8]), "currency": strip(cells[9])})
    cd = costing_date(rep)
    if cd is None:
        issues.add("costing-date-missing", "warning", "no 'Costing date' in the costed BOM header",
                   source_file=COSTED_FILE)
    return lines, pd.DataFrame(totals), cd


def read_price_conditions(export_dir: Path, issues: IssueLog) -> pd.DataFrame:
    rep = read_report(export_dir / CONDITIONS_FILE, CONDITIONS_HEADER, issues)
    _check_total(rep, "Total conditions", issues)
    out = []
    for r in rep.rows:
        valid_to = sap_date(r["Valid to"])
        out.append({
            "vendor_id": strip_zeros(r["Vendor"]), "vendor_name": strip(r["Vendor name"]),
            "material_id": strip_zeros(r["Material"]), "material_desc": strip(r["Material description"]),
            "net_price": eu_decimal(r["Net price"]), "currency": strip(r["Crcy"]), "per": int(eu_decimal(r["Per"])),
            "uom": strip(r["UoM"]), "valid_from": sap_date(r["Valid from"]), "valid_to": valid_to,
            "open_ended": valid_to == OPEN_END, "chg_pct": eu_decimal(r["Chg %"]),
            "source_file": CONDITIONS_FILE, "source_line": r["source_line"],
        })
    return pd.DataFrame(out)
