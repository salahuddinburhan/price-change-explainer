# Developing Price Change Explainer

## Run it from a clone

Python 3.11 or newer.

```
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt        # Windows: .venv\Scripts\pip ...
cp .env.example .env                                  # fill in LLM_API_KEY, EXPORT_DIR, COMPANY_DIR
PYTHONPATH=src .venv/bin/python -m pce                # opens http://127.0.0.1:<free port>/
```

Without `.env` the first-run pop-up asks for the key and the folders (or **Use sample data**).
Options: `--port 8765`, `--no-browser`, `--no-window`.

Settings order: environment variables (and `.env`, developers only) win over
`settings.json` in `%APPDATA%\PriceChangeExplainer` (macOS: `~/Library/Application Support/PriceChangeExplainer`).
That folder also holds the SQLite cache (`cache/cache.sqlite`, rebuilt when any source file changes).

## Test

```
.venv/bin/python -m pytest -q                         # fake LLM + sample_data: no key, no cost
REAL_EXPORT_DIR=... REAL_COMPANY_DIR=... .venv/bin/python -m pytest -q   # adds the 200001 = +3.5791 check
```

## Evaluate and cost

```
.venv/bin/python eval/run_eval.py --fake              # check the harness, no key
.venv/bin/python eval/run_eval.py                     # gpt-6-luna + gpt-5.6-luna + no-AI baseline (needs key + full data)
```
Results: `eval/results/`. Every AI call: `logs/runs.jsonl`. Write-ups: `submission/`.

## Rebuild the sample data

```
.venv/bin/python sample_data/make_sample.py --exports <exports> --company <company_files>
```
Products 200005, 200009, 200012 only; never the evaluation products 200003, 200008, 200011.

## Build the Windows installer

Done by `.github/workflows/release.yml` on a `windows-latest` runner when a `v*` tag is pushed:

```
git tag v1.0.0 && git push origin v1.0.0
```
Locally (Windows): `pyinstaller installer/pce.spec --noconfirm`, then
`iscc /DAppVersion=1.0.0 installer\PriceChangeExplainer.iss` → `dist\PriceChangeExplainer-Setup-1.0.0.exe`.
`python installer/scan_secrets.py dist` must say `clean`.

## Code map

| Folder | What |
|---|---|
| `src/pce/ingest/` | one reader per source: SAP CSV reports, SE16 tables, price lists (layouts A–D), old BOMs |
| `src/pce/clean/` | numbers, dates, IDs, supplier matching, remarks, the issues log |
| `src/pce/model/` | `build.py` links everything into tables; `store.py` SQLite cache |
| `src/pce/costing.py`, `compare.py`, `reasons.py`, `service.py` | the costing rule, old vs new BOM, which remarks count, one product end to end |
| `src/pce/explain/` | prompt (`prompts/explain_v1.md`), AI call + log, checker, no-AI fallback |
| `src/pce/web/` | FastAPI pages and the first-run pop-up |
| `scripts/phase1/` | the Phase 1 investigation scripts that produced `docs/phase1/` (archived library in `p1lib/`) |
