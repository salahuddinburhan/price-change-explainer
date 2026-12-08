# Phase 1 summary: understand the data

Goal: know every file well enough that the Phase 2 cleaning can be written with no guessing. No AI was used on
the data; everything below is reproducible with the scripts.

## Status against "done when"

| Criterion | Result |
|---|---|
| Every one of the 67 files profiled and its layout identified | **67/67** — 6 SAP exports, 49 price lists (layouts A 13, B 12, C 11, D 13), 12 old BOMs ([data_inventory.md](data_inventory.md)) |
| Every supplier name mapped to an SAP vendor ID, or flagged | **42 spellings**: 37 mapped (27 exact, 10 prefix, 0 fuzzy needed), **5 flagged** as suppliers unknown to SAP ([supplier_aliases.csv](supplier_aliases.csv)) — needs one manual review (`reviewed` column) |
| Costing rule reproduces ≥ 99 % of SAP costed BOM lines, every miss explained | **214/214 exact** on SAP, **214/214** on the FY2025 sheets and **214/214** rebuilding FY2025 from SAP history ([costing_rule.md](costing_rule.md)) |
| Comparison for 200001 done by hand and adds up | +3.5791 MYR, contributions sum exactly; spreadsheet with live formulas and zero-checks ([worked_example_200001.xlsx](worked_example_200001.xlsx)) |
| Unseen evaluation products chosen and set aside | 200003, 200008, 200011 ([product_split.md](product_split.md)) |

## Key findings

1. **SAP exports round the price to 2 dp, SAP does not.** The price-conditions export shows `0,65`, SAP costs
   with 0.6513. With the export alone the costing hypothesis matches 65 % of lines; with the full-precision price
   taken from the price list (same vendor, item, date, and equal to SAP to the cent) it matches 100 %.
2. **The costing rule is exactly the one written in the old sheets**: simple average over the vendors valid on the
   costing date of price / per × FX (TCURR on that date), 5 dp. FY2025 FX sheet = TCURR on 31.12.2025.
3. **Old BOM vs SAP is like with like only on material cost.** SAP's costed BOM has no labour/overhead; the old
   sheet adds 8 % + 12 %. Product-level change = material change × 1.20 *if* those percentages still apply.
4. **Structure did not change**: the same 214 items, quantities and supplier sets on both dates. Every change is
   a price change or an FX change. The code still handles added/removed items, quantity and supplier-set changes
   (unit-tested on synthetic data).
5. **Exchange rates explain part of every overseas change** (USD 4.20 → 4.28, EUR 4.95 → 5.02, CNY 0.595 → 0.600),
   so each supplier's share is split into own-price effect and FX effect.
6. **SAP vs price lists**: 504 match, 58 "no change" confirmations, 125 future (2027) quotes, and **7 real
   conflicts** — 2 digit swaps (2.46 vs 2.64; 82.14 vs 82.41) and 5 price-list changes SAP never applied. SAP's
   numbers reproduce the cost, so **SAP is the source of the cost, the price list the source of the reason**.
7. **The 39 yellow cells are 5 rows**, all 2027 quotes, with remarks like `TBC` / `Supplier to revert`.
8. **Reasons**: 192 price-list rows are effective in 2026; 32 have no usable reason; 11 are marked `?`; 4 say the
   opposite of the price move (`supplier said cost up` on a decrease). These are what the AI must not paper over.
9. **Layouts A and C have no Per column** although 8 of their items are priced per 100/1000 in SAP: Per comes from SAP.
10. **SAP list reports repeat their page header every ~50 lines**, write negatives as `3,45-`, and use
    different-length dashed rules — easy to mis-parse.

## Decisions

| Decision | Why |
|---|---|
| Join old ↔ new on product + part number, never description | old sheets abbreviate names |
| Use stated Value / Ext. Cost for contributions, not recomputed values | the sources' last digit is not reproducible; stated values make contributions sum exactly |
| Dates `dd/mm/yyyy` | Malaysian convention; SAP confirms 34 of 35 ambiguous dates |
| Unknown suppliers are flagged, not fuzzy-matched | prefix + margin rule; `Munich Sensortechnik` must not become `Stuttgart Technik` |
| Reasons only from 2026 rows; 2027 = next change; blank/`-`/yellow/`see email` = "no reason recorded" | phase plan + README; nothing invented |
| Remarks quoted as written, with trust flags | traceability; typos and Malay are kept |
| Price-list remark on a price SAP doesn't have → shown with a warning, not as the cause | the cost comes from SAP |
| Evaluation products 200003, 200008, 200011 | most hard cases; see product_split.md |

## Open questions for Phase 2

1. Item manager to confirm the 2 digit-swap prices and whether the 5 missing price-list changes were rejected or
   are pending in SAP (data_issues.md §5). Until then they stay flagged.
2. Will the 5 new 2027 suppliers get SAP vendor numbers (and replace someone)? Affects the "expected next change".
3. Do labour 8 % / overhead 12 % still apply in 2026? Needed before quoting a product-level (not material) change.
4. `supplier_aliases.csv` needs its one manual review (fill `reviewed`).
5. `sample_data/` must be fictional — decide between scrambling the three sample products or generating look-alikes.
6. Phase 2 should turn the Phase 1 readers (`src/pce/`) into the cleaning pipeline that writes the target tables
   of [data_dictionary.md](data_dictionary.md), with the check scripts as regression tests.

## Files

| File | Task | Made by |
|---|---|---|
| [data_inventory.md](data_inventory.md) | 1.2 | `scripts/profile_data.py` |
| [data_dictionary.md](data_dictionary.md) | 1.3 | written |
| [data_issues.md](data_issues.md) | 1.4, 1.7 | written from script outputs |
| [supplier_aliases.csv](supplier_aliases.csv) | 1.5 | `scripts/build_supplier_aliases.py` |
| [costing_rule.md](costing_rule.md), [costing_check.csv](costing_check.csv) | 1.6 | `scripts/check_costing.py` |
| [sap_vs_pricelist.csv](sap_vs_pricelist.csv) | 1.7 | `scripts/check_sap_vs_pricelist.py` |
| [comparison_spec.md](comparison_spec.md), [comparison_items.csv](comparison_items.csv), [comparison_vendors.csv](comparison_vendors.csv) | 1.8 | `scripts/build_comparison.py` |
| [reason_rules.md](reason_rules.md), [reasons_all.csv](reasons_all.csv) | 1.9 | `scripts/build_comparison.py` |
| [worked_example_200001.xlsx](worked_example_200001.xlsx) | 1.10 | `scripts/make_worked_example.py` (formulas, to check by hand) |
| [product_split.md](product_split.md) | 1.11 | written from coverage counts |

Re-run everything (order matters):

```
python scripts/profile_data.py
python scripts/build_supplier_aliases.py
python scripts/check_costing.py
python scripts/check_sap_vs_pricelist.py
python scripts/build_comparison.py
python scripts/make_worked_example.py
python tests/test_phase1.py
```

Note: the generated CSVs contain rows for the evaluation products and are derived from company data. Before the
repository goes public, decide whether `docs/phase1/*.csv` and the worked example are committed (they are company
prices). Decide this in Phase 2 before the first push.
