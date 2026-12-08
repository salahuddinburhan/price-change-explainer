"""Project settings, read from .env (never hard-coded, data never copied into the repo)."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _dir(name: str) -> Path:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"{name} is not set. Copy .env.example to .env and fill it in.")
    path = Path(value).expanduser()
    if not path.is_dir():
        raise SystemExit(f"{name}={path} is not a folder.")
    return path


EXPORT_DIR = _dir("EXPORT_DIR")
COMPANY_DIR = _dir("COMPANY_DIR")
PRICE_LIST_DIR = COMPANY_DIR / "price_lists"
OLD_BOM_DIR = COMPANY_DIR / "Old Product Bom"
COSTING_DATE = date.fromisoformat(os.getenv("COSTING_DATE", "2026-12-01"))
DOCS_DIR = ROOT / "docs" / "phase1"
