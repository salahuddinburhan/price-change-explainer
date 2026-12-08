# How SAP costs a BOM (Phase 1, task 1.6)

Test script: `scripts/check_costing.py` → [costing_check.csv](costing_check.csv) (one row per line per test).
Code: `src/pce/costing.py`.

## The rule (confirmed)

For a component on costing date *d*:

```
for every vendor info record of the component valid on d   (valid_from <= d <= valid_to)
    MYR per unit_v = net price_v / per_v × FX(currency_v → MYR, latest TCURR rate with valid_from <= d)
unit cost = ROUND( simple average of MYR per unit_v over those vendors , 5 dp )      half-up
value     = qty × unit cost, 4 dp                                                     (±0.0001, see below)
material cost of the product = Σ value                                                (= SAP footer, exact)
```

- **Simple** average: each valid vendor counts once, no weighting by volume or share.
- **Per** matters: screws, labels, paste etc. are priced per 100 or per 1000 (`20.05 MYR / 1000` = 0.02005 per piece).
- **FX**: the TCURR rate valid on the costing date (TCURR has 10 rate dates per currency, 01.01.2024 … 01.10.2026). On 01.12.2026:
  USD 4.28, EUR 5.02, CNY 0.600. On 31.12.2025 (FY2025): USD 4.20, EUR 4.95, CNY 0.595, exactly the old sheets' FX tab.
- The costing date of the current costed BOM is in its header: `Costing date: 01.12.2026` (setting `COSTING_DATE` in `.env`).

### The one non-obvious part: the price precision

`SAP_EXPORT_PRICE_CONDITIONS.csv` shows **Net price rounded to 2 decimals** (`0,65`), but SAP costs with the full
price (Anggun 100005: 0.6513). With only the export, the hypothesis matches **139 of 214 lines (65 %)**. The full
prices are in the item manager's price lists. Rule used:

> For each SAP condition, take the price-list entry with the **same vendor, item and effective date whose price
> rounds (half-up, 2 dp) to the SAP price**. If there is none, use the SAP price and record why.

This is safe because the match must agree on vendor, item, date and price (to the cent); it never lets the price
list override SAP. Where they disagree, SAP wins for the cost (see the conflicts below).

## Results

| Test | What | Lines | Within ±0.0001 | Exact (5 dp) |
|---|---|---|---|---|
| 1a | SAP costed BOM 01.12.2026 from the SAP export alone (2-dp prices) | 214 | 139 (65.0 %) | 130 |
| **1b** | **SAP costed BOM 01.12.2026, full-precision prices** | **214** | **214 (100 %)** | **214** |
| **2a** | **Old BOM FY2025 from its own supplier rows and its own FX sheet** | **214** | **214 (100 %)** | **214** |
| **2b** | **Old BOM FY2025 rebuilt from SAP price history + TCURR on 31.12.2025** | **214** | **214 (100 %)** | **214** |

Target was ≥ 99 % with every miss explained: **100 % with no unexplained line.** Test 2b also shows that the
FY2025 sheets and SAP follow the same rule and the same supplier sets, so the comparison is like with like.

### Lines that need explaining

**Test 1a (75 lines outside tolerance)** — all caused by the 2-dp display rounding (S9 in data_issues.md).
They all match in 1b.

**Test 1b — 9 lines use the SAP price instead of the price list, and still match exactly:**

| Product(s) | Item | Vendor | Price list | SAP | Result |
|---|---|---|---|---|---|
| 200001, 02, 03, 04, 07, 08, 10, 12 | 100018 AIR FRYER BASKET | 100011 Dongguan Hengtai, 01.09.2026 | 2.64 USD | 2.46 USD | SAP's 2.46 reproduces the cost → price list wrong (or not yet in SAP) |
| 200003 | 100040 POLYBAG LDPE | 100005 Utama, 01.01.2026 | 82.41 / 1000 | 82.14 / 1000 | SAP's 82.14 reproduces the cost |

So SAP really does cost with *its own* record. These become conflicting-data cases (data_issues.md §4).

**Value / Ext. Cost (last digit).** `value = round(qty × unit cost, 4)` equals the stated SAP Value on 211/214
lines and the FY2025 Ext. Cost on 199/214; every other line is off by exactly 0.0001. No single rounding order
(rounding each vendor price to 5 dp first, rounding the average first or not, half-up or half-even) reproduces
both sources' last digit — a grid search of 24 variants was run. This is below the stated tolerance (±0.0001) and
does not matter for the explanation, so **the comparison always uses the stated Value / Ext. Cost**, never a
recomputed one. That keeps the contributions summing exactly to the stated totals.

## Totals: like with like

| | FY2025 old BOM | SAP costed BOM |
|---|---|---|
| What the total is | `TOTAL MATERIAL COST`, then + 8 % assembly labour + 12 % factory overhead = `TOTAL PRODUCT COST` | `Material cost` only (no labour, no overhead) |
| Costing date | 31.12.2025 | 01.12.2026 |
| Material = Σ lines | yes (12/12) | yes (12/12) |

**Compare material with material.** Labour and overhead are a fixed % of material in the FY2025 sheet
(arithmetic checked on all 12), so *if* the same percentages apply in 2026, product cost change = material change ×
1.20. That is an assumption (SAP's export does not show labour or overhead) and must be stated whenever a
product-level figure is quoted.

| Product | FY2025 material | Now (SAP) | Change | Change % |
|---|---|---|---|---|
| 200001 RICE COOKER 1.8L | 58.0214 | 61.6005 | +3.5791 | +6.17 % |
| 200002 RICE COOKER 1.0L | 67.0459 | 71.8726 | +4.8267 | +7.20 % |
| 200003 ELECTRIC KETTLE 1.7L | 47.5843 | 50.7320 | +3.1477 | +6.61 % |
| 200004 AIR FRYER 4L | 52.4988 | 56.1390 | +3.6402 | +6.93 % |
| 200005 BLENDER 1.5L | 59.2945 | 62.8377 | +3.5432 | +5.98 % |
| 200006 STANDING FAN 16IN | 50.7180 | 53.8554 | +3.1374 | +6.19 % |
| 200007 STEAM IRON 2200W | 45.6603 | 48.1082 | +2.4479 | +5.36 % |
| 200008 HAIR DRYER 1800W | 58.2076 | 61.6115 | +3.4039 | +5.85 % |
| 200009 TOASTER 2-SLICE | 45.9105 | 47.5909 | +1.6804 | +3.66 % |
| 200010 INDUCTION COOKER 2000W | 48.7426 | 51.3535 | +2.6109 | +5.36 % |
| 200011 WATER DISPENSER HOT/COLD | 45.6486 | 46.1451 | +0.4965 | +1.09 % |
| 200012 SLOW COOKER 3.5L | 66.2678 | 71.3584 | +5.0906 | +7.68 % |

## Why it matters later

- Scenario 1: the "new" side of the comparison is SAP's own number; we only need the rule to split each item's
  change into supplier shares, own-price effect and FX effect ([comparison_spec.md](comparison_spec.md)).
- Scenario 2: re-costing must reproduce today's cost before applying any submission. Test 1b is that check, and
  it needs the full-precision prices (the 2-dp export alone gets 65 %).
