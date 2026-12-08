"""SAP SE16 table dumps (tab separated, title lines on top): MARA, LFA1, TCURR."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from ..clean.dates import inverted_date
from ..clean.ids import strip, strip_zeros

MARA, LFA1, TCURR = "SE16_MARA.txt", "SE16_LFA1.txt", "SE16_TCURR.txt"


def read_table(path: Path, columns: list[str]) -> pd.DataFrame:
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    start = next((i for i, ln in enumerate(lines) if "\t" in ln), None)
    if start is None:
        raise ValueError(f"{path.name}: no tab-separated header")
    header = [h.strip() for h in lines[start].split("\t")]
    if header != columns:
        raise ValueError(f"{path.name}: unexpected columns {header}")
    data = [(i, ln.split("\t")) for i, ln in enumerate(lines[start + 1:], start=start + 2) if ln.strip()]
    df = pd.DataFrame([cells for _, cells in data], columns=header)
    df["source_line"] = [i for i, _ in data]
    df["source_file"] = path.name
    return df


def read_materials(export_dir: Path) -> pd.DataFrame:
    df = read_table(export_dir / MARA, ["MATNR", "MTART", "MATKL", "MAKTX", "MEINS", "ERSDA"])
    return pd.DataFrame({
        "material_id": df.MATNR.map(strip_zeros), "material_type": df.MTART.map(strip),
        "material_group": df.MATKL.map(strip), "description": df.MAKTX.map(strip), "base_uom": df.MEINS.map(strip),
        "created_on": df.ERSDA.map(lambda s: f"{s[:4]}-{s[4:6]}-{s[6:8]}"),
        "source_file": df.source_file, "source_line": df.source_line,
    })


def read_vendors(export_dir: Path) -> pd.DataFrame:
    df = read_table(export_dir / LFA1, ["LIFNR", "NAME1", "LAND1", "ORT01", "WAERS"])
    country = df.LAND1.map(strip)
    return pd.DataFrame({
        "vendor_id": df.LIFNR.map(strip_zeros), "vendor_name": df.NAME1.map(strip), "country": country,
        "city": df.ORT01.map(strip), "order_currency": df.WAERS.map(strip),
        "origin": country.map(lambda c: "Local" if c == "MY" else "Overseas"),
        "source_file": df.source_file, "source_line": df.source_line,
    })


def read_fx(export_dir: Path) -> pd.DataFrame:
    df = read_table(export_dir / TCURR, ["KURST", "FCURR", "TCURR", "GDATU", "UKURS", "FFACT", "TFACT"])
    out = pd.DataFrame({
        "rate_type": df.KURST.map(strip), "from_currency": df.FCURR.map(strip), "to_currency": df.TCURR.map(strip),
        "valid_from": df.GDATU.map(inverted_date),
        "rate": [Decimal(strip(u)) * Decimal(strip(t)) / Decimal(strip(f))
                 for u, f, t in zip(df.UKURS, df.FFACT, df.TFACT)],
        "source": "TCURR", "source_file": df.source_file, "source_line": df.source_line,
    })
    return out.sort_values(["from_currency", "valid_from"]).reset_index(drop=True)


def fx_on(fx: pd.DataFrame, currency: str, on: date, source: str = "TCURR") -> Decimal:
    """MYR per 1 unit of `currency` valid on `on` (latest valid_from <= on)."""
    if currency == "MYR":
        return Decimal(1)
    rows = fx[(fx.from_currency == currency) & (fx.valid_from <= on) & (fx.source == source)]
    if rows.empty:
        raise KeyError(f"no {currency} rate valid on {on}")
    return rows.sort_values("valid_from").iloc[-1].rate
