# What counts as "the reason" (Phase 1, task 1.9)

Code: `src/pce/reasons.py`. Every price-list row classified: [reasons_all.csv](reasons_all.csv)
(column `role` = `reason` / `next-change` / `history`, `reason_text`, `flags`, `ref`).

## Rules

| # | Rule |
|---|---|
| R1 | Reasons come **only from price-list rows effective in 2026** (01.01.2026 – 31.12.2026). The old BOM is costed on 31.12.2025, so every 2026 row is a change since then. 2024/2025 rows are history only. |
| R2 | An item with several suppliers gets **each supplier's remarks separately** (never merged into one sentence). A supplier with several 2026 rows (e.g. Jan, Apr, Sep) gets all of them in date order: the change since FY2025 is the sum of those steps. |
| R3 | Blank, `-`, `- ?` or **yellow (no reply)** → **"no reason recorded"**. A pointer that is not a reason (`see email`, `TBC`, `Supplier to revert`, `Chasing, no reply yet`) → also "no reason recorded", flagged `pointer-not-reason`. |
| R4 | **2027 rows are only "expected next change"**, never the reason (the SAP cost of 01.12.2026 does not include them). Yellow 2027 rows: "no reply yet". |
| R5 | A remark is quoted **as written** (typos, case and Malay kept) and is never rewritten as fact. Flags tell the reader how far to trust it (below). |
| R6 | Every reason carries **file, sheet and row** (`PriceList_100009_INNER_POT_STAINLESS_304.xlsx!PRICE LIST!23`). |
| R7 | The reason belongs to a **supplier × item**, and the supplier's **share of the change** (comparison_spec.md) says how much it explains. FX effect is explained by the exchange rate, not by a remark. |
| R8 | **SAP is the source of the cost, the price list is the source of the reason.** A remark on a price that SAP does not have (or has differently) is shown with a warning and is not presented as the cause of today's SAP cost. |
| R9 | If a supplier's price changed but it has no 2026 row at all, say "no 2026 price-list entry" (did not occur in this data). If an item was added or removed, the reason is "item added/removed in the BOM", not a remark. |

## Flags on a reason

| Flag | Meaning | How the AI must treat it | 2026 rows |
|---|---|---|---|
| `blank` / `dash` / `no-reply-yellow` | nothing recorded | say "no reason recorded" | 21 / 10 / 0 |
| `pointer-not-reason:<text>` | remark points elsewhere | "no reason recorded (remark says 'see email')" | 1 |
| `uncertain-?` | item manager was not sure | quote it, say it is unconfirmed | 11 |
| `remark-says-up-price-went-down` (or similar) | remark contradicts the price move | quote it, point out the contradiction | 4 |
| `sap-price_conflict` | same date, price list ≠ SAP | warn: the two systems disagree | 2 |
| `sap-pl_only_missing_in_sap` | change recorded in the price list, not in SAP | warn: SAP has not applied this price | 5 |
| `supplier-unknown-to-SAP` | supplier not in LFA1 | warn (only 2027 rows here) | 0 |
| `date-ambiguous` | `dd/mm` vs `mm/dd` | dd/mm is used; SAP confirms 34 of 35 | 10 |

192 price-list rows are effective in 2026; **32 of them are "no reason recorded"** (31 blank/dash + 1 pointer).

Remark direction is detected with a small keyword list (`up`, `increase`, `surge`, `hike`, … vs `down`,
`discount`, `promo`, `reduced`, … vs `no change`, `unchanged`, `hold price`). Vague remarks (`Annual price review`,
`Currency fluctuation`) have no direction and are not flagged.

## Examples (product 200001)

| Item / supplier | 2026 rows | Result |
|---|---|---|
| 100009 Inner pot / Ningbo Sunrise (CNY) | 01.01 `No change ?`, 01.04 `New import tariff / duty`, 01.09 `Aluminium price increase` | three reasons in order; first is uncertain; share +0.2977 = own price +0.2707 + FX +0.0270 |
| 100009 Inner pot / Guangzhou Pearl (USD) | 01.01 `supplier said cost up` (price 2.72 → 2.61), 01.04 `Duty up, shared 50/50`, 01.09 `Aluminium price increase` | first remark contradicts the move → flagged |
| 100012 Copper heating coil / all 3 suppliers | 01.01 blank, blank, blank | **no reason recorded** for a −0.6018 decrease |
| 100014 Non-stick pan / Texas Polymer (USD) | 01.01 `unchanged` (2.05 → 2.05) | the +0.0547 share is all FX |
| 100018 Air fryer basket / Dongguan Hengtai | 01.09 `Metal raw material cost increase` at 2.64; SAP has 2.46 | reason shown with a `sap-price_conflict` warning |
| 100005 Seal ring / Anggun (2027) | 01.01.2027 `Labour cost increase - min wage` | "expected next change", not a reason |
