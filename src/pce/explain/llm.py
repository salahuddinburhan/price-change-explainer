"""The only module that talks to the AI: model switch, timeout, retries, logging.

- the model comes from settings (LLM_MODEL), so switching needs no code change
- 30 s timeout per attempt and 2 retries; after that the caller falls back to no-AI
- every call is appended to logs/runs.jsonl: time, model, prompt version, tokens, latency,
  cost, outcome and the validation result. Never the key, never the remark texts.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Protocol

from .schema import LlmAnswer, response_format

PROMPT_VERSION = "explain_v1"

# USD per 1 million tokens (input, output). Fill in from the provider's published price
# page (see submission/cost_estimate.md); LLM_PRICE_IN / LLM_PRICE_OUT override them.
# Read 2026-12-06 from https://developers.openai.com/api/docs/pricing (standard tier).
# Sources disagreed for gpt-6-luna (one table showed 0.05 / 0.25): re-check before submitting.
PRICES_PER_MTOK: dict[str, tuple[float | None, float | None]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.6-luna": (0.20, 1.20),
}


class LlmError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # auth | timeout | connection | bad_output | model | other


@dataclass
class LlmResult:
    answer: LlmAnswer
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    attempts: int


class ChatClient(Protocol):
    """What we need from a client. The real one wraps OpenAI; tests pass a fake."""

    def complete(self, model: str, system: str, user: str, timeout: float) -> tuple[str, int | None, int | None]:
        ...


def load_prompt(version: str = PROMPT_VERSION) -> tuple[str, str]:
    text = resources.files("pce.explain").joinpath(f"prompts/{version}.md").read_text(encoding="utf-8")
    system = text.split("## system", 1)[1].split("## user", 1)[0].strip()
    user = text.split("## user", 1)[1].strip()
    return system, user


def cost_usd(model: str, tin: int | None, tout: int | None) -> float | None:
    pin, pout = PRICES_PER_MTOK.get(model, (None, None))
    pin, pout = _env_price("LLM_PRICE_IN", pin), _env_price("LLM_PRICE_OUT", pout)
    if pin is None or pout is None or tin is None or tout is None:
        return None
    return round(tin / 1e6 * pin + tout / 1e6 * pout, 6)


def _env_price(var: str, default: float | None) -> float | None:
    try:
        v = float(os.getenv(var) or 0)
    except ValueError:
        v = 0
    return v if v > 0 else default


class OpenAIChat:
    def __init__(self, api_key: str, base_url: str = ""):
        from openai import OpenAI
        self._client = OpenAI(api_key=api_key, base_url=base_url or None, max_retries=0)

    def complete(self, model, system, user, timeout):
        import openai
        try:
            r = self._client.chat.completions.create(
                model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format=response_format(), timeout=timeout)
        except openai.AuthenticationError as e:
            raise LlmError("auth", "The API key was rejected.") from e
        except openai.PermissionDeniedError as e:
            raise LlmError("auth", "The API key is not allowed to use this model.") from e
        except openai.NotFoundError as e:
            raise LlmError("model", f"Model '{model}' was not found for this key.") from e
        except openai.APITimeoutError as e:
            raise LlmError("timeout", f"No answer within {timeout:.0f} s.") from e
        except openai.APIConnectionError as e:
            raise LlmError("connection", "Could not reach the AI service (check the internet connection).") from e
        except openai.RateLimitError as e:
            raise LlmError("rate", "The AI service is busy or the quota is used up.") from e
        except openai.APIError as e:
            raise LlmError("other", f"The AI service returned an error ({type(e).__name__}).") from e
        u = getattr(r, "usage", None)
        return (r.choices[0].message.content or "", getattr(u, "prompt_tokens", None),
                getattr(u, "completion_tokens", None))

    def test_key(self, model: str, timeout: float = 15) -> tuple[bool, str]:
        import openai
        try:
            self._client.models.retrieve(model, timeout=timeout)
            return True, f"Key works and model '{model}' is available."
        except openai.AuthenticationError:
            return False, "The API key was rejected. Check it and try again."
        except openai.NotFoundError:
            return False, f"The key works, but model '{model}' is not available to it. Choose the other model."
        except openai.PermissionDeniedError:
            return False, f"The key is not allowed to use '{model}'."
        except openai.APITimeoutError:
            return False, "The AI service did not answer in time. Try again."
        except openai.APIConnectionError:
            return False, "Could not reach the AI service. Check the internet connection."
        except openai.APIError as e:
            return False, f"The AI service returned an error ({type(e).__name__})."


RETRYABLE = {"timeout", "connection", "rate", "other", "bad_output"}


def call(client: ChatClient, model: str, system: str, user: str, timeout: float, retries: int) -> LlmResult:
    """1 + `retries` attempts. Auth and model errors are not retried."""
    last: LlmError | None = None
    t0 = time.monotonic()
    for attempt in range(1, retries + 2):
        try:
            text, tin, tout = client.complete(model, system, user, timeout)
            try:
                ans = LlmAnswer.model_validate_json(text)
            except ValueError as e:
                raise LlmError("bad_output", "The AI answer was not valid JSON for the schema.") from e
            return LlmResult(ans, model, tin, tout, int((time.monotonic() - t0) * 1000), attempt)
        except LlmError as e:
            last = e
            if e.kind not in RETRYABLE:
                break
            if attempt <= retries:
                time.sleep(min(2 ** (attempt - 1), 4) * 0.5)
    assert last is not None
    last.attempts = attempt  # type: ignore[attr-defined]
    last.latency_ms = int((time.monotonic() - t0) * 1000)  # type: ignore[attr-defined]
    raise last


def log_run(log_dir: Path, record: dict) -> str:
    """Append one line to runs.jsonl. Keys that could hold a secret are refused."""
    run_id = record.get("run_id") or uuid.uuid4().hex[:12]
    rec = {"run_id": run_id, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **record}
    for k in list(rec):
        if "key" in k.lower() and k != "run_id":
            rec.pop(k)
    log_dir.mkdir(parents=True, exist_ok=True)
    with open(log_dir / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    return run_id


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
