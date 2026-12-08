"""Map supplier name variants (price lists, old BOMs) to SAP vendor IDs (LFA1).

Method (docs/phase1/README.md, task 1.5):
1. normalise: uppercase, drop punctuation and legal suffixes (SDN BHD, CO LTD, GMBH, ...)
2. exact match on the normalised name
3. prefix match: the variant's words are the first words of exactly one vendor
   ('Ho Chi' -> 'HO CHI MINH HARDWARE', 'Stuttgart Technik' -> 'STUTTGART TECHNIK KOMPONENTEN')
4. fuzzy match (rapidfuzz token_sort_ratio) only if score >= THRESHOLD and the best
   vendor beats the runner-up by >= MARGIN; otherwise flagged, never guessed.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

LEGAL_SUFFIXES = [
    "SDN BHD", "SDN. BHD.", "BHD", "CO LTD", "CO., LTD.", "CO. LTD", "COMPANY LIMITED", "LIMITED", "LTD",
    "GMBH", "INC", "JSC", "PLC", "LLC", "CORP", "CORPORATION",
]
THRESHOLD = 90
MARGIN = 10


def normalise(name: str) -> str:
    s = (name or "").upper()
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for suf in sorted({re.sub(r"[^\w\s]", " ", x).strip() for x in LEGAL_SUFFIXES}, key=len, reverse=True):
        suf = re.sub(r"\s+", " ", suf)
        if s.endswith(" " + suf):
            s = s[: -len(suf)].strip()
    return s


@dataclass
class Match:
    alias: str
    normalised: str
    vendor_id: str | None
    vendor_name: str | None
    method: str  # exact | prefix | fuzzy | unmatched
    score: float
    runner_up: str | None
    runner_up_score: float
    status: str  # matched | flagged


def match(alias: str, vendors: list[tuple[str, str]]) -> Match:
    """vendors: [(vendor_id, vendor_name)] from LFA1."""
    n = normalise(alias)
    norm = [(vid, name, normalise(name)) for vid, name in vendors]
    exact = [v for v in norm if v[2] == n]
    if len(exact) == 1:
        vid, name, _ = exact[0]
        return Match(alias, n, vid, name, "exact", 100.0, None, 0.0, "matched")
    words = n.split()
    prefix = [v for v in norm if words and v[2].split()[: len(words)] == words]
    if len(prefix) == 1:
        vid, name, _ = prefix[0]
        return Match(alias, n, vid, name, "prefix", 100.0, None, 0.0, "matched")
    scored = sorted(((fuzz.token_sort_ratio(n, v[2]), v) for v in norm), key=lambda t: t[0], reverse=True)
    (s1, best), (s2, second) = scored[0], scored[1]
    if s1 >= THRESHOLD and s1 - s2 >= MARGIN:
        return Match(alias, n, best[0], best[1], "fuzzy", round(s1, 1), second[1], round(s2, 1), "matched")
    return Match(alias, n, None, None, "unmatched", round(s1, 1), best[1], round(s1, 1), "flagged")


def load_aliases(csv_path: Path) -> dict[str, str | None]:
    """alias (exact text as written) -> vendor_id, or None when flagged."""
    out: dict[str, str | None] = {}
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["alias"]] = row["vendor_id"] or None
    return out


class SupplierMapper:
    """Runtime mapping used by the app: reviewed aliases first (exact text), then the
    matcher above. Works on new data too (marking may use newly generated files)."""

    def __init__(self, vendors: list[tuple[str, str]], reviewed: dict[str, str | None] | None = None):
        self.vendors = vendors
        self.reviewed = reviewed or {}
        self._cache: dict[str, Match] = {}

    def match(self, alias: str) -> Match:
        if alias not in self._cache:
            if alias in self.reviewed:
                vid = self.reviewed[alias]
                name = dict(self.vendors).get(vid) if vid else None
                if vid and name:
                    self._cache[alias] = Match(alias, normalise(alias), vid, name, "reviewed", 100.0, None, 0.0,
                                               "matched")
                    return self._cache[alias]
                if not vid:  # a reviewer decided this name is NOT any SAP vendor
                    self._cache[alias] = Match(alias, normalise(alias), None, None, "reviewed", 0.0, None, 0.0,
                                               "flagged")
                    return self._cache[alias]
            self._cache[alias] = match(alias, self.vendors)
        return self._cache[alias]

    def vendor_id(self, alias: str) -> str | None:
        return self.match(alias).vendor_id
