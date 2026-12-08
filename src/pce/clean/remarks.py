"""Remark cleaning and classification (Phase 1 reason_rules.md).

Remarks are only trimmed - typos, case and Malay are kept, so quotes stay exact.
"""
from __future__ import annotations

import re

from .ids import strip

NO_REASON = "no reason recorded"

BLANK = {"", "-", "--", "- ?", "n/a", "na"}
POINTERS = {"see email", "tbc", "supplier to revert", "chasing, no reply yet"}
# remarks that say a price moved but not why
VAGUE = {"price up", "increase", "supplier said cost up", "price down", "decrease", "price increase",
         "cost up", "price revision"}

# reason_status of one price-list entry
EXPLAINED, VAGUE_S, NONE, NO_REPLY = "explained", "vague", "none", "no_reply"

THEMES = [
    ("energy", r"electricity|energy|power tariff"),
    ("exchange rate", r"exchange|currency|\bfx\b|f ?x ?i|usd stronger|rmb|eur rate|\brate adjust"),
    ("tariff and duty", r"tariff|duty|dtuy|import"),
    ("freight and logistics", r"freight|shipping|container|red sea|ocean|sea freight"),
    ("labour", r"labou?r|labuor|laboru|wage|gaji|worker"),
    ("raw material", r"resin|oil|petrochem|plastic|alumin|\balu\b|aul ingot|copper|steel|nickel|metal|raw material"
                     r"|material cost|mateiral|lme|ingot|\bpp\b"),
    ("discount and commercial terms", r"discount|promo|proom|competitive|better price|commitment|volume|moq"),
    ("no change", r"no change|unchanged|same as last year|hold price"),
    ("general increase", r"inflation|general cost|annual|yearly|revision|revisino|review|rpice|across the board"
                         r"|increment|upgrade|adjustment|adjutsed|price up|increase|cost up"),
]


def clean_remark(value) -> str:
    """Trim outer spaces and collapse inner runs of whitespace; nothing else."""
    return re.sub(r"\s+", " ", strip(value))


def reason_status(remark: str, no_reply: bool) -> str:
    low = remark.strip().lower()
    if no_reply:
        return NO_REPLY
    if low in BLANK or low.rstrip(" ?") in POINTERS:
        return NONE
    normalized = low.rstrip(" .!?")
    if normalized in VAGUE or re.fullmatch(
        r"(?:annual )?(?:price|cost) (?:adjustment|revision|increase|decrease)(?: for (?:next year|20\d{2}))?", normalized
    ):
        return VAGUE_S
    return EXPLAINED


def theme_of(remark: str) -> str:
    """Keyword theme for the no-AI fallback and for evaluation. First match wins."""
    low = remark.lower()
    for name, pattern in THEMES:
        if re.search(pattern, low):
            return name
    return "other"


_UP = re.compile(r"\b(up|increase|increased|hike|surge|higher|surcharge|increment|cannot hold)\b", re.I)
_DOWN = re.compile(r"\b(down|reduced|reduce|discount|promo|lower|better price|competitive)\b", re.I)
_FLAT = re.compile(r"\b(no change|unchanged|same as last year|hold price)\b", re.I)


def remark_direction(text: str) -> str | None:
    """up | down | flat | None (cannot tell)."""
    t = text or ""
    if _FLAT.search(t):
        return "flat"
    up, down = bool(_UP.search(t)), bool(_DOWN.search(t))
    if up and not down:
        return "up"
    if down and not up:
        return "down"
    return None
