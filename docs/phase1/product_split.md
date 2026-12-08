# Product split: development, sample data, unseen evaluation (Phase 1, task 1.11)

Chosen from coverage **statistics only** (counts per product below), not from reading the products' answers.

| Use | Products | Purpose |
|---|---|---|
| **Worked example** (known answer #1) | 200001 RICE COOKER 1.8L | hand check of the comparison and reasons ([worked_example_200001.xlsx](worked_example_200001.xlsx)) |
| **Development** (look freely) | 200001, 200002 RICE COOKER 1.0L, 200004 AIR FRYER 4L, 200006 STANDING FAN 16IN, 200007 STEAM IRON 2200W, 200010 INDUCTION COOKER 2000W | build and tune the cleaning, comparison and prompts |
| **`sample_data/`** (public, in the repo) | 200005 BLENDER 1.5L, 200009 TOASTER 2-SLICE, 200012 SLOW COOKER 3.5L | let anyone run the tool; made fictional in Phase 2 (see below) |
| **Evaluation — keep unseen** | **200003 ELECTRIC KETTLE 1.7L, 200008 HAIR DRYER 1800W, 200011 WATER DISPENSER HOT/COLD** | final test set for the AI answers; do not open their outputs, comparison rows or answers while building |

## Coverage (from `scripts/build_comparison.py` outputs)

| Product | Items | Up / down / same | Change MYR | Multi-supplier items | Per 100/1000 items | 2026 "no reason" rows | Items with only blank reasons | `?` remarks | Remark vs price conflicts | SAP conflicts | 2027 no-reply | 2027 unknown supplier |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 200001 | 15 | 11/4/0 | +3.58 | 13 | 3 | 12 | 1 | 5 | 1 | 1 | 1 | 0 |
| 200002 | 16 | 14/2/0 | +4.83 | 14 | 4 | 12 | 1 | 6 | 1 | 1 | 3 | 0 |
| **200003** | 18 | 12/5/1 | +3.15 | 15 | 7 | 12 | 2 | 6 | 0 | 3 | 1 | 2 |
| 200004 | 18 | 13/5/0 | +3.64 | 15 | 4 | 16 | 1 | 5 | 1 | 4 | 0 | 2 |
| *200005* | 20 | 13/6/1 | +3.54 | 16 | 8 | 11 | 2 | 3 | 2 | 3 | 1 | 2 |
| 200006 | 16 | 10/6/0 | +3.14 | 13 | 4 | 13 | 1 | 3 | 1 | 3 | 3 | 2 |
| 200007 | 19 | 13/5/1 | +2.45 | 15 | 7 | 11 | 2 | 6 | 2 | 1 | 1 | 1 |
| **200008** | 19 | 14/4/1 | +3.40 | 14 | 6 | 19 | 3 | 5 | 0 | 5 | 0 | 1 |
| *200009* | 19 | 15/4/0 | +1.68 | 17 | 8 | 9 | 1 | 6 | 2 | 1 | 3 | 1 |
| 200010 | 15 | 11/3/1 | +2.61 | 12 | 3 | 12 | 2 | 4 | 0 | 1 | 0 | 2 |
| **200011** | 19 | 11/7/1 | +0.50 | 15 | 7 | 9 | 2 | 0 | 3 | 0 | 2 | 0 |
| *200012* | 20 | 16/2/2 | +5.09 | 15 | 5 | 11 | 2 | 4 | 3 | 1 | 2 | 2 |

All products have overseas suppliers in USD, EUR and CNY, so currency coverage is the same everywhere.
"SAP conflicts" counts supplier rows flagged `sap-…` in 2026.

## Why these three for evaluation

| Product | Hard cases it tests |
|---|---|
| 200003 ELECTRIC KETTLE | contains 100040 POLYBAG (price-list/SAP digit swap **and** a July price not in SAP, remark `see email`); 7 per-100/1000 items; 2 unknown 2027 suppliers |
| 200008 HAIR DRYER | most "no reason recorded" (19) and 3 items with only blank reasons; most SAP conflicts (5) — tests that the AI does not invent reasons |
| 200011 WATER DISPENSER | tiny net change (+0.50) hiding big ups and downs (copper coil −0.60 = −121 % of the change); 3 remark-contradicts-price cases — tests that the AI reports both directions and spots contradictions |

Together they cover: several suppliers, blank reasons, overseas currency + FX effect, per 100/1000, conflicting
data, unknown suppliers, yellow no-reply rows, uncertain remarks.

## Why these three for `sample_data/`

200005, 200009, 200012 have the most per-100/1000 items (8, 8, 5), unchanged items, no-reply and unknown 2027
suppliers, so a user trying the sample sees every kind of case. 200012 has the largest change (+5.09).

## Limits of "unseen" (be honest in the evaluation)

- Items are shared across products (e.g. 100018 AIR FRYER BASKET is in 8 of 12). Item-level facts of the
  evaluation products are therefore partly seen through development products; only the **product-level answer**
  (totals, ranking, wording) is unseen.
- Phase 1 ran its data checks on all 12 products in aggregate (needed to prove the costing rule). The CSV outputs
  in `docs/phase1/` contain rows for the evaluation products: **do not read those rows** when building prompts.
- `sample_data/` must be fictional (SUBMISSION.md §3.6): in Phase 2, copy only these three products' files and
  scramble names/prices consistently, or generate look-alike files — never ship the company's real files.
