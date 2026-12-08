# Price Change Explainer

Procurement can answer a distributor's price question from the SAP exports and the Excel workbooks the item manager already maintains. Every reason in the explanation is quoted from a supplier remark and traced to its source file, sheet, and row.

Capstone 1, Scenario 1 · by **Salahuddin Burhan** · MIT licence · Python 3.11+ · FastAPI · SQLite

## Which scenario fits you?

This is **Scenario 1**: the company does not change how it works. Suppliers keep emailing prices and the item manager keeps the Excel price lists, and this tool finds the reasons behind a price change.
If your company is **ready to adopt a new supplier price submission system**, go to [Price change explainer extended](https://github.com/salahuddinburhan/price-change-explainer-extended) (Scenario 2).

## Problem

When a finished product's material cost rises, distributors ask procurement why. Today an analyst must download the new BOM from SAP, compare it by hand against last year's `Old Product Bom` Excel sheets, identify which of the 15–20 items changed, and open each item's Excel price list to read dated 2026 supplier remarks—taking roughly 105 minutes per product. This tool automates the cleaning, comparison, and source-traced explanation so procurement gets a verified answer in minutes.

## What it does

- **Built and working:** Read-only ingestion of SAP CSV/SE16 exports, Excel price lists (layouts A–D), and `Old Product Bom` sheets; supplier alias matching; exact decimal BOM re-costing and old-vs-new comparison; 2026 remark filtering (keeping 2027 quotes separate); optional OpenAI explanation with deterministic fallback and strict quote/source citation verification; local FastAPI web UI with first-run setup pop-up and Windows installer build.
- **Designed only:** Multi-user server deployment, supplier login/approval workflow, and live SAP write-back (covered in Scenario 2).

## Install and use

On Windows, download the setup executable from [Releases](https://github.com/salahuddinburhan/price-change-explainer/releases), run it and open Price Change Explainer. In the first-run window, test your own key or continue without AI. Choose **Use sample data** or select the SAP exports and company spreadsheets. Save, select a product and open its explanation. The settings page lets you change folders or replace a key.

![First-run settings](docs/setup.png)

## Run from source

With Python 3.11+ on macOS or Linux, run the following from the repository root. The first-run page accepts the sample folders. To configure a developer copy ahead of time, copy `.env.example` to `.env` and set the paths and your own key there.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
PYTHONPATH=src .venv/bin/python -m pce
```

On Windows PowerShell, use `py -m venv .venv`, then `.venv\Scripts\pip install -r requirements-dev.txt`, set `$env:PYTHONPATH="src"` and run `.venv\Scripts\python -m pce`. The app opens its local address in the browser. See [DEVELOPING.md](DEVELOPING.md) for tests, samples and installer builds.

**Sample data:** `sample_data/` contains 3 fictional products (`200005 BLENDER 1.5L`, `200009 TOASTER 2-SLICE`, `200012 SLOW COOKER 3.5L`). Ask about **200009 TOASTER 2-SLICE** first.

## Example

Question: *"Why did 200009 TOASTER 2-SLICE cost more than last year?"* (on `sample_data/`):

- **Summary:** The material cost of `200009 TOASTER 2-SLICE` rose from **RM 45.9105** to **RM 47.5909**, a change of **RM +1.6804 (+3.66%)**. Biggest drivers: `ALUMINIUM DIECAST BASE` (+0.8732), `ALUMINIUM HEAT PLATE` (+0.7284), `COPPER HEATING COIL 1500W` (-0.6018); 2 changed items have `no reason recorded`.
- **Sample cited reasons:**
  - `100010` · PERKASA INDUSTRIES SDN BHD: `"Metal raw material cost increase"` — `PriceList_100010_ALUMINIUM_DIECAST_BASE.xlsx`, sheet `PRICE LIST`, row `27`
  - `100010` · HAMBURG PRAEZISION MOTOREN GMBH: `"alu ingot cost up"` (row `20`) and `"Aluminium price increase"` (row `25`) — `PriceList_100010_ALUMINIUM_DIECAST_BASE.xlsx`, sheet `PRICE LIST`

## Live demonstration

1. Select the sample folders and open product **200009**. Explain how the import matches supplier aliases and keeps workbook row references. Show the issues page.
2. Ask why the product changed. Open one cited source, compare its wording with the quote, and show the old and new BOM contributions.
3. Open item **100048 THERMAL PASTE**. “price up” records the direction. The cause reads “no reason recorded”. Show how `reasons.py` separates the source text from the eligibility check used by the fallback and validator.

The recorded video was intentionally skipped.

## Architecture

![Architecture](docs/architecture.png)

The importer, comparison, optional AI call and local source viewer are implemented. See [architecture and both runtime layouts](ARCHITECTURE.md).

## Time saved

One run for product 200009 on the full 12-product course dataset, using Python's monotonic performance counter. The timer covered import, comparison and fallback generation separately. Before-times are planning estimates.

| Step | Before (minutes, estimate) | After (minutes) |
|---|---:|---:|
| Gather files and import | 15 | 0.01085 machine time, folders already available |
| Compare and locate reasons | 70 | 0.00165 machine time |
| Assemble answer | 15 | 0.000002 machine time |
| Check sources and prepare reply | 5 | 5 estimated |
| **Total** | **105 estimated** | **5.013 estimated, including measured computation** |

Estimated saving is about 100 minutes (95%). To measure human savings, start when the analyst receives the question and stop when the checked reply is ready. Include opening the app, selecting the product, reading the warnings and verifying the cited rows. Measured live median AI latency on the 12-question evaluation is **28.5 s** (`gpt-6-luna`) and **29.4 s** (`gpt-5.6-luna`).

## Evaluation and cost

The [held-out evaluation](submission/evaluation.md) covers blank remarks, conflicting evidence and injection across 12 questions (`gpt-6-luna` passed **12/12**, `gpt-5.6-luna` passed **11/12**, **0** made-up reasons shown). [Cost estimate](submission/cost_estimate.md) is checked against [`logs/runs.jsonl`](logs/runs.jsonl): **$0.00296/question** ($0.12/month at 40 questions) with `gpt-6-luna`.

## Security and limits

The app accepts selected spreadsheet formats, checks upload sizes, and reads formula cells as data. The key stays in local settings. Only relevant facts enter the prompt. The checker verifies citations against the source. Procurement must investigate unmatched suppliers, conflicting prices and missing remarks before attributing a change. A verified quote establishes what the supplier said, not whether the claim is true.

## Improvement plan

Pilot a required cause and reference field in the existing price-list template for one purchasing cycle. The item manager could spend half a day preparing examples and reviewing the first batch. Track how many changed lines still have missing reasons before asking every supplier to adopt the template. Allocate another day for procurement to review ambiguous supplier matches. The primary cost is staff time. Supplier participation and consistent item identifiers determine whether the pilot scales.

## AI assistance and licence

Codex assisted with implementation, regression checks and documentation. The source is available under the [MIT licence](LICENSE).
