# Phase 2 notes (for the Phase 4 write-up)

## Architecture and data flow

```
exports/ (6 SAP files) ─┐                                   read only, never written
company_files/ ─────────┤
  price_lists/ (49)     │  [1] ingest   src/pce/ingest      one reader per source, keeps file/sheet/row
  Old Product Bom/ (12) ┘  [2] clean    src/pce/clean       IDs, EU decimals, dates, suppliers → LFA1, issues
                           [3] model    src/pce/model       linked tables, SQLite cache in %APPDATA%
                           [4] compare  costing.py compare.py   costing rule, contribution per item (code)
                           [5] reasons  reasons.py service.py   2026 remarks per supplier, S-ids, warnings (code)
                           [6] explain  explain/            only this step calls the AI (group + wrap)
                           [7] validate explain/validate.py every quote/source/item/number checked
                           [8] web UI   web/                127.0.0.1 only
```

## Results on the full data

- All 67 files parse; row counts equal the Phase 1 inventory (704 price-list rows, 214 BOM lines, 557 old supplier rows, 506 conditions).
- All 12 products: contributions add up exactly; our recalculated cost equals SAP's costed BOM on 214/214 lines.
- 200001: 58.0214 → 61.6005 = +3.5791, equal to the Phase 1 hand calculation (test `test_200001_equals_phase1_hand_calculation`).
- SAP vs price list: 504 match, 125 future, 58 same price, 5 no reply, 5 unknown supplier, 2 conflicts, 5 not in SAP (as Phase 1).

## Decisions that differ from the plan (and why)

| Plan | Built | Why |
|---|---|---|
| openpyxl `data_only=True` | `data_only=False` | a formula cell then shows as a formula and is kept as text and flagged, instead of silently taking Excel's cached result. Nothing is ever calculated or run. |
| HTMX | ~100 lines of plain JS | no CDN (strict CSP, works offline), nothing extra to package |
| upload files into the app | "Check a file" page | the data folders stay read-only; the page checks type (.csv/.txt/.xlsx), size (5 MB) and parses the file in a temp folder |
| reasons = rows effective in 2026 | rows after the old costing date and up to the costing date, **excluding** price-list prices SAP does not have yet | such a remark belongs to a price that is not in today's cost; it is shown as "likely next change" (e.g. Utama 87.12 'Plastic raw material up' on 100040) |
| — | exchange-rate box | a supplier who kept its price still moves the MYR cost; this is calculated and shown separately, never presented as a remark |
| `prompts/explain_v1.md` at the root | `src/pce/explain/prompts/explain_v1.md` | it ships inside the installer; still under version control |

## When not to trust the answer

- A remark is what the item manager typed; it may be wrong, a pointer ('see email') or uncertain ('?'). The tool quotes it, it does not verify it.
- Dates written like 01/04/2026 are read day/month and flagged; if the sheet meant month/day the reason may belong to a different period.
- An item can have a usable remark from one supplier while another supplier's price moved without one ("no reason recorded for X" warning).
- Supplier names not in SAP (5 spellings) are shown but never costed; a wrong alias match would attach the wrong remarks (aliases were reviewed in Phase 1).
- The AI's theme grouping and summary wording are not checked for judgement, only for facts (quotes, sources, items, numbers, direction).

## Risks

- New price-list layouts or SAP report columns stop a file being read (it becomes an error issue, others continue).
- Model prices and availability change; prices live in `llm.py` / `LLM_PRICE_IN/OUT`.
- The key is stored in plain text in the user's settings.json (owner-only file permissions on macOS/Linux; Windows user profile).

## Still needs you

- A real API key: run `eval/run_eval.py`, fill in `submission/evaluation.md` and replace the token estimates in `submission/cost_estimate.md` with the log averages.
- Verify the model prices on the pricing page (sources disagreed for gpt-6-luna).
- Push to GitHub, tag `v1.0.0`, check the release run is green, install on a clean Windows 11 VM with the sample data.
- Time the manual process vs the tool for the time-saved table (README).
