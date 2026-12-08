"""Convenience loaders shared by the Phase 1 scripts."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import oldbom, pricelists
from .suppliers import load_aliases


def price_list_entries(price_list_dir: Path, aliases_csv: Path) -> pd.DataFrame:
    """All price-list rows (target schema `price_list_entries`) + vendor_id from the alias table."""
    aliases = load_aliases(aliases_csv)
    df = pd.DataFrame([e.as_dict() for f in pricelists.read_all(price_list_dir) for e in f.entries])
    df["vendor_id"] = df.supplier_raw.map(aliases)
    return df


def old_boms(old_bom_dir: Path, aliases_csv: Path):
    """(boms, lines df, supplier prices df with vendor_id)."""
    aliases = load_aliases(aliases_csv)
    boms = oldbom.read_all(old_bom_dir)
    lines = pd.DataFrame([ln.as_dict() for b in boms for ln in b.lines])
    prices = pd.DataFrame([p.as_dict() for b in boms for p in b.supplier_prices])
    prices["vendor_id"] = prices.supplier_raw.map(aliases)
    return boms, lines, prices
