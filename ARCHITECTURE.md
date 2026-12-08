# From an export to an explanation

![Data flow](docs/architecture.png)

| Stage | Implementation | Result |
|---|---|---|
| Read legacy files | `src/pce/ingest/` | SAP CSV reports and SE16 tables give cost, quantities, supplier prices and exchange rates. Company Excel price lists supply dated remarks. Old Product Bom sheets give the historical baseline. All inputs are read-only. |
| Clean and link | `src/pce/clean/`, `model/build.py` | Parse dates and money, match reviewed supplier aliases, retain sheet and row, flag conflicting and unmatched records. |
| Cache | `src/pce/model/store.py` | Rebuild the local SQLite cache when source files change. |
| Compare | `costing.py`, `compare.py`, `reasons.py`, `service.py` under `src/pce/` | Compute line contributions in code and join dated remarks. Future quotations stay separate. |
| Explain | `src/pce/explain/payload.py`, `pipeline.py`, `validate.py` | Send relevant facts and delimited supplier text to the configured AI service. Validate quotes and source IDs, retain unexplained changes, use the deterministic fallback on failure. |
| Inspect | `src/pce/web/app.py` | The local browser shows the answer and source details, including original wording. Loopback binding, host checks and CSRF tokens restrict access. |

**Source layout.** Python starts FastAPI via `python -m pce`. The developer supplies folders and a key through environment settings or the setup page. Source assets and prompts live under `src/pce/`.

**Installed layout.** Inno Setup installs a PyInstaller bundle, templates, prompt, reviewed aliases and the three-product sample under the user's Programs directory. The executable starts the same loopback server. `config.py` reads per-user settings from `%APPDATA%\PriceChangeExplainer\settings.json`. The cache lives beside it under `cache/`. The browser receives a masked key. Protect access to the Windows account and its settings file.
