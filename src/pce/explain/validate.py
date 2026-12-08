"""Task 2.6 validator: nothing the AI says reaches the page unless the data backs it.

- every source ID must exist (and be a 2026 reason row, not a 2027 quote)
- every quote must be an exact, non-empty part of that source's remark
- the quote must belong to the item it is listed under, and to a supplier whose own
  price moved (or to an item moved only by the exchange rate)
- 'no reason recorded' / 'no reply yet' rows cannot be quoted as reasons
- every changed item must appear; missing ones are added by code from the data
- the unexplained list is the code's list (the AI cannot remove or add an item there)
- every number in the summary must be one the code produced; the overall direction must
  match. Otherwise the code's summary is used.
Anything removed is listed under `unverified` with the reason.
"""
from __future__ import annotations

import re
from decimal import Decimal

from ..reasons import ReasonEntry
from ..service import ProductAnalysis
from .schema import THEMES, Answer, LlmAnswer, Quote, ThemeOut

_NUM = re.compile(r"(?<![\w.])[-+]?(?:RM\s?)?\d+(?:[.,]\d+)?%?")
_DOWN_WORDS = re.compile(r"\b(fell|fall|falls|decreas\w*|dropped|drop|went down|lower|cheaper|reduc\w*)\b", re.I)
_UP_WORDS = re.compile(r"\b(rose|rise|rises|increas\w*|went up|higher|up)\b", re.I)


def _allowed_numbers(a: ProductAnalysis) -> set[str]:
    vals: list[Decimal] = [a.old_total, a.new_total, a.change, abs(a.change)]
    if a.pct is not None:
        vals += [a.pct, abs(a.pct)]
    for it in a.items:
        c = it.change
        vals += [c.contribution, abs(c.contribution)]
        if c.pct_of_total_change is not None:
            vals += [c.pct_of_total_change, abs(c.pct_of_total_change)]
        for x in (c.unit_old, c.unit_new, c.value_old, c.value_new, c.qty_old, c.qty_new):
            if x is not None:
                vals.append(x)
        for v in it.vendor_changes:
            for x in (v.old_price, v.new_price, v.old_fx, v.new_fx, v.contribution, v.price_effect, v.fx_effect):
                if x is not None:
                    vals += [x, abs(x)]
    for e in a.sources.values():
        for x in (e.price, e.previous_price):
            if x is not None:
                vals.append(x)
    out = set()
    for v in vals:
        for places in range(0, 5):
            out.add(f"{v:.{places}f}")
    out |= {str(i) for i in range(0, 32)}  # counts ("3 items", "12 suppliers") and day numbers
    out |= {str(a.costing_date.year), str(a.costing_date.year - 1), str(a.costing_date.year + 1)}
    for it in a.items:
        out.add(it.material_id)
    return out


def check_summary(a: ProductAnalysis, summary: str) -> str | None:
    """None if fine, else why it was replaced."""
    allowed = _allowed_numbers(a)
    for m in _NUM.findall(summary):
        n = m.replace("RM", "").replace(" ", "").rstrip("%").lstrip("+").replace(",", ".")
        if n.startswith("-"):
            n = n[1:]
        if n not in allowed and n.lstrip("0") not in allowed:
            return f"the summary used a number that is not in the data ({m})"
    total_part = re.split(r"[.;]", summary, maxsplit=1)[0]
    if a.change > 0 and _DOWN_WORDS.search(total_part) and not _UP_WORDS.search(total_part):
        return "the summary said the cost went down, but it went up"
    if a.change < 0 and _UP_WORDS.search(total_part) and not _DOWN_WORDS.search(total_part):
        return "the summary said the cost went up, but it went down"
    return None


def code_summary(a: ProductAnalysis) -> str:
    direction = "rose" if a.change > 0 else ("fell" if a.change < 0 else "did not change")
    pct = f" ({a.pct:+.2f}%)" if a.pct is not None and a.change else ""
    top = sorted(a.changed_items, key=lambda i: -abs(i.change.contribution))[:3]
    tops = ", ".join(f"{i.change.description} ({i.change.contribution:+.4f})" for i in top)
    n_unexpl = len(a.unexplained)
    s = (f"The material cost of {a.product_id} {a.product_desc} {direction} from RM {a.old_total:.4f} to "
         f"RM {a.new_total:.4f}, a change of RM {a.change:+.4f}{pct}.")
    if tops:
        s += f" The biggest contributions are {tops}."
    if n_unexpl:
        s += f" {n_unexpl} changed item(s) have no reason recorded."
    return s


def validate(a: ProductAnalysis, ans: LlmAnswer) -> tuple[Answer, dict]:
    """(answer for the page, validation report for the log)."""
    names = {it.material_id: it.change.description for it in a.items}
    item_by_id = {it.material_id: it for it in a.items}
    changed = {it.material_id for it in a.changed_items}
    code_unexpl = {it.material_id for it in a.unexplained}
    unverified: list[str] = []
    report = {"quotes": 0, "quotes_ok": 0, "bad_source": 0, "bad_quote": 0, "wrong_item": 0,
              "not_a_reason": 0, "items_missing": 0, "summary_replaced": False, "unexplained_overridden": 0}

    themes: dict[str, ThemeOut] = {}
    covered: set[str] = set()
    for t in ans.themes:
        theme = t.theme.strip().lower()
        if theme not in THEMES:
            theme = "other"
        out = themes.setdefault(theme, ThemeOut(theme, t.explanation.strip()))
        for q in t.items:
            report["quotes"] += 1
            sid = q.source_id.strip().upper()
            e: ReasonEntry | None = a.sources.get(sid)
            label = f"{sid} '{q.quote[:60]}'"
            if e is None or e.role != "reason":
                report["bad_source"] += 1
                unverified.append(f"{label}: source ID does not exist")
                continue
            if not e.usable:
                report["not_a_reason"] += 1
                unverified.append(f"{label}: that row is '{e.status_label}', not a reason")
                continue
            quote = q.quote.strip().strip('"\'“”‘’').strip()
            if not quote or quote not in e.remark:
                report["bad_quote"] += 1
                unverified.append(f"{label}: quote is not exactly in the source remark '{e.remark}'")
                continue
            it = item_by_id.get(e.material_id)
            moved = next((s.price_moved for s in (it.suppliers if it else []) if s.vendor_id == e.vendor_id), False)
            if q.item_id.strip() != e.material_id or it is None or (not moved and it.reason_status != "fx_only"):
                report["wrong_item"] += 1
                unverified.append(f"{label}: does not explain item {q.item_id} (belongs to {e.material_id}"
                                  f"{'' if moved else ', supplier price did not move'})")
                continue
            sup = next((s.vendor_name for s in it.suppliers if s.vendor_id == e.vendor_id), q.supplier)
            out.quotes.append(Quote(e.material_id, names.get(e.material_id, ""), sup, quote, sid, e.ref))
            covered.add(e.material_id)
            report["quotes_ok"] += 1
    theme_list = [t for t in themes.values() if t.quotes]
    for t in themes.values():
        if not t.quotes:
            unverified.append(f"theme '{t.theme}' removed: none of its quotes could be verified")

    # unexplained = the code's list
    ai_unexpl = {u.item_id.strip() for u in ans.unexplained_items}
    for mid in ai_unexpl - code_unexpl:
        if mid in changed:
            report["unexplained_overridden"] += 1
    unexplained = [{"item_id": m, "item_name": names[m], "note": "no reason recorded"}
                   for m in sorted(code_unexpl, key=lambda m: -abs(item_by_id[m].change.contribution))]

    # every changed item must appear: add missing ones from the data
    missing = [m for m in changed if m not in covered and m not in code_unexpl]
    report["items_missing"] = len(missing)
    if missing:
        added = ThemeOut("added from the data (not covered by the AI)",
                         "The AI answer did not mention these items. Their remarks are shown as written.")
        for m in sorted(missing, key=lambda m: -abs(item_by_id[m].change.contribution)):
            it = item_by_id[m]
            quotes = [e for s in it.suppliers if s.price_moved or it.reason_status == "fx_only"
                      for e in s.entries if e.usable]
            for e in quotes:
                sup = next(s.vendor_name for s in it.suppliers if s.vendor_id == e.vendor_id)
                added.quotes.append(Quote(m, it.change.description, sup, e.remark, e.source_id, e.ref,
                                          added_by_code=True))
            if not quotes:
                unexplained.append({"item_id": m, "item_name": it.change.description,
                                    "note": "moved by the exchange rate only" if it.reason_status == "fx_only"
                                    else "no reason recorded"})
        if added.quotes:
            theme_list.append(added)

    summary = ans.summary.strip()
    why = check_summary(a, summary) if summary else "the summary was empty"
    if why:
        report["summary_replaced"] = True
        unverified.append(f"summary replaced by the calculated one: {why}")
        summary = code_summary(a)

    report["unverified"] = len(unverified)
    report["passed"] = not unverified
    return Answer("ai", summary, theme_list, unexplained, list(a.warnings), unverified, a.fx_notes), report
