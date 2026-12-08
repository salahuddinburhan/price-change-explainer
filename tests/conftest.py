"""Shared fixtures. Tests use sample_data/ (fictional, in the repo) and a fake LLM: no
network, no key, no cost."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pce import config  # noqa: E402
from pce.explain.llm import LlmError  # noqa: E402
from pce.model.build import build_dataset  # noqa: E402

SAMPLE_EXPORTS = ROOT / "sample_data" / "exports"
SAMPLE_COMPANY = ROOT / "sample_data" / "company_files"
SAMPLE_PRODUCTS = ["200005", "200009", "200012"]


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Every test gets its own data folder and log folder, and no developer .env values."""
    for var in list(config.Settings.ENV.values()) + ["LLM_PRICE_IN", "LLM_PRICE_OUT"]:
        monkeypatch.setenv(var, "")
    monkeypatch.setenv("PCE_DATA_DIR", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setattr(config, "_load_dotenv", lambda: None)
    from pce.model import store
    store.clear_memo()
    yield


@pytest.fixture(scope="session")
def sample_ds():
    return build_dataset(SAMPLE_EXPORTS, SAMPLE_COMPANY)


@pytest.fixture
def sample_copy(tmp_path):
    """A writable copy of sample_data (for tests that change files)."""
    exp, com = tmp_path / "exports", tmp_path / "company_files"
    shutil.copytree(SAMPLE_EXPORTS, exp)
    shutil.copytree(SAMPLE_COMPANY, com)
    return exp, com


@pytest.fixture
def settings(tmp_path):
    s = config.load()
    s.use_sample = True
    s.setup_done = True
    s.llm_api_key = "sk-test-SECRET-abcd"
    s.llm_timeout_s = 1
    s.llm_retries = 2
    return s


def payload_from(user: str) -> dict:
    return json.loads(user[user.index("{"):])


class FakeLLM:
    """Answers like a well-behaved model: for every changed item, quotes the first usable
    remark of each supplier whose own price moved; unexplained items go to the list.
    `mutate(answer_dict, payload)` lets a test make it misbehave."""

    def __init__(self, mutate=None, tokens=(1200, 300)):
        self.mutate = mutate
        self.tokens = tokens
        self.calls = 0
        self.last_user = ""

    def complete(self, model, system, user, timeout):
        self.calls += 1
        self.last_user = user
        p = payload_from(user)
        themes: dict[str, list] = {}
        unexplained = []
        for it in p["changed_items"]:
            if it["reason_status"] == "unexplained":
                unexplained.append({"item_id": it["item_id"], "note": "no reason recorded"})
                continue
            for s in it["suppliers"]:
                if not (s["own_price_moved"] or it["reason_status"] == "fx_only"):
                    continue
                for e in s["entries"]:
                    if e.get("remark"):
                        text = e["remark"].split(">", 1)[1].rsplit("</remark>", 1)[0]
                        themes.setdefault("other", []).append(
                            {"item_id": it["item_id"], "supplier": s["supplier"], "quote": text,
                             "source_id": e["source_id"]})
                        break
        ans = {"summary": f"The material cost went up by RM {p['total_change_myr'].lstrip('+')}.",
               "themes": [{"theme": k, "explanation": "Grouped.", "items": v} for k, v in themes.items()],
               "unexplained_items": unexplained, "warnings": []}
        if self.mutate:
            ans = self.mutate(ans, p) or ans
        return json.dumps(ans), *self.tokens


class FailingLLM:
    def __init__(self, kind="timeout"):
        self.kind = kind
        self.calls = 0

    def complete(self, model, system, user, timeout):
        self.calls += 1
        raise LlmError(self.kind, {"timeout": f"No answer within {timeout:.0f} s.",
                                   "auth": "The API key was rejected."}.get(self.kind, "error"))


class GarbageLLM:
    def __init__(self):
        self.calls = 0

    def complete(self, model, system, user, timeout):
        self.calls += 1
        return "Sure! Here is my answer: prices went up.", 10, 10
