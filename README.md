# Price Change Explainer

Salahuddin Burhan · Capstone 1, Scenario 1 · MIT

Procurement can answer a distributor's price question from the SAP exports and the Excel workbooks the item manager already maintains. Use this version while suppliers send prices by email. Companies ready for supplier sign-in and approval can use [Scenario 2](https://github.com/salahuddinburhan/price-change-explainer-extended).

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

Estimated saving is about 100 minutes (95%). To measure human savings, start when the analyst receives the question and stop when the checked reply is ready. Include opening the app, selecting the product, reading the warnings and verifying the cited rows. Live provider latency is pending.

## Evaluation and cost

The [held-out evaluation](submission/evaluation.md) covers blank remarks, conflicting evidence and injection. [Cost assumptions](submission/cost_estimate.md) give per-question and monthly estimates. Paid model scores and provider-reported token counts are pending.

## Security and limits

The app accepts selected spreadsheet formats, checks upload sizes, and reads formula cells as data. The key stays in local settings. Only relevant facts enter the prompt. The checker verifies citations against the source. Procurement must investigate unmatched suppliers, conflicting prices and missing remarks before attributing a change. A verified quote establishes what the supplier said, not whether the claim is true.

## Improvement plan

Pilot a required cause and reference field in the existing price-list template for one purchasing cycle. The item manager could spend half a day preparing examples and reviewing the first batch. Track how many changed lines still have missing reasons before asking every supplier to adopt the template. Allocate another day for procurement to review ambiguous supplier matches. The primary cost is staff time. Supplier participation and consistent item identifiers determine whether the pilot scales.

## AI assistance and licence

Codex assisted with implementation, regression checks and documentation. The source is available under the [MIT licence](LICENSE).
