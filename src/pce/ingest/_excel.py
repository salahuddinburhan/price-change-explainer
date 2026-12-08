"""Small openpyxl helpers shared by the Excel readers."""
from __future__ import annotations

from datetime import date, datetime

YELLOW = "FFF2CC"  # legend in every price list: "yellow = no reply yet from supplier"


def fill_rgb(cell) -> str | None:
    """Solid fill colour as 'RRGGBB', or None."""
    fill = getattr(cell, "fill", None)
    if fill is None or fill.fill_type != "solid" or fill.fgColor is None:
        return None
    rgb = fill.fgColor.rgb
    return rgb[-6:].upper() if isinstance(rgb, str) else None


def is_formula(cell) -> bool:
    return getattr(cell, "data_type", None) == "f"


def cell_text(cell) -> str:
    if cell is None or cell.value is None:
        return ""
    v = cell.value
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return str(v).strip()
