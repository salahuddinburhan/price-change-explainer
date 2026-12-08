"""explain (2.6) + validate (2.7 in the architecture): one call per product question."""
from __future__ import annotations

from ..config import Settings
from ..service import ProductAnalysis
from .fallback import fallback_answer
from .llm import PROMPT_VERSION, ChatClient, LlmError, OpenAIChat, call, cost_usd, digest, load_prompt, log_run
from .payload import payload_text
from .schema import Answer
from .validate import validate


def explain(a: ProductAnalysis, settings: Settings, client: ChatClient | None = None, *,
            model: str | None = None, prompt_version: str = PROMPT_VERSION, log: bool = True) -> Answer:
    model = model or settings.llm_model
    base = {"product_id": a.product_id, "model": model, "prompt_version": prompt_version,
            "changed_items": len(a.changed_items), "sources": len(a.sources)}
    if client is None:
        if not settings.has_key:
            ans = fallback_answer(a, "No API key is set, so the answer was made without AI.")
            if log:
                ans.run_id = log_run(settings.logs, {**base, "outcome": "fallback", "error": "no_key"})
            return ans
        client = OpenAIChat(settings.llm_api_key, settings.llm_base_url)
    system, user_tpl = load_prompt(prompt_version)
    user = user_tpl.replace("{payload}", payload_text(a))
    try:
        res = call(client, model, system, user, settings.llm_timeout_s, settings.llm_retries)
    except LlmError as e:
        ans = fallback_answer(a, f"{e} The answer was made without AI.")
        ans.model, ans.prompt_version = model, prompt_version
        if log:
            ans.run_id = log_run(settings.logs, {**base, "outcome": "fallback", "error": e.kind,
                                                 "attempts": getattr(e, "attempts", None),
                                                 "latency_ms": getattr(e, "latency_ms", None),
                                                 "input_sha": digest(user)})
        ans.latency_ms = getattr(e, "latency_ms", None)
        return ans
    ans, report = validate(a, res.answer)
    ans.model, ans.prompt_version = model, prompt_version
    ans.latency_ms, ans.input_tokens, ans.output_tokens = res.latency_ms, res.input_tokens, res.output_tokens
    ans.cost_usd = cost_usd(model, res.input_tokens, res.output_tokens)
    if log:
        ans.run_id = log_run(settings.logs, {
            **base, "outcome": "ai", "attempts": res.attempts, "latency_ms": res.latency_ms,
            "input_tokens": res.input_tokens, "output_tokens": res.output_tokens, "cost_usd": ans.cost_usd,
            "validation": report, "input_sha": digest(user)})
    return ans


def test_key(settings: Settings, api_key: str, model: str, base_url: str = "") -> tuple[bool, str]:
    if not api_key.strip():
        return False, "Enter an API key first."
    return OpenAIChat(api_key.strip(), base_url).test_key(model, timeout=min(settings.llm_timeout_s, 15))
