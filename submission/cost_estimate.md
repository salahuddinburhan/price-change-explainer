# Cost estimate (task 2.11)

## Prices used

| Model | Input USD / 1M tokens | Output USD / 1M tokens | Source, date read |
|---|---|---|---|
| gpt-6-luna | 0.10 | 0.50 | https://developers.openai.com/api/docs/pricing, read 2026-12-09 |
| gpt-5.6-luna | 0.20 | 1.20 | same page, read 2026-12-09 (after the 30 July 2026 Luna price cut) |

Standard short-context rates checked on 2026-12-09 against the official [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) and [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna) model cards. Token volumes below are estimates pending a paid run.

## Tokens per question

One question = one product = one AI call (plus up to 2 retries on failure).

- **Input (estimated, to be replaced from the log):** system prompt + the product's facts as compact JSON:
  26,000–34,000 characters for the 12 products, about **6,500–8,400 tokens** (characters ÷ 4).
  Only the changed items, their suppliers and their 2026 remarks are sent; no files, paths or contact details.
- **Output (estimated):** summary, themes and about 20–40 short quotes: about **1,500 tokens**.

| | gpt-6-luna | gpt-5.6-luna |
|---|---|---|
| input 7,500 tokens | $0.00075 | $0.00150 |
| output 1,500 tokens | $0.00075 | $0.00180 |
| **per question** | **$0.0015** | **$0.0033** |
| worst case (3 attempts) | $0.0045 | $0.0099 |

## Per month

Volume: **40 questions a month.** Reason: 12 products, each asked about after the yearly costing and again
when distributors or customers query a price (a few times a year each), plus re-runs → roughly 2 a working day.

| | gpt-6-luna | gpt-5.6-luna |
|---|---|---|
| 40 questions | **$0.06** | **$0.13** |
| 400 questions (10× safety) | $0.60 | $1.32 |

The cost is negligible next to staff time. A repeated question for the same product and data is answered from
the in-app cache and costs nothing; "Generate again" makes a new call.

## Check against the run log (to do after the real runs)

Every call writes `input_tokens`, `output_tokens` and `cost_usd` to `logs/runs.jsonl`. After
`python eval/run_eval.py`, replace the estimates above with the averages from `eval/results/<model>.json`
(`tokens_in_avg`, `tokens_out_avg`, `cost_usd_per_answer`) and state the difference from this estimate.
