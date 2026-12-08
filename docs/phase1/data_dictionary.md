# Data dictionary (Phase 1, task 1.3)

One table per source, then the common target schemas that Phase 2 cleans into.
"Clean name" is the column name in the target schema. Readers: `src/pce/sap.py`,
`src/pce/pricelists.py`, `src/pce/oldbom.py`. File-level facts: [data_inventory.md](data_inventory.md).
Known problems and how they are handled: [data_issues.md](data_issues.md).

Conventions for every target table
- IDs are strings without SAP leading zeros (`000000000000200001` → `200001`, `0000100009` → `100009`).
- Money and rates are exact decimals (`decimal.Decimal`), never floats. Currency is always in its own column.
- Dates are ISO dates (`date`); SAP's `31.12.9999` is kept as `9999-12-31` plus `open_ended = true`.
- Every row keeps where it came from: `source_file` + `sheet` + `row` (Excel) or `source_line` (text files).

---

## 1. SAP exports (`EXPORT_DIR`)

### 1.1 `SAP_EXPORT_BOM.csv` → `bom_current`

`;`-separated list report, 214 data rows, 12 products, page header block repeated on 5 pages.

| Column | Meaning | Type / format | Example | Clean name |
|---|---|---|---|---|
| Product | Finished product (FERT) | 18-digit ID, leading zeros | `000000000000200001` | `product_id` (`200001`) |
| Product description | Product name | text, right-padded with spaces | `RICE COOKER 1.8L␣␣␣…` | `product_desc` |
| Item | BOM item number | 4 digits, text | `0010` | `item_no` |
| Component | Purchased item (ROH/VERP) | 18-digit ID | `000000000000100005` | `component_id` (`100005`) |
| Component description | Item name (same as MARA) | padded text | `SILICONE SEAL RING` | `component_desc` |
| Qty | Quantity per 1 product | European decimal, 3 dp | `12,000` | `qty` (12) |
| UoM | Unit of measure | `EA` or `G` | `EA` | `uom` |
| Valid from | BOM valid from | `dd.mm.yyyy` | `01.01.2024` | `valid_from` |
| footer `*` | `Components for <product>:` count per product | | `15` | (check only) |
| footer `**` | `Total lines` | | `214` | (check only) |

### 1.2 `SAP_EXPORT_COSTED_BOM.csv` → `costed_bom_current`

Same layout plus cost columns. Header line 2: `Costing date: 01.12.2026`.

| Column | Meaning | Type / format | Example | Clean name |
|---|---|---|---|---|
| Product … UoM | as in 1.1 | | | as in 1.1 |
| Unit cost | MYR per 1 unit of the component on the costing date | European decimal, 5 dp | `0,70012` | `unit_cost` |
| Value | Qty × unit cost | European decimal, 4 dp | `0,7001` | `value` |
| Crcy | Currency of unit cost and value | always `MYR` | `MYR` | `currency` |
| footer `*` | `Material cost <product>:` = sum of Value | 4 dp | `61,6005` | `material_cost` (per product, `costed_bom_totals`) |

### 1.3 `SAP_EXPORT_PRICE_CONDITIONS.csv` → `price_conditions`

Purchasing info record prices (condition type PB00), 506 rows, 19 vendors, 49 materials, 13 pages.

| Column | Meaning | Type / format | Example | Clean name |
|---|---|---|---|---|
| Vendor | SAP vendor | 10-digit ID | `0000100001` | `vendor_id` (`100001`) |
| Vendor name | LFA1 NAME1 | padded text | `MAJU TRADING SDN BHD` | `vendor_name` |
| Material | Purchased item | 18-digit ID | `000000000000100016` | `material_id` |
| Material description | MARA text | padded text | `NICKEL PLATED PLUG PIN` | `material_desc` |
| Net price | Price per `Per` units in `Crcy` | European decimal, **shown rounded to 2 dp** | `0,52` | `net_price` |
| Crcy | Quote currency (= vendor's LFA1 WAERS) | MYR/USD/EUR/CNY | `MYR` | `currency` |
| Per | Price unit | European integer, thousands `.` | `1.000` | `per` (1000) |
| UoM | Unit | `EA`/`G` | `EA` | `uom` |
| Valid from | First day the price applies | `dd.mm.yyyy` | `01.10.2025` | `valid_from` |
| Valid to | Last day; `31.12.9999` = open | `dd.mm.yyyy` | `31.12.9999` | `valid_to` + `open_ended` |
| Chg % | Change vs previous condition; **minus sign at the end** | European decimal | `3,45-` | `chg_pct` (−3.45) |

### 1.4 `SE16_MARA.txt` → `materials`

| Column | Meaning | Type | Example | Clean name |
|---|---|---|---|---|
| MATNR | Material | 18-digit ID | `000000000000100001` | `material_id` |
| MTART | Material type: ROH raw/purchased, VERP packaging, FERT finished | code | `ROH` | `material_type` |
| MATKL | Material group | code | `PLAS` | `material_group` |
| MAKTX | Description (the canonical name) | text | `PP HOUSING UPPER` | `description` |
| MEINS | Base unit | `EA`/`G` | `EA` | `base_uom` |
| ERSDA | Created on | `yyyymmdd` | `20240101` | `created_on` |

### 1.5 `SE16_LFA1.txt` → `vendors`

| Column | Meaning | Type | Example | Clean name |
|---|---|---|---|---|
| LIFNR | Vendor | 10-digit ID | `0000100009` | `vendor_id` |
| NAME1 | Legal name (canonical) | text | `ANGGUN PACKAGING SDN BHD` | `vendor_name` |
| LAND1 | Country | ISO-2 | `MY` | `country` |
| ORT01 | City | text | `SUBANG JAYA` | `city` |
| WAERS | Order currency | ISO | `MYR` | `order_currency` |
| (derived) | `Local` if country = MY else `Overseas` | | | `origin` |

### 1.6 `SE16_TCURR.txt` → `fx_rates`

| Column | Meaning | Type | Example | Clean name |
|---|---|---|---|---|
| KURST | Rate type (`M` = average) | code | `M` | `rate_type` |
| FCURR | From currency | ISO | `USD` | `from_currency` |
| TCURR | To currency | always `MYR` | `MYR` | `to_currency` |
| GDATU | Valid-from date, **inverted**: `99999999 − yyyymmdd` | 8 digits | `79759898` | `valid_from` (2024-01-01) |
| UKURS | MYR per `FFACT` units of FCURR | decimal (`.`) | `4.28` | `rate` |
| FFACT / TFACT | Ratio factors (all 1 here) | int | `1` | `from_factor`, `to_factor` |

A rate is valid from `valid_from` until the next `valid_from` of the same currency (no end date column).

---

## 2. Price lists (`COMPANY_DIR/price_lists/PriceList_<item>_<NAME>.xlsx`) → `price_list_entries`

49 files, one per purchased item, one sheet each, four layouts. Above the header: title, item code and
name (position differs per layout) and the legend `yellow = no reply yet from supplier`.

| Clean name | Layout A | Layout B | Layout C | Layout D | Meaning / type | Example |
|---|---|---|---|---|---|---|
| `material_id` | file name (+ `Material 100001`) | file name (+ `Part No:`) | file name (+ title) | file name (+ `Item Code`) | item, 6-digit text | `100001` |
| `supplier_raw` | Supplier | Supplier Name | Vendor | Supplier (**first row of block only**, merged) | name as written | `Ho Chi` |
| `vendor_id` | ← via `supplier_aliases.csv` | | | | LFA1 ID or empty (flagged) | `100018` |
| `effective_date` | Date | Eff. Date | Date | Effective | date; mixed formats | `01-Jan-27` → 2027-01-01 |
| `currency` | Cur | CCY | Curr | Cur | ISO | `CNY` |
| `price` | Price | Unit Price | After | New Price | price per `per`, full precision; sometimes text `CNY 3.74` | `0.5602` |
| `old_price` | – | – | Before | Old Price | previous price as written | `0.8273` |
| `per` | **none** | UOM Qty | **none** | Per | 1 / 100 / 1000, or `pc` (= 1); missing → take SAP `per` | `1000` |
| `origin` | – | Origin | – | Local/OS | `Local`/`Overseas` (`L`, `OS`, `… (FIXED)` = single fixed supplier) | `OS` → Overseas |
| `chg_raw` | – | chg % (fraction) | Chg (text `+4.5%`) | % (fraction) | informational only, recomputed | `+4.5%` |
| `remark_raw` | Why | Supplier remarks | Remarks | Reason (supplier) | supplier's reason as written | `Promop rice` |
| `received_raw` | – | Recv | – | Date rec'd | when the quote arrived (mixed formats) | `06-Nov-26` |
| `no_reply` | yellow fill `FFF2CC` on the row | | | | bool | true |
| `remark_blank` | remark empty or `-` | | | | bool | |
| `source_file`, `sheet`, `row` | where the row is | | | | traceability | `PriceList_100001_PP_HOUSING_UPPER.xlsx`, `Price History`, 7 |
| `layout`, `issues` | layout code and row-level parse flags | | | | | `D`, `per-written-as-pc` |

Row order: A newest first; B and C oldest first (B grouped by `--- yyyy ---` separator rows, C numbered);
D grouped by supplier block, oldest first within a block. Order carries no meaning after cleaning.

---

## 3. Old product BOMs (`COMPANY_DIR/Old Product Bom/OldBOM_FY2025_<product>_<NAME>.xlsx`)

12 files, frozen FY2025 costing (costing date 31.12.2025), 3 sheets.

### 3.1 Sheet `Costing FY2025` → `old_bom_lines` (item rows) and `old_bom_supplier_prices` (every row with a supplier)

Header rows 6 (groups) and 7 (columns). Title block: C2 product, F2 name, G3 costing date. Category headings
(`PLASTIC PARTS` …) and `Sub-total …` rows between items; totals block at the bottom.

| Column | Meaning | Type | Example | Clean name |
|---|---|---|---|---|
| A Item | BOM item no.; empty on extra-supplier rows (often merged) | text | `0010` | `item_no` |
| B Part No | Material | text | `100005` | `material_id` |
| C Part Description | Name, **often abbreviated** (`ALU HEAT PLATE`) | text | | `description` (never a join key) |
| D Qty | Qty per product | number | `12` | `qty` |
| E UoM | | | `EA` | `uom` |
| F Supplier | Supplier name as written (variants) | text | `Perkasa Industries` | `supplier_raw` → `vendor_id` |
| G Origin | Local / Overseas | text | `Overseas` | `origin` |
| H Cur | Quote currency | ISO | `EUR` | `currency` |
| I Price | Supplier price valid on the costing date, per `Per` | number | `0.1117` | `price` |
| J Per | Price unit | 1/100/1000 | `1000` | `per` |
| K MYR / unit | Price / Per × FX, 5 dp | number | `0.55291` | `myr_per_unit` |
| L Unit Cost (avg) | Simple average of K over the item's suppliers, 5 dp (item row only) | number | `0.60211` | `unit_cost` |
| M Ext. Cost | Qty × unit cost, 4 dp (item row only) | number | `0.6021` | `ext_cost` |
| N % of Matl | Ext / total material | fraction | `0.0104` | `pct_of_material` |
| (row) | category heading above the item | text | `Plastic Parts` | `category` |
| totals | TOTAL MATERIAL COST, labour 8 %, overhead 12 %, TOTAL PRODUCT COST | number | `58.0214` | `old_bom_totals` |

### 3.2 Sheet `FX Rates` → part of `fx_rates` (`source = 'FY2025 sheet'`)

| Column | Meaning | Example |
|---|---|---|
| Currency | ISO | `USD` |
| MYR per 1 unit | rate used in the costing | `4.2` |
| Valid from | date the rate is from | 2025-10-01 (= TCURR) |

### 3.3 Sheet `Summary`

Category, number of parts, material cost, % of material. Redundant (check only).

---

## 4. Common target schemas (Phase 2 output)

| Table | Grain (unique key) | Columns |
|---|---|---|
| `materials` | `material_id` | material_type, material_group, description, base_uom, created_on, source_line |
| `vendors` | `vendor_id` | vendor_name, country, city, order_currency, origin, source_line |
| `supplier_aliases` | `alias` | vendor_id (empty = flagged), method, score, reviewed ([supplier_aliases.csv](supplier_aliases.csv)) |
| `fx_rates` | `from_currency, valid_from, source` | to_currency (MYR), rate, from_factor, to_factor, source (`TCURR` / `FY2025 sheet`), source ref |
| `bom_current` | `product_id, item_no` | product_desc, component_id, component_desc, qty, uom, valid_from, source_line |
| `costed_bom_current` | `product_id, item_no` | component_id, qty, uom, unit_cost, value, currency, costing_date, source_line; + `costed_bom_totals(product_id, material_cost)` |
| `price_conditions` | `vendor_id, material_id, valid_from` | net_price (2 dp as exported), currency, per, uom, valid_to, open_ended, chg_pct, source_line |
| `price_list_entries` | `source_file, row` | material_id, supplier_raw, vendor_id, effective_date, date_raw, date_ambiguous, currency, price, price_raw, per, per_source (`price list`/`SAP`), origin, old_price, remark_raw, remark_blank, **no_reply**, received_raw, layout, **source_file, sheet, row**, issues |
| `old_bom_lines` | `product_id, item_no` | material_id, description, category, qty, uom, unit_cost, ext_cost, pct_of_material, n_suppliers, costing_date, source_file, sheet, row |
| `old_bom_supplier_prices` | `product_id, item_no, supplier row` | material_id, supplier_raw, vendor_id, origin, currency, price, per, myr_per_unit, source_file, sheet, row |
| `old_bom_totals` | `product_id` | material, labour, overhead, product, costing_date, FX used |

Derived tables (defined in [comparison_spec.md](comparison_spec.md) and [reason_rules.md](reason_rules.md)):
`item_changes`, `vendor_changes`, `reasons`.
