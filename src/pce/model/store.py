"""Task 2.3: the linked tables, cached in SQLite in the user data folder.

The cache key is a fingerprint of every source file (name, size, modified time) plus the
schema version. When any file changes, is added or removed, the cache rebuilds by itself.
Decimals are stored as TEXT and dates as ISO TEXT, so nothing loses precision.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .build import OLD_BOM_FOLDER, PRICE_LIST_FOLDER, Dataset, build_dataset

SCHEMA_VERSION = "3"
_lock = threading.Lock()
_memo: dict[str, Dataset] = {}


def source_files(export_dir: Path, company_dir: Path) -> list[Path]:
    files = [p for p in Path(export_dir).iterdir() if p.is_file()] if Path(export_dir).is_dir() else []
    for sub in (PRICE_LIST_FOLDER, OLD_BOM_FOLDER):
        d = Path(company_dir) / sub
        files += [p for p in d.iterdir() if p.is_file()] if d.is_dir() else []
    return sorted(p for p in files if not p.name.startswith(("~$", ".")))


def fingerprint(export_dir: Path, company_dir: Path) -> str:
    h = hashlib.sha256(SCHEMA_VERSION.encode())
    h.update(str(Path(export_dir).resolve()).encode())
    h.update(str(Path(company_dir).resolve()).encode())
    for p in source_files(export_dir, company_dir):
        st = p.stat()
        h.update(f"{p.parent.name}/{p.name}|{st.st_size}|{st.st_mtime_ns}".encode())
    return h.hexdigest()[:16]


def _kind(series: pd.Series) -> str:
    for v in series:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        if isinstance(v, bool):
            return "bool"
        if isinstance(v, Decimal):
            return "decimal"
        if isinstance(v, date):
            return "date"
        return "plain"
    return "plain"


def _to_sql(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    out, kinds = df.copy(), {}
    for c in df.columns:
        k = _kind(df[c])
        kinds[c] = k
        if k in ("decimal", "date"):
            out[c] = [None if v is None or (isinstance(v, float) and pd.isna(v)) else
                      (str(v) if k == "decimal" else v.isoformat()) for v in df[c]]
    return out, kinds


def _from_sql(df: pd.DataFrame, kinds: dict) -> pd.DataFrame:
    for c, k in kinds.items():
        if c not in df.columns:
            continue
        if k == "decimal":
            df[c] = [Decimal(v) if isinstance(v, str) else None for v in df[c]]
        elif k == "date":
            df[c] = [date.fromisoformat(v) if isinstance(v, str) else None for v in df[c]]
        elif k == "bool":
            df[c] = df[c].astype(bool)
        else:
            df[c] = [None if (isinstance(v, float) and pd.isna(v)) else v for v in df[c]]
    return df


def save(ds: Dataset, path: Path, fp: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        with con:
            kinds = {}
            for name in Dataset.TABLES:
                df, k = _to_sql(getattr(ds, name))
                kinds[name] = k
                df.to_sql(name, con, index=False)
            con.execute("CREATE TABLE _meta (key TEXT PRIMARY KEY, value TEXT)")
            con.executemany("INSERT INTO _meta VALUES (?, ?)",
                            [("fingerprint", fp), ("schema", SCHEMA_VERSION), ("kinds", json.dumps(kinds)),
                             ("meta", json.dumps(ds.meta))])
    finally:
        con.close()
    tmp.replace(path)


def load(path: Path, fp: str) -> Dataset | None:
    if not path.is_file():
        return None
    con = sqlite3.connect(path)
    try:
        meta = dict(con.execute("SELECT key, value FROM _meta").fetchall())
        if meta.get("fingerprint") != fp or meta.get("schema") != SCHEMA_VERSION:
            return None
        kinds = json.loads(meta["kinds"])
        tables = {n: _from_sql(pd.read_sql(f'SELECT * FROM "{n}"', con), kinds[n]) for n in Dataset.TABLES}
    except (sqlite3.Error, KeyError, ValueError):
        return None
    finally:
        con.close()
    return Dataset(**tables, meta=json.loads(meta["meta"]))


def get_dataset(export_dir: Path, company_dir: Path, cache_dir: Path | None) -> Dataset:
    """Cached dataset; rebuilt when any source file changes. cache_dir=None: memory only."""
    fp = fingerprint(export_dir, company_dir)
    with _lock:
        if fp in _memo:
            return _memo[fp]
        ds = None
        path = Path(cache_dir) / "cache.sqlite" if cache_dir else None
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        if path:
            ds = load(path, fp)
        if ds is None:
            ds = build_dataset(export_dir, company_dir)
            if path:
                save(ds, path, fp)
            ds.meta["cache"] = "rebuilt"
        else:
            ds.meta["cache"] = "loaded"
        ds.meta["fingerprint"] = fp
        _memo.clear()
        _memo[fp] = ds
        return ds


def clear_memo() -> None:
    with _lock:
        _memo.clear()
