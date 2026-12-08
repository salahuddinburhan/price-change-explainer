"""What the AI is given: only what it needs (task 2.6 input rules).

Product name, total change, and per changed item: name, contribution, suppliers, their
remarks with source IDs. No file contents, no supplier contact details, no SAP vendor
numbers, no folder paths. Remarks are wrapped in <remark> tags; a closing tag written
inside a remark is neutralised so a remark cannot break out of its tag.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal

from ..service import ProductAnalysis

_TAG = re.compile(r"</?\s*remark", re.I)


def wrap_remark(source_id: str, text: str) -> str:
    safe = _TAG.sub(lambda m: m.group(0).replace("<", "‹"), text)
    return f'<remark id="{source_id}">{safe}</remark>'


def money(x: Decimal | None, places: int = 4) -> str | None:
    return None if x is None else f"{x:+.{places}f}"


def build_payload(a: ProductAnalysis) -> dict:
    items = []
    for it in sorted(a.changed_items, key=lambda i: -abs(i.change.contribution)):
        c = it.change
        sups = []
        for s in it.suppliers:
            entries = [{
                "source_id": e.source_id,
                "effective": e.effective_date.isoformat() if e.effective_date else e.date_raw,
                "price_before": str(e.previous_price) if e.previous_price is not None else None,
                "price_after": str(e.price) if e.price is not None else None,
                "currency": e.currency,
                "status": e.status_label,
                "remark": wrap_remark(e.source_id, e.remark) if e.usable else None,
            } for e in s.entries]
            sups.append({"supplier": s.vendor_name, "currency": s.currency,
                         "price_old": None if s.old_price is None else str(s.old_price),
                         "price_new": None if s.new_price is None else str(s.new_price),
                         "own_price_moved": s.price_moved,
                         "own_price_effect_myr": money(s.price_effect), "exchange_rate_effect_myr": money(s.fx_effect),
                         "entries": entries})
        items.append({
            "item_id": c.material_id, "item_name": c.description, "direction": c.status,
            "contribution_myr": money(c.contribution), "share_of_total_change_pct":
                None if c.pct_of_total_change is None else f"{c.pct_of_total_change:.1f}",
            "reason_status": it.reason_status, "suppliers": sups,
        })
    return {
        "product": f"{a.product_id} {a.product_desc}",
        "old_costing_date": a.old_costing_date.isoformat() if a.old_costing_date else None,
        "costing_date": a.costing_date.isoformat(),
        "old_material_cost_myr": f"{a.old_total:.4f}", "new_material_cost_myr": f"{a.new_total:.4f}",
        "total_change_myr": money(a.change), "total_change_pct": None if a.pct is None else f"{a.pct:+.2f}",
        "direction": "up" if a.change > 0 else ("down" if a.change < 0 else "unchanged"),
        "changed_items": items,
        "exchange_rate_facts": a.fx_notes,
        "data_warnings": a.warnings[:20],
    }


def payload_text(a: ProductAnalysis) -> str:
    return json.dumps(_drop_empty(build_payload(a)), ensure_ascii=False, separators=(",", ":"))


def _drop_empty(x):
    """Smaller prompt: leave out null fields (the prompt rules do not depend on them)."""
    if isinstance(x, dict):
        return {k: _drop_empty(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_drop_empty(v) for v in x]
    return x
