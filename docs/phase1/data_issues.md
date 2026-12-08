# Data quality log (Phase 1, tasks 1.4 and 1.7)

**Rule.** Anything with one fixed meaning is **fixed** in code (number and date formats, layout, IDs).
Anything that could mean two things is **flagged**, never guessed (unknown supplier, blank remark,
a price that disagrees with SAP, an ambiguous date that SAP does not confirm). Flagged rows are kept,
never dropped, and carry their flag into the AI answer.

Counts come from `scripts/profile_data.py`, `scripts/check_sap_vs_pricelist.py`,
`scripts/build_comparison.py` (re-run them to refresh).

## 1. SAP exports

| # | Issue | File | Example | How often | Cleaning rule | Fix / flag |
|---|---|---|---|---|---|---|
| S1 | `;` separator, European numbers | all 3 CSV | `0,70012`, `1.000` | every number | drop `.` thousands, `,` → `.` (`parsing.eu_decimal`) | fix |
| S2 | Minus sign written after the number | PRICE_CONDITIONS `Chg %` | `3,45-` | 68 rows | move `-` to the front | fix |
| S3 | Title block (3 lines + `;;;` + header + dashed rule) **repeats at every page break** | all 3 CSV | page 2 header at line 56 | 5 + 5 + 13 pages | keep only lines starting with a digit (SAP ID); count page headers | fix |
| S4 | Dashed rule length differs (`------;` vs `-------;`) | PRICE_CONDITIONS | line 6 | 1 file | match `^-+;` | fix |
| S5 | Footer lines `*` (group count / sub-total) and `**` (grand total) between data | all 3 CSV | `*;;;;Material cost 000000000000200001:;;;;61,6005;MYR` | 13 / 13 / 20 | separate from data; use as checks (all reconcile) | fix |
| S6 | Leading zeros on IDs | all | `000000000000200001` | every ID | strip zeros, keep as text | fix |
| S7 | Descriptions right-padded with spaces | all 3 CSV | `RICE COOKER 1.8L␣␣␣…` | every row | strip | fix |
| S8 | Dates `dd.mm.yyyy`; `31.12.9999` = no end date | BOM, PRICE_CONDITIONS | `31.12.9999` | 506 valid-to | parse; `open_ended = true` | fix |
| S9 | **Net price shown rounded to 2 dp**, but SAP costs with the full price | PRICE_CONDITIONS | Anggun 100005: `0,65` vs real 0.6513 | 75 of 214 costed lines affected | take the full-precision price from the price list when it rounds to the SAP price on the same date ([costing_rule.md](costing_rule.md)) | fix (rule) |
| S10 | SE16 dumps: tab separated, 3 title lines | SE16_* | `Table:   LFA1` | 3 files | skip to first line with a tab | fix |
| S11 | TCURR inverted date `99999999 − yyyymmdd` | SE16_TCURR | `79759898` = 2024-01-01 | 30 rows | convert; rate valid until next date | fix |
| S12 | CRLF line ends | all | | all 6 | universal newline read | fix |
| S13 | Item 100025 LED INDICATOR RED has prices but is in no BOM | PRICE_CONDITIONS, price list | | 1 item | keep; not used by any product | flag (info) |

SAP internal consistency checked and clean: no overlapping or gapped validity periods per vendor × material,
no duplicate keys, vendor names and currencies match LFA1, descriptions match MARA, BOM = costed BOM lines,
footer totals = sum of lines.

## 2. Price lists (49 files, 704 data rows)

| # | Issue | Example | How often | Cleaning rule | Fix / flag |
|---|---|---|---|---|---|
| P1 | **Four layouts** (A 13 files, B 12, C 11, D 13); header row 3–6; sheet names vary | see [data_inventory.md](data_inventory.md) | 49 files | detect layout from the exact header text; map columns per layout (`pricelists.COLUMN_MAP`) | fix |
| P2 | Layout D: supplier written only on the first row of its block (merged cells) | `PriceList_100004…!prices!A6:A10` | 149 rows | fill down within the file | fix |
| P3 | Layout B: `--- 2024 ---` separator rows; blank rows inside data | `PriceList_100002…!prices!7` | 48 separator, 24 blank | skip | fix |
| P4 | Mixed date formats: Excel dates, `01-Jan-27`, `01/10/2025` | | 508 / 94 / 102 | parse each kind (`parsing.excel_date`) | fix |
| P5 | Slash date where `dd/mm` and `mm/dd` are both valid | `01/04/2026` | 35 | read as `dd/mm` (sheet header `Updated: 01/12/2026` = SAP run date); **SAP confirms 34**; 1 confirmed by neither reading (`PriceList_100008…!16`, also a P13 row) | fix, flag the 1 |
| P6 | Price stored as text with currency | `CNY 3.74`, `EUR 2.88` (old price) | 18 price + 4 old-price cells | strip currency, check it equals the Cur column (always does) | fix |
| P7 | **No Per column in layouts A and C** | `PriceList_100045_SELF_TAP_SCREW_3X10` (SAP per 1000) | 365 rows in 24 files; 8 items have per ≠ 1 in SAP (100025, 26, 32, 38, 40, 41, 45, 46; 112 rows) | take `per` from the SAP info record of the same vendor × material (`per_source = SAP`); the price-list prices of these rows equal SAP's price per SAP `Per`, so the SAP `Per` is the right one | fix (from SAP) |
| P8 | Per written as `pc` | `PriceList_100004…!prices!E15` | 27 | `pc` = 1 | fix |
| P9 | Origin variants | `L`, `OS`, `Local`, `Overseas`, `LOCAL (FIXED)` | 190 rows | map to Local/Overseas; `(FIXED)` = single fixed supplier (items 100023, 27, 34, 39, 42, 48) | fix |
| P10 | Supplier name variants | `Ho Chi`, `Ningbo Sunrise`, `Bintang Supplies` | 42 spellings | normalise + prefix/fuzzy match to LFA1 ([supplier_aliases.csv](supplier_aliases.csv)) | fix |
| P11 | **Supplier not in SAP** | `Kedah Metalcraft`, `Munich Sensortechnik`, `PENANG PRECISION PARTS SDN BHD`, `FOSHAN GREENLINE MOULDING CO LTD`, `BANGKOK ALLIED COMPONENTS CO LTD` | 5 rows, all 2027 quotes | keep with `vendor_id` empty; never matched to a look-alike (e.g. `Munich Sensortechnik` ≠ `Stuttgart Technik`) | **flag** |
| P12 | **Yellow cells `FFF2CC` = no reply yet** | `PriceList_100047…!A25:I25` | 39 cells = **5 rows** (100010, 100014, 100016, 100024, 100047), all 2027 | read fill colour; `no_reply = true`; price may be blank (4) or a stale number (100024 has 0.9108) → never used as a price | **flag** |
| P13 | Remark blank or `-` | | 181 blank + 27 `-` / `- ?` (32 of the 192 rows effective in 2026) | → "no reason recorded" | **flag** |
| P14 | Remark that is a pointer, not a reason | `see email`, `TBC`, `Supplier to revert`, `Chasing, no reply yet` | `see email` 6 rows (1 in 2026: 100040 Utama); `TBC` / `Supplier to revert` / `Chasing…` are all on the yellow rows (P12) | → "no reason recorded" + flag `pointer-not-reason` | **flag** |
| P15 | Uncertain remark (`?`) | `PP resin cost increase ?`, `Promo price ?` | 29 (11 in 2026) | keep as written, flag `uncertain-?` | **flag** |
| P16 | Remark contradicts the price move | `supplier said cost up` while price fell (100009 Guangzhou Pearl 2.72 → 2.61); `increase` on −4 % (100044 Hamburg) | 15 (4 in 2026) | keep as written, flag `remark-says-up-price-went-down` | **flag** |
| P17 | Typos | `Promop rice`, `csot`, `revisino`, `labuor`, `ipmact`, `aul ingot` | 18 distinct | keep the original text for traceability; the AI may read through typos but must quote the source | keep |
| P18 | Vague remarks | `price up`, `increase`, `supplier said cost up`, `Annual price review`, `General cost increase`, `Cost up across the board` | 62 | keep; AI must say the reason is vague, not invent detail | keep (AI rule) |
| P19 | Mixed case / Malay | `PP RESIN COST INCREASE`, `gaji min naik, labour cost up` | 11 upper-case texts, 17 Malay rows | keep as written | keep |
| P20 | Remark mentions a currency the supplier does not quote in | `RMB exchange rate adjustment` from Stuttgart (EUR) | a few | keep; flag in AI evaluation | keep (AI rule) |
| P21 | `chg %` columns: fraction (B, D), text `+4.5%` (C) | | 270 / 148 | ignore; recompute from prices | fix |
| P22 | `Recv` / `Date rec'd` mixed formats | `06-Nov-26`, Excel date | 66 | parse; informational only | fix |
| P23 | Row order differs per layout (A newest first) | | | sort by date after cleaning | fix |

## 3. Old product BOMs (12 files, 214 lines, 557 supplier rows)

| # | Issue | Example | How often | Cleaning rule | Fix / flag |
|---|---|---|---|---|---|
| O1 | Merged cells over each multi-supplier block | `A21:A23`, `L44:L46` | 113–159 ranges per file | value is in the top-left cell; a row with empty Item and a supplier = extra supplier of the item above | fix |
| O2 | Category heading and sub-total rows between items | `PLASTIC PARTS`, `Sub-total plastic parts` | 5–6 per file | skip; keep `category` on the item; sub-totals used as checks | fix |
| O3 | Totals block + rule text at the bottom | `TOTAL MATERIAL COST` … `TOTAL PRODUCT COST` | 4 + 1 rows | read into `old_bom_totals` | fix |
| O4 | Descriptions abbreviated vs SAP | `ALU HEAT PLATE`, `PCB CTRL`, `NTC TEMP SENSOR` | 18 lines | join on Part No only | fix |
| O5 | Supplier name variants (same as P10) | `Texas Polymer`, `Perkasa Industries` | 37 spellings | alias table | fix |
| O6 | Part No / Item stored as text or number | `'0010'`, `100005` | all | strip, zero-pad item to 4 | fix |
| O7 | FX rates on their own sheet | USD 4.20, EUR 4.95, CNY 0.595 from 01.10.2025 | 12 files | read; equal to TCURR on 31.12.2025 (checked) | fix |
| O8 | Ext. Cost last digit not always `round(qty × unit, 4)` | 100022: 0.75305 → 0.7530 | 15 of 214 | use the stated value (±0.0001), see [costing_rule.md](costing_rule.md) | keep stated |

## 4. SAP vs price lists (task 1.7) — the "conflicting data" cases

`scripts/check_sap_vs_pricelist.py` → [sap_vs_pricelist.csv](sap_vs_pricelist.csv). Key = vendor × material ×
effective date. Price-list price rounded half-up to 2 dp before comparing (S9).

| Category | Rows | Meaning | Action |
|---|---|---|---|
| match | 504 | same price, currency and per | – |
| PL_ONLY_SAME_PRICE | 58 | price-list row confirms an unchanged price ("No change", "Same as last year"); SAP keeps its earlier record, because SAP only creates a record when the price changes | consistent |
| PL_ONLY_FUTURE | 125 | 2027 quote, after the SAP run date 01.12.2026 | "expected next change" only |
| PL_ONLY_NO_REPLY | 5 | yellow rows (P12) | flag |
| PL_ONLY_UNKNOWN_VENDOR | 5 | supplier not in LFA1 (P11), all 2027 | **flag** |
| **PRICE_CONFLICT** | **2** | same vendor, item and date, different price | **flag** |
| **PL_ONLY_MISSING_IN_SAP** | **5** | price-list change on/before 01.12.2026 that SAP does not have | **flag** |
| SAP_ONLY | 0 | every SAP record has a price-list row | – |

The 7 conflicts (all affect 2026 reasons):

| Item | Supplier | Date | Price list | SAP | Likely cause | Effect on the answer |
|---|---|---|---|---|---|---|
| 100018 AIR FRYER BASKET | 100011 Dongguan Hengtai | 01.09.2026 | **2.64** USD, "Metal raw material cost increase" (`PriceList_100018…!prices!25`) | **2.46** | digits swapped in one of the two | SAP's 2.46 is what the cost uses (costed BOM reproduces exactly with 2.46). Remark kept, flagged `sap-price_conflict`. Affects 9 products |
| 100040 POLYBAG LDPE | 100005 Utama | 01.01.2026 | **82.41** /1000, "see email" (`…!PRICE LIST!14`) | **82.14** | digits swapped | as above; remark is a pointer → no reason recorded |
| 100040 POLYBAG LDPE | 100005 Utama | 01.07.2026 | 87.12, "Plastic raw material up" (`…!16`) | none (82.14 still valid) | not yet entered in SAP | the remark explains a price SAP does not use → must not be given as the reason for today's cost; flag |
| 100008 FAN BLADE 16IN | 100013 Guangzhou Pearl | 01.04.2026 (`01/04/2026`) | 0.8902, "tariff impact" (`…!Price History!16`) | none (0.83 until 30.06.2026) | not entered in SAP (or wrong date) | superseded by 01.07.2026 0.9684, which SAP has; flag |
| 100011 STEEL WIRE GUARD | 100017 Taipei Thermal | 01.01.2026 | 0.633, "Volume discount" (`…!PRICE LIST!13`) | none (0.65 until 31.08.2026) | not entered in SAP | superseded by 01.09.2026; flag |
| 100019 MESH FILTER | 100018 Ho Chi Minh | 01.01.2026 | 0.318, "Metal raw material cost increase" (`…!Sheet1!9`) | none (0.30 until 31.03.2026) | not entered in SAP | superseded by 01.04 / 01.09.2026; flag |
| 100032 CONNECTOR 6P | 100016 Texas Polymer | 01.01.2026 | 7.16, "Volume discount" (`…!prices!23`) | none (7.42 until 31.03.2026) | not entered in SAP | superseded by 01.04.2026 7.64; flag |

Rule for Phase 2: **SAP is the source of the cost; the price list is the source of the reason.** When the two
disagree, the cost uses SAP, the reason is still shown with its source and a visible warning, and the AI must
say that the price list and SAP disagree instead of choosing one.

## 5. Open questions (for the item manager; Phase 2 keeps the flags until answered)

1. 100018 Dongguan 01.09.2026: is the price 2.46 or 2.64? Same for 100040 Utama 01.01.2026 (82.14 or 82.41).
2. The 5 price-list changes missing in SAP: were they rejected, or not yet entered?
3. The 5 new 2027 suppliers (P11): will they get SAP vendor numbers, and do they replace a current supplier?
4. Item 100024 has a yellow 2027 row with a price (0.9108): stale or received?
