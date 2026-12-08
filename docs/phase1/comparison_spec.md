# Comparison spec: FY2025 BOM vs current costed BOM (Phase 1, task 1.8)

Code: `src/pce/compare.py`. Run for all products: `scripts/build_comparison.py` →
[comparison_items.csv](comparison_items.csv), [comparison_vendors.csv](comparison_vendors.csv).
Hand check: [worked_example_200001.xlsx](worked_example_200001.xlsx).

## Inputs

| Side | Source | Lines | Values |
|---|---|---|---|
| Old (FY2025) | `Old Product Bom/OldBOM_FY2025_<product>…xlsx`, sheet `Costing FY2025` | `old_bom_lines` + `old_bom_supplier_prices` | `Unit Cost (avg)`, `Ext. Cost`, `TOTAL MATERIAL COST`; FX from sheet `FX Rates` |
| New (now) | `SAP_EXPORT_COSTED_BOM.csv` (costing date 01.12.2026) | `costed_bom_current` | `Unit cost`, `Value`, footer `Material cost` |
| New supplier detail | `SAP_EXPORT_PRICE_CONDITIONS.csv` valid on 01.12.2026 + full-precision price-list prices + TCURR | via the costing rule | per-supplier MYR/unit |

Both sides are **material cost in MYR**. Labour and overhead are not in SAP's export; see costing_rule.md.

## Join

- Key: **product_id + material_id** (part number). Never the description (old sheets abbreviate: `ALU HEAT PLATE`).
- Each material must appear once per product on each side (checked; raise if not).
- Full outer join, so items only on one side survive.

## Per item (`item_changes`)

| Field | Definition |
|---|---|
| `qty_old`, `qty_new` | quantity per product |
| `unit_old`, `unit_new` | MYR per unit as stated (5 dp) |
| `value_old`, `value_new` | stated `Ext. Cost` / `Value` (4 dp); 0 if the item is absent on that side |
| **`contribution`** | `value_new − value_old` |
| `pct_of_total_change` | `contribution / (Σ value_new − Σ value_old) × 100` (can exceed ±100 % when other items offset; empty if the total change is 0) |
| `status` | `up` / `down` / `unchanged` (both sides), `added` (new only), `removed` (old only) |
| `price_effect` | `(unit_new − unit_old) × qty_old` |
| `qty_effect` | `(qty_new − qty_old) × unit_new` (all of the value for added / removed items) |
| `rounding` | `contribution − price_effect − qty_effect` (the sources' last-digit rounding, ≤ 0.0001 per line) |
| `vendor_set` | `same`, or the vendors added (`+id`) / dropped (`−id`) |
| `flags` | `qty-changed`, `item-added`, `item-removed`, `supplier-set-changed`, `item-no-changed` |
| sources | `file!sheet!row` of the old line, SAP line number of the new line |

**Check (must hold for every product):** `Σ contribution = SAP material cost − FY2025 TOTAL MATERIAL COST`,
exactly (both totals are sums of the same stated line values).

## Per supplier (`vendor_changes`) — who moved the item's cost

With *n_old*, *n_new* suppliers and MYR/unit prices *o_v*, *m_v*:

| Field | Definition |
|---|---|
| `contribution` (supplier share) | `qty_new × m_v / n_new − qty_old × o_v / n_old` (0 for the side where the vendor is absent) |
| `price_effect` | the supplier's own price change at the old FX: `qty × (new price − old price) / per × old FX / n` |
| `fx_effect` | the exchange-rate change on the new price: `qty × new price / per × (new FX − old FX) / n` |
| `old_price`, `new_price`, `old_fx`, `new_fx`, `per`, `currency` | inputs, with sources |
| `reasons_2026`, `next_change_2027` | from [reason_rules.md](reason_rules.md) |

`price_effect + fx_effect = contribution` exactly when supplier set, quantity, per and currency are unchanged;
otherwise the two effects are left empty and the item is flagged (a structure change cannot be split fairly).
Σ supplier shares = item contribution within the source rounding (max difference seen 0.00009).

Why the FX split matters: for overseas suppliers part of the change is the exchange rate, not the supplier
(USD 4.20 → 4.28, EUR 4.95 → 5.02, CNY 0.595 → 0.600). Example: Texas Polymer's pan price stayed 2.05 USD
("unchanged"), yet its share of the 200001 pan increase is +0.0547 MYR — all FX. The answer must say so instead of
attaching a supplier remark to it.

## Cases

| Case | In this data? | Handling |
|---|---|---|
| Item price changed | yes (every product) | `up` / `down`, split by supplier |
| Item unchanged | yes (8 lines across 7 products) | `unchanged`, contribution 0 |
| Item added | no | `added`, contribution = new value, qty_effect = all; reason = "new item in the BOM" (no price-list reason applies) |
| Item removed | no | `removed`, contribution = −old value |
| Quantity changed | no | split into price effect and qty effect; flag |
| Supplier set changed | no (old sheets and SAP have the same vendors per item on both dates) | shares still sum to the item; own-price/FX split left empty; flag; the AI must say "a supplier was added/dropped" |
| Item number changed, same material | no | matched by material; flag |
| Same material twice in a BOM | no | error (key not unique) |

The cases not in the data are covered by unit tests with synthetic BOMs (`tests/test_phase1.py`).

## Results (all 12 products) — every product adds up

| Product | Change (MYR) | Σ contributions | Up / down / unchanged | Largest item |
|---|---|---|---|---|
| 200001 | +3.5791 | +3.5791 | 11 / 4 / 0 | 100018 AIR FRYER BASKET +1.2567 (35 %) |
| 200002 | +4.8267 | +4.8267 | 14 / 2 / 0 | 100018 +1.2567 (26 %) |
| 200003 | +3.1477 | +3.1477 | 12 / 5 / 1 | 100018 +1.2567 (40 %) |
| 200004 | +3.6402 | +3.6402 | 13 / 5 / 0 | 100018 +1.2567 (35 %) |
| 200005 | +3.5432 | +3.5432 | 13 / 6 / 1 | 100023 MOTOR 120W +1.1164 (32 %) |
| 200006 | +3.1374 | +3.1374 | 10 / 6 / 0 | 100023 MOTOR 120W +1.1164 (36 %) |
| 200007 | +2.4479 | +2.4479 | 13 / 5 / 1 | 100018 +1.2567 (51 %) |
| 200008 | +3.4039 | +3.4039 | 14 / 4 / 1 | 100018 +1.2567 (37 %) |
| 200009 | +1.6804 | +1.6804 | 15 / 4 / 0 | 100010 ALUMINIUM DIECAST BASE +0.8732 (52 %) |
| 200010 | +2.6109 | +2.6109 | 11 / 3 / 1 | 100018 +1.2567 (48 %) |
| 200011 | +0.4965 | +0.4965 | 11 / 7 / 1 | 100012 COPPER HEATING COIL −0.6018 (−121 %) |
| 200012 | +5.0906 | +5.0906 | 16 / 2 / 2 | 100018 +1.2567 (25 %) |

Note 200011: a small net change hides large moves in both directions; the answer must show the ups and the downs,
not only the net figure.
