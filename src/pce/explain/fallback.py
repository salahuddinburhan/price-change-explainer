"""The answer without AI: the same table and the remarks as written, grouped by a
keyword theme. Used when there is no key, the key is rejected, the AI times out after
its retries, or its answer is unusable."""
from __future__ import annotations

from ..service import ProductAnalysis
from .schema import Answer, Quote, ThemeOut
from .validate import code_summary

EXPLANATION = "Remarks grouped by keyword (no AI). Each remark is shown exactly as written."


def fallback_answer(a: ProductAnalysis, reason: str) -> Answer:
    themes: dict[str, ThemeOut] = {}
    unexplained = []
    for it in sorted(a.changed_items, key=lambda i: -abs(i.change.contribution)):
        used = 0
        for s in it.suppliers:
            if not (s.price_moved or it.reason_status == "fx_only"):
                continue
            for e in s.entries:
                if not e.usable:
                    continue
                t = themes.setdefault(e.theme or "other", ThemeOut(e.theme or "other", EXPLANATION))
                t.quotes.append(Quote(it.material_id, it.change.description, s.vendor_name, e.remark, e.source_id,
                                      e.ref, added_by_code=True))
                used += 1
        if it.reason_status == "fx_only" and not used:
            unexplained.append({"item_id": it.material_id, "item_name": it.change.description,
                                "note": "suppliers kept their prices; the exchange rate moved the cost"})
        elif it.reason_status == "unexplained":
            unexplained.append({"item_id": it.material_id, "item_name": it.change.description,
                                "note": "no reason recorded"})
    order = sorted(themes.values(), key=lambda t: -len(t.quotes))
    return Answer("fallback", code_summary(a), [t for t in order if t.quotes], unexplained, list(a.warnings),
                  fx_notes=a.fx_notes, fallback_reason=reason)
