"""The AI output schema (structured output) and the final answer the page shows."""
from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field

THEMES = ["raw material", "labour", "freight and logistics", "exchange rate", "energy", "tariff and duty",
          "discount and commercial terms", "general increase", "no change", "other"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuotedReason(_Strict):
    item_id: str = Field(description="material number, e.g. 100018")
    supplier: str
    quote: str = Field(description="exact text copied from the remark")
    source_id: str = Field(description="e.g. S12")


class Theme(_Strict):
    theme: str
    explanation: str
    items: list[QuotedReason]


class Unexplained(_Strict):
    item_id: str
    note: str


class LlmAnswer(_Strict):
    summary: str
    themes: list[Theme]
    unexplained_items: list[Unexplained]
    warnings: list[str]


def response_format() -> dict:
    """OpenAI json_schema response format (strict: every property required, no extras)."""
    schema = LlmAnswer.model_json_schema()

    def strict(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"].keys())
                node["additionalProperties"] = False
            for v in node.values():
                strict(v)
        elif isinstance(node, list):
            for v in node:
                strict(v)

    strict(schema)
    return {"type": "json_schema", "json_schema": {"name": "cost_change_explanation", "strict": True,
                                                   "schema": schema}}


# ----------------------------------------------------------------- final answer (shown on the page)
@dataclass
class Quote:
    item_id: str
    item_name: str
    supplier: str
    quote: str
    source_id: str
    ref: str
    verified: bool = True
    added_by_code: bool = False


@dataclass
class ThemeOut:
    theme: str
    explanation: str
    quotes: list[Quote] = field(default_factory=list)


@dataclass
class Answer:
    mode: str                      # ai | fallback
    summary: str
    themes: list[ThemeOut]
    unexplained: list[dict]        # {item_id, item_name, note}
    warnings: list[str]
    unverified: list[str] = field(default_factory=list)   # what the validator removed, and why
    fx_notes: list[str] = field(default_factory=list)     # calculated, not from a remark
    fallback_reason: str = ""      # why no AI (no key, timeout, rejected key, invalid output)
    model: str = ""
    prompt_version: str = ""
    run_id: str = ""
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
