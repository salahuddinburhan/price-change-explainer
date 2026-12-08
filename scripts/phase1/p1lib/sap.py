"""Readers for the SAP exports (CSV list reports and SE16 table dumps).

Phase 1 readers: enough to profile and test the costing rule. Phase 2 hardens
them into the cleaning pipeline.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .parsing import eu_decimal, inverted_date, sap_date, strip, strip_zeros


@dataclass
class SapReport:
    title_lines: list[str]
    header: list[str]
    rows: list[dict]  # raw strings + 'source_line' (1-based line in the file)
    footer_lines: list[str]
    header_line_no: int
    page_count: int
    skipped_lines: int  # repeated page headers, rules and blank ';;;' lines


_RULE = re.compile(r"^-+;")


def read_sap_csv(path: Path) -> SapReport:
    """';'-separated list report.

    Layout per page: title lines ('Run date ... Page n'), a ';;;' blank line, the
    column header, a dashed rule, then data. The page header block REPEATS at every
    page break (every ~50 lines), so it is skipped wherever it appears. Lines that
    start with '*' are group footers (sub-totals / counts), '**' is the grand total.
    """
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    rule = next(i for i, ln in enumerate(lines) if _RULE.match(ln))
    header_line = lines[rule - 1]
    header = [h.strip() for h in header_line.split(";")]
    title = lines[: rule - 1]
    rows, footer, skipped, pages = [], [], 0, 1
    for i, ln in enumerate(lines[rule + 1 :], start=rule + 2):
        if ln.startswith("*"):
            footer.append(ln)
            continue
        if not ln[:1].isdigit():  # data rows start with an SAP ID; anything else is page furniture
            skipped += 1
            pages += " Page " in ln
            continue
        cells = ln.split(";")
        if len(cells) != len(header):
            raise ValueError(f"{path.name}:{i}: {len(cells)} cells, expected {len(header)}")
        row = {h: c for h, c in zip(header, cells)}
        row["source_line"] = i
        rows.append(row)
    return SapReport(title, header, rows, footer, rule, pages, skipped)


def read_se16(path: Path) -> tuple[list[str], pd.DataFrame]:
    """Tab-separated SE16 dump with 'Table:' / 'Number of entries' lines on top."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    start = next(i for i, ln in enumerate(lines) if "\t" in ln)
    header = lines[start].split("\t")
    data = [ln.split("\t") for ln in lines[start + 1 :] if ln.strip()]
    df = pd.DataFrame(data, columns=header)
    df["source_line"] = range(start + 2, start + 2 + len(df))
    return lines[:start], df


# ---------- typed tables (target schemas, see data_dictionary.md) ----------


def materials(export_dir: Path) -> pd.DataFrame:
    _, df = read_se16(export_dir / "SE16_MARA.txt")
    return pd.DataFrame(
        {
            "material_id": df["MATNR"].map(strip_zeros),
            "material_type": df["MTART"].str.strip(),
            "material_group": df["MATKL"].str.strip(),
            "description": df["MAKTX"].str.strip(),
            "base_uom": df["MEINS"].str.strip(),
            "created_on": pd.to_datetime(df["ERSDA"], format="%Y%m%d").dt.date,
            "source_line": df["source_line"],
        }
    )


def vendors(export_dir: Path) -> pd.DataFrame:
    _, df = read_se16(export_dir / "SE16_LFA1.txt")
    return pd.DataFrame(
        {
            "vendor_id": df["LIFNR"].map(strip_zeros),
            "vendor_name": df["NAME1"].str.strip(),
            "country": df["LAND1"].str.strip(),
            "city": df["ORT01"].str.strip(),
            "order_currency": df["WAERS"].str.strip(),
            "source_line": df["source_line"],
        }
    )


def fx_rates(export_dir: Path) -> pd.DataFrame:
    _, df = read_se16(export_dir / "SE16_TCURR.txt")
    out = pd.DataFrame(
        {
            "rate_type": df["KURST"].str.strip(),
            "from_currency": df["FCURR"].str.strip(),
            "to_currency": df["TCURR"].str.strip(),
            "gdatu_raw": df["GDATU"].str.strip(),
            "valid_from": df["GDATU"].map(inverted_date),
            "rate": df["UKURS"].map(lambda s: Decimal(s.strip())),
            "from_factor": df["FFACT"].map(lambda s: Decimal(s.strip())),
            "to_factor": df["TFACT"].map(lambda s: Decimal(s.strip())),
            "source_line": df["source_line"],
        }
    )
    return out.sort_values(["from_currency", "valid_from"]).reset_index(drop=True)


def fx_on(fx: pd.DataFrame, currency: str, on: date) -> Decimal:
    """MYR per 1 unit of `currency`, valid on `on` (latest valid_from <= on)."""
    if currency == "MYR":
        return Decimal(1)
    rows = fx[(fx.from_currency == currency) & (fx.valid_from <= on)]
    if rows.empty:
        raise KeyError(f"no {currency} rate valid on {on}")
    r = rows.iloc[-1]
    return r.rate * r.to_factor / r.from_factor


def bom(export_dir: Path) -> pd.DataFrame:
    rep = read_sap_csv(export_dir / "SAP_EXPORT_BOM.csv")
    return pd.DataFrame(
        [
            {
                "product_id": strip_zeros(r["Product"]),
                "product_desc": strip(r["Product description"]),
                "item_no": strip(r["Item"]),
                "component_id": strip_zeros(r["Component"]),
                "component_desc": strip(r["Component description"]),
                "qty": eu_decimal(r["Qty"]),
                "uom": strip(r["UoM"]),
                "valid_from": sap_date(r["Valid from"]),
                "source_line": r["source_line"],
            }
            for r in rep.rows
        ]
    )


def costed_bom(export_dir: Path) -> tuple[pd.DataFrame, list[str]]:
    rep = read_sap_csv(export_dir / "SAP_EXPORT_COSTED_BOM.csv")
    df = pd.DataFrame(
        [
            {
                "product_id": strip_zeros(r["Product"]),
                "product_desc": strip(r["Product description"]),
                "item_no": strip(r["Item"]),
                "component_id": strip_zeros(r["Component"]),
                "component_desc": strip(r["Component description"]),
                "qty": eu_decimal(r["Qty"]),
                "uom": strip(r["UoM"]),
                "unit_cost": eu_decimal(r["Unit cost"]),
                "value": eu_decimal(r["Value"]),
                "currency": strip(r["Crcy"]),
                "source_line": r["source_line"],
            }
            for r in rep.rows
        ]
    )
    return df, rep.footer_lines


def costed_bom_totals(footer_lines: list[str]) -> dict[str, Decimal]:
    """'*;;;;Material cost 000000000000200012:;;;;71,3584;MYR' -> {'200012': 71.3584}"""
    out = {}
    for ln in footer_lines:
        cells = ln.split(";")
        label = next((c for c in cells if "Material cost" in c), None)
        if label:
            pid = strip_zeros(label.split()[-1].rstrip(":"))
            out[pid] = eu_decimal(cells[8])
    return out


def price_conditions(export_dir: Path) -> pd.DataFrame:
    rep = read_sap_csv(export_dir / "SAP_EXPORT_PRICE_CONDITIONS.csv")
    return pd.DataFrame(
        [
            {
                "vendor_id": strip_zeros(r["Vendor"]),
                "vendor_name": strip(r["Vendor name"]),
                "material_id": strip_zeros(r["Material"]),
                "material_desc": strip(r["Material description"]),
                "net_price": eu_decimal(r["Net price"]),
                "currency": strip(r["Crcy"]),
                "per": int(eu_decimal(r["Per"])),
                "uom": strip(r["UoM"]),
                "valid_from": sap_date(r["Valid from"]),
                "valid_to": sap_date(r["Valid to"]),
                "open_ended": strip(r["Valid to"]) == "31.12.9999",
                "chg_pct": eu_decimal(r["Chg %"]),
                "source_line": r["source_line"],
            }
            for r in rep.rows
        ]
    )
