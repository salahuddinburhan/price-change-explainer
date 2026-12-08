# Cost estimate (task 2.11)

## Prices used

| Model | Input USD / 1M tokens | Output USD / 1M tokens | Source, date read |
|---|---|---|---|
| gpt-6-luna | 0.10 | 0.50 | https://developers.openai.com/api/docs/pricing, read 2026-12-09 |
| gpt-5.6-luna | 0.20 | 1.20 | same page, read 2026-12-09 (after the 30 July 2026 Luna price cut) |

Standard short-context rates checked on 2026-12-09 against the official [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) and [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna) model cards. Run date: **2026-12-09**, 12 questions per model in [`logs/runs.jsonl`](../logs/runs.jsonl) and [`eval/results/table.md`](../eval/results/table.md).

## Tokens per question (measured from `logs/runs.jsonl`)

One question = one product = one AI call (plus up to 2 retries on failure).

- **Input (measured average):** **8,615 tokens** per question (system prompt + compact JSON of changed items, suppliers, and 2026 remarks; no files, paths, or contact details).
- **Output (measured average):** **4,202 tokens** for `gpt-6-luna` and **2,889 tokens** for `gpt-5.6-luna` (structured JSON with summary, themes, all item quotes, warnings, and unexplained items).

| | gpt-6-luna | gpt-5.6-luna |
|---|---|---|
| input 8,615 tokens | $0.00086 | $0.00172 |
| output 4,202 / 2,889 tokens | $0.00210 | $0.00347 |
| **per question (measured avg)** | **$0.00296** | **$0.00519** |
| worst case (3 attempts) | $0.00888 | $0.01557 |

## Per month

Volume: **40 questions a month.** Reason: 12 products, each asked about after the yearly costing and again
when distributors or customers query a price (a few times a year each), plus re-runs → roughly 2 a working day.

| | gpt-6-luna | gpt-5.6-luna |
|---|---|---|
| 40 questions | **$0.12** | **$0.21** |
| 400 questions (10× safety) | $1.18 | $2.08 |

The cost is negligible next to staff time. A repeated question for the same product and data is answered from
the in-app cache and costs nothing; "Generate again" makes a new call.

## Check against the run log

Measured averages in `eval/results/gpt-6-luna.json` and `eval/results/gpt-5.6-luna.json` (`tokens_in_avg: 8615`, `tokens_out_avg: 4202` / `2889`, `cost_usd_per_answer: 0.00296` / `0.00519`) are higher than the initial pre-run estimate ($0.0015 / $0.0033 per question) by ~57–97%. Reason for the gap: the pre-run estimate assumed 1,500 output tokens, whereas the structured JSON output with 20–40 exact quotes, themes, and unexplained-item entries averaged 2,889–4,202 output tokens across the 12 evaluation questions, and input averaged 8,615 tokens vs. 7,500 estimated.
