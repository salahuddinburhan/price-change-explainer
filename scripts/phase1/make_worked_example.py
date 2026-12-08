"""Task 1.10: worked example for Rice Cooker 1.8L (200001) as a spreadsheet.

The input numbers are copied from the source files (each with its file/sheet/row);
every derived number is an Excel FORMULA, so the comparison can be checked by hand
in Excel or Numbers, independently of the Phase 2 code. Check cells must read 0.

Output: docs/phase1/worked_example_200001.xlsx

Run: python scripts/make_worked_example.py   (after build_comparison.py)
"""
from __future__ import annotations

from decimal import Decimal

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import _common  # noqa: F401
import config
from p1lib import sap

PID = "200001"
D = config.DOCS_DIR
OUT = D / "worked_example_200001.xlsx"
HDR = PatternFill("solid", fgColor="D9E1F2")
INPUT = PatternFill("solid", fgColor="FFF9E5")
CHECK = PatternFill("solid", fgColor="E2EFDA")
BOLD = Font(bold=True)


def num(x):
    if x is None or (isinstance(x, float) and pd.isna(x)) or x == "" or str(x) == "nan":
        return None
    return float(Decimal(str(x)))


def header(ws, row, titles, widths=None):
    for c, t in enumerate(titles, 1):
        cell = ws.cell(row, c, t)
        cell.font, cell.fill = BOLD, HDR
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for c, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(c)].width = w


def main() -> None:
    items = pd.read_csv(D / "comparison_items.csv", dtype=str)
    items = items[items.product_id == PID].reset_index(drop=True)
    vend = pd.read_csv(D / "comparison_vendors.csv", dtype=str)
    vend = vend[vend.product_id == PID].reset_index(drop=True)
    reasons = pd.read_csv(D / "reasons_all.csv", dtype=str)
    vnames = dict(zip(*sap.vendors(config.EXPORT_DIR)[["vendor_id", "vendor_name"]].T.values))
    _, footer = sap.costed_bom(config.EXPORT_DIR)
    new_total = sap.costed_bom_totals(footer)[PID]

    wb = Workbook()
    # ------------------------------------------------------------------ README
    ws = wb.active
    ws.title = "README"
    text = [
        "Worked example - RICE COOKER 1.8L (200001): FY2025 BOM vs current costed BOM (01.12.2026)",
        "",
        "Yellow cells = numbers copied from the source files (file / sheet / row in the 'source' columns).",
        "White cells = Excel formulas. Green cells = checks, each must show 0.",
        "",
        "Sheets",
        "  Items    - one row per BOM item: old and new unit cost, value, contribution to the change, % of change",
        "  Vendors  - one row per item x supplier: old and new price, FX, MYR per unit, the supplier's share of",
        "             the change, split into the supplier's own price change and the FX change",
        "  Reasons  - every price-list row effective in 2026 (= the reasons) and 2027 (= expected next change)",
        "  Answer   - the expected answer for the test set (known answer #1)",
        "",
        "Rules used (docs/phase1/costing_rule.md, comparison_spec.md, reason_rules.md)",
        "  unit cost  = ROUND(AVERAGE over valid suppliers of price / per x FX to MYR, 5)",
        "  old FX     = the FY2025 sheet's 'FX Rates' (valid from 01.10.2025); new FX = SAP TCURR valid on 01.12.2026",
        "  contribution = value now - value FY2025 (stated values, material only)",
        "  supplier share = qty x (new MYR/unit - old MYR/unit) / number of suppliers",
        "  price effect = qty x (new price - old price) / per x old FX / n ;  FX effect = qty x new price / per x (new FX - old FX) / n",
        "  reasons = remarks of price-list rows effective in 2026; blank, '-', yellow or 'see email' = 'no reason recorded'",
        "",
        "Material cost only. Product cost = material x 1.20 (labour 8 % + overhead 12 % of material, FY2025 sheet).",
    ]
    for i, t in enumerate(text, 1):
        ws.cell(i, 1, t)
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 120

    # ------------------------------------------------------------------ Vendors
    wv = wb.create_sheet("Vendors")
    vh = ["Part No", "Vendor ID", "Vendor", "Cur", "Per", "Old price", "Old FX", "Old MYR/unit", "New price",
          "New FX", "New MYR/unit", "No. of suppliers", "Qty", "Supplier share of change", "Price effect",
          "FX effect", "Check: share - price - FX", "Source FY2025", "Source now"]
    header(wv, 1, vh, [10, 10, 34, 6, 7, 11, 8, 13, 11, 8, 13, 10, 7, 14, 12, 12, 12, 60, 60])
    qty_by_mat = dict(zip(items.material_id, items.qty_new))
    vrow = {}
    for i, v in vend.iterrows():
        r = i + 2
        vrow.setdefault(v.material_id, []).append(r)
        vals = [v.material_id, v.vendor_id, vnames.get(v.vendor_id, v.vendor_id), v.currency, num(v.per),
                num(v.old_price), num(v.old_fx), None, num(v.new_price), num(v.new_fx), None, None,
                num(qty_by_mat[v.material_id])]
        for c, x in enumerate(vals, 1):
            cell = wv.cell(r, c, x)
            if c in (1, 2, 3, 4, 5, 6, 7, 9, 10, 13):
                cell.fill = INPUT
        wv.cell(r, 8, f"=F{r}/E{r}*G{r}")
        wv.cell(r, 11, f"=I{r}/E{r}*J{r}")
        wv.cell(r, 12, f"=COUNTIF($A$2:$A$200,A{r})")
        wv.cell(r, 14, f"=M{r}*(K{r}-H{r})/L{r}")
        wv.cell(r, 15, f"=M{r}*(I{r}-F{r})/E{r}*G{r}/L{r}")
        wv.cell(r, 16, f"=M{r}*I{r}/E{r}*(J{r}-G{r})/L{r}")
        c = wv.cell(r, 17, f"=ROUND(N{r}-O{r}-P{r},8)")
        c.fill = CHECK
        wv.cell(r, 18, v.old_source)
        wv.cell(r, 19, v.new_source)
        for col in (6, 8, 9, 11, 14, 15, 16):
            wv.cell(r, col).number_format = "0.00000"
    wv.freeze_panes = "B2"

    # ------------------------------------------------------------------ Items
    wi = wb.create_sheet("Items", 1)
    ih = ["Item", "Part No", "Description", "Qty FY2025", "Qty now", "Unit cost FY2025", "Unit cost now",
          "Value FY2025", "Value now", "Contribution (MYR)", "% of total change", "Direction",
          "Check: unit FY2025 = avg of suppliers", "Check: unit now = avg of suppliers",
          "Check: supplier shares = contribution (to 0.0001)", "Source FY2025", "Source now"]
    header(wi, 1, ih, [6, 9, 28, 8, 8, 12, 12, 11, 11, 13, 10, 10, 13, 13, 15, 52, 36])
    n = len(items)
    tot = n + 2
    for i, it in items.iterrows():
        r = i + 2
        rows = vrow[it.material_id]
        vr = f"Vendors!H{rows[0]}:H{rows[-1]}"
        vk = f"Vendors!K{rows[0]}:K{rows[-1]}"
        vn = f"Vendors!N{rows[0]}:N{rows[-1]}"
        vals = [it.item_no, it.material_id, it.description, num(it.qty_old), num(it.qty_new), num(it.unit_old),
                num(it.unit_new), num(it.value_old), num(it.value_new)]
        for c, x in enumerate(vals, 1):
            wi.cell(r, c, x).fill = INPUT
        wi.cell(r, 10, f"=I{r}-H{r}")
        wi.cell(r, 11, f"=J{r}/$J${tot}")
        wi.cell(r, 12, f'=IF(J{r}>0,"up",IF(J{r}<0,"down","unchanged"))')
        wi.cell(r, 13, f"=ROUND(ROUND(AVERAGE({vr}),5)-F{r},5)").fill = CHECK
        wi.cell(r, 14, f"=ROUND(ROUND(AVERAGE({vk}),5)-G{r},5)").fill = CHECK
        wi.cell(r, 15, f"=IF(ABS(SUM({vn})-J{r})<=0.0001,0,SUM({vn})-J{r})").fill = CHECK
        wi.cell(r, 16, it.old_source)
        wi.cell(r, 17, it.new_source)
        for col in (6, 7):
            wi.cell(r, col).number_format = "0.00000"
        for col in (8, 9, 10):
            wi.cell(r, col).number_format = "0.0000"
        wi.cell(r, 11).number_format = "0.0%"
    wi.cell(tot, 3, "TOTAL (sum of lines)").font = BOLD
    for col in "HIJ":
        c = wi[f"{col}{tot}"]
        c.value = f"=SUM({col}2:{col}{n + 1})"
        c.font = BOLD
        c.number_format = "0.0000"
    wi[f"K{tot}"] = f"=SUM(K2:K{n + 1})"
    wi[f"K{tot}"].number_format = "0.0%"
    r = tot + 2
    wi.cell(r, 3, "Stated TOTAL MATERIAL COST FY2025")
    wi.cell(r, 8, num(items.value_old.map(Decimal).sum())).fill = INPUT
    wi.cell(r, 16, "OldBOM_FY2025_200001_RICE_COOKER_1.8L.xlsx!Costing FY2025!M62")
    wi.cell(r + 1, 3, "Stated Material cost now (SAP footer)")
    wi.cell(r + 1, 9, num(new_total)).fill = INPUT
    wi.cell(r + 1, 16, "SAP_EXPORT_COSTED_BOM.csv line 22")
    wi.cell(r + 2, 3, "Total change in material cost").font = BOLD
    wi.cell(r + 2, 10, f"=I{r + 1}-H{r}").font = BOLD
    wi.cell(r + 3, 3, "Check: contributions add up to the total change")
    wi.cell(r + 3, 10, f"=ROUND(J{r + 2}-J{tot},6)").fill = CHECK
    wi.cell(r + 4, 3, "Change in %")
    wi.cell(r + 4, 10, f"=J{r + 2}/H{r}")
    wi.cell(r + 4, 10).number_format = "0.00%"
    wi.cell(r + 5, 3, "Product cost FY2025 (stated) / now (material x 1.20)")
    wi.cell(r + 5, 8, 69.6257).fill = INPUT
    wi.cell(r + 5, 9, f"=ROUND(I{r + 1}*1.2,4)")
    wi.cell(r + 5, 10, f"=I{r + 5}-H{r + 5}")
    wi.cell(r + 5, 16, "OldBOM_FY2025_200001_RICE_COOKER_1.8L.xlsx!Costing FY2025!M65; labour 8% + overhead 12%")
    for rr in range(r, r + 6):
        for col in "HIJ":
            if wi[f"{col}{rr}"].number_format == "General":
                wi[f"{col}{rr}"].number_format = "0.0000"
    wi.freeze_panes = "D2"

    # ------------------------------------------------------------------ Reasons
    wr = wb.create_sheet("Reasons")
    rh = ["Part No", "Description", "Vendor ID", "Supplier (as written)", "Effective", "Price", "Previous price",
          "Remark as written", "Reason (after rules)", "Flags", "Role", "Source (file!sheet!row)"]
    header(wr, 1, rh, [9, 26, 9, 30, 11, 9, 9, 38, 38, 34, 11, 62])
    desc = dict(zip(items.material_id, items.description))
    rs = reasons[reasons.material_id.isin(items.material_id) & reasons.role.isin(["reason", "next-change"])]
    rs = rs[rs.vendor_id.isin(vend.vendor_id) | rs.vendor_id.isna()]
    rs = rs.assign(_o=rs.material_id.map(lambda m: list(items.material_id).index(m)))
    rs = rs.sort_values(["_o", "vendor_id", "effective_date"])
    for i, x in enumerate(rs.itertuples(), 2):
        vals = [x.material_id, desc[x.material_id], x.vendor_id if isinstance(x.vendor_id, str) else "(unknown)",
                x.supplier_raw, x.effective_date, num(x.price), num(x.previous_price), x.remark_raw,
                x.reason_text, x.flags if isinstance(x.flags, str) else "", x.role, x.ref]
        for c, v in enumerate(vals, 1):
            wr.cell(i, c, v)
        if x.role == "next-change":
            for c in range(1, 13):
                wr.cell(i, c).font = Font(italic=True, color="7F7F7F")
    wr.freeze_panes = "C2"

    # ------------------------------------------------------------------ Answer
    wa = wb.create_sheet("Answer")
    items_n = items.assign(c=items.contribution.map(Decimal)).sort_values("c", ascending=False)
    total_change = new_total - items.value_old.map(Decimal).sum()
    lines = [
        f"Known answer #1 - RICE COOKER 1.8L (200001). Material cost FY2025 {items.value_old.map(Decimal).sum()} MYR "
        f"-> now {new_total} MYR: {total_change:+} MYR ({total_change / items.value_old.map(Decimal).sum():+.2%}). "
        f"Product cost (x1.20): {total_change * Decimal('1.2'):+.4f} MYR.",
        f"{(items.status == 'up').sum()} items went up, {(items.status == 'down').sum()} went down, "
        f"{(items.status == 'unchanged').sum()} unchanged. No items added or removed, no quantity or supplier changes.",
        "",
        "Items, largest contribution first (MYR, % of total change) and each supplier's 2026 reason(s):",
    ]
    for it in items_n.itertuples():
        lines.append(f"  {it.item_no} {it.material_id} {it.description}: {Decimal(it.contribution):+.4f} "
                     f"({Decimal(it.pct_of_total_change):.1f} %)")
        for v in vend[vend.material_id == it.material_id].itertuples():
            pe = Decimal(v.price_effect)
            fe = Decimal(v.fx_effect)
            lines.append(f"      {vnames.get(v.vendor_id, v.vendor_id)} ({v.currency}): {v.old_price} -> {v.new_price} "
                         f"/{v.per}; share {Decimal(v.contribution):+.5f} = own price {pe:+.5f} + FX {fe:+.5f}")
            lines.append(f"          2026: {v.reasons_2026}")
    lines += ["", "Points the AI answer must get right for this product:",
              "  - Inner pot (100009), air fryer basket (100018), heating element (100017) and alu heat plate "
              "(100013) explain most of the increase; copper heating coil (100012) is the largest decrease.",
              "  - Copper heating coil: all three suppliers cut prices but gave NO reason (blank remarks) -> "
              "'no reason recorded', the AI must not invent one.",
              "  - Air fryer basket / Dongguan Hengtai: price list says 2.64 on 01.09.2026, SAP uses 2.46 -> "
              "conflicting data, SAP's price explains the cost; flag it.",
              "  - Inner pot / Guangzhou Pearl 01.01.2026 'supplier said cost up' while the price went DOWN -> flag.",
              "  - Overseas suppliers: part of the change is the FX rate (USD 4.20 -> 4.28, EUR 4.95 -> 5.02, "
              "CNY 0.595 -> 0.600), not the supplier; e.g. Texas Polymer's pan price is unchanged (2.05 USD) "
              "and its whole share is FX.",
              "  - 2027 quotes are 'expected next change' only, never the reason."]
    for i, t in enumerate(lines, 1):
        wa.cell(i, 1, t)
    wa["A1"].font = BOLD
    wa.column_dimensions["A"].width = 160

    wb.save(OUT)
    print(f"-> {OUT}  ({n} items, {len(vend)} supplier rows, {len(rs)} reason rows)")


if __name__ == "__main__":
    main()
