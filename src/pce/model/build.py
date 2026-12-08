"""Ingest + clean + link: turn the two source folders into linked tables.

products -> bom_lines -> items -> suppliers -> price entries + remarks.
Nothing is dropped: problems become flags on the row and rows in `issues`.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from importlib import resources
from pathlib import Path

import pandas as pd

from ..clean.issues import IssueLog
from ..clean.numbers import round2
from ..clean.remarks import remark_direction
from ..clean.suppliers import SupplierMapper
from ..ingest import oldbom, pricelist, sap_csv, se16

PRICE_LIST_FOLDER = "price_lists"
OLD_BOM_FOLDER = "Old Product Bom"
MAX_FILE_BYTES = 20 * 1024 * 1024  # a price list is ~10 KB; anything this big is not one
REQUIRED_EXPORTS = [sap_csv.BOM_FILE, sap_csv.COSTED_FILE, sap_csv.CONDITIONS_FILE, se16.MARA, se16.LFA1, se16.TCURR]


class DataError(Exception):
    """The folders cannot be used (missing or unreadable core file). Message is plain language."""


@dataclass
class Dataset:
    products: pd.DataFrame
    bom_lines: pd.DataFrame
    items: pd.DataFrame
    vendors: pd.DataFrame
    fx_rates: pd.DataFrame
    sap_prices: pd.DataFrame
    pricelist_entries: pd.DataFrame
    old_bom_lines: pd.DataFrame
    old_bom_vendor_prices: pd.DataFrame
    old_bom_totals: pd.DataFrame
    issues: pd.DataFrame
    meta: dict = field(default_factory=dict)

    TABLES = ("products", "bom_lines", "items", "vendors", "fx_rates", "sap_prices", "pricelist_entries",
              "old_bom_lines", "old_bom_vendor_prices", "old_bom_totals", "issues")

    @property
    def costing_date(self) -> date:
        return date.fromisoformat(self.meta["costing_date"])


def check_folders(export_dir: Path | None, company_dir: Path | None) -> dict:
    """What is in the two folders, in plain words (used by the first-run pop-up)."""
    export_dir = Path(export_dir) if export_dir and str(export_dir).strip() not in ("", ".") else None
    company_dir = Path(company_dir) if company_dir and str(company_dir).strip() not in ("", ".") else None
    out = {"export_ok": False, "company_ok": False, "export_msg": "", "company_msg": ""}
    if not export_dir or not Path(export_dir).is_dir():
        out["export_msg"] = "Folder not found."
    else:
        missing = [f for f in REQUIRED_EXPORTS if not (Path(export_dir) / f).is_file()]
        out["export_ok"] = not missing
        out["export_msg"] = ("Found all 6 SAP export files." if not missing
                             else f"Missing: {', '.join(missing)}. Choose the folder the SAP EXPORT screen writes to.")
    if not company_dir or not Path(company_dir).is_dir():
        out["company_msg"] = "Folder not found."
    else:
        pl = list((Path(company_dir) / PRICE_LIST_FOLDER).glob("PriceList_*.xlsx"))
        ob = list((Path(company_dir) / OLD_BOM_FOLDER).glob("OldBOM_FY*_*.xlsx"))
        out["company_ok"] = bool(pl) and bool(ob)
        out["company_msg"] = (f"Found {len(pl)} price lists in '{PRICE_LIST_FOLDER}' and {len(ob)} old product BOMs "
                              f"in '{OLD_BOM_FOLDER}'.")
        if not out["company_ok"]:
            out["company_msg"] += f" Both sub-folders '{PRICE_LIST_FOLDER}' and '{OLD_BOM_FOLDER}' are needed."
    return out


def _reviewed_aliases() -> dict[str, str | None]:
    """Hand-reviewed alias overrides shipped with the app (docs/phase1 review)."""
    out: dict[str, str | None] = {}
    try:
        text = resources.files("pce.data").joinpath("supplier_aliases.csv").read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError):
        return out
    for row in csv.DictReader(text.splitlines()):
        if (row.get("reviewed") or "").strip().lower() in {"ok", "yes", "y", "reviewed"}:
            out[row["alias"]] = row["vendor_id"] or None
    return out


def _safe_files(folder: Path, pattern: str, issues: IssueLog) -> list[Path]:
    out = []
    for p in sorted(folder.iterdir()) if folder.is_dir() else []:
        if p.name.startswith(("~$", ".")):
            continue
        if not p.is_file():
            continue
        if not p.match(pattern):
            issues.add("ignored-file", "info", "not a file this tool reads; ignored", source_file=p.name)
            continue
        if p.stat().st_size > MAX_FILE_BYTES:
            issues.add("file-too-large", "error", f"larger than {MAX_FILE_BYTES // 1_000_000} MB; skipped",
                       source_file=p.name)
            continue
        out.append(p)
    return out


def build_dataset(export_dir: Path, company_dir: Path) -> Dataset:
    export_dir, company_dir = Path(export_dir), Path(company_dir)
    chk = check_folders(export_dir, company_dir)
    if not chk["export_ok"]:
        raise DataError(f"SAP export folder: {chk['export_msg']}")
    if not chk["company_ok"]:
        raise DataError(f"Company files folder: {chk['company_msg']}")
    issues = IssueLog()

    # ---------------- SAP (core files: an error here stops the build) ----------------
    try:
        materials = se16.read_materials(export_dir)
        vendors = se16.read_vendors(export_dir)
        fx = se16.read_fx(export_dir)
        bom = sap_csv.read_bom(export_dir, issues)
        costed, totals, costing_date = sap_csv.read_costed_bom(export_dir, issues)
        cond = sap_csv.read_price_conditions(export_dir, issues)
    except (ValueError, KeyError, UnicodeError) as exc:
        raise DataError(f"An SAP export file could not be read: {exc}") from exc
    if costing_date is None:
        raise DataError("The costed BOM has no 'Costing date' line in its header.")

    mapper = SupplierMapper(list(zip(vendors.vendor_id, vendors.vendor_name)), _reviewed_aliases())

    # ---------------- price lists ----------------
    entries = []
    pl_files = _safe_files(company_dir / PRICE_LIST_FOLDER, "*.xlsx", issues)
    for p in pl_files:
        try:
            f = pricelist.read_price_list(p, issues)
            entries.extend(f.entries)
        except Exception as exc:  # a broken file must not stop the others
            issues.add("file-unreadable", "error", f"price list could not be read: {exc}", source_file=p.name)
    sap_per = cond.sort_values("valid_from").groupby(["vendor_id", "material_id"]).per.last().to_dict()
    sap_per_item = cond.groupby("material_id").per.agg(lambda s: s.mode().iloc[0]).to_dict()
    unknown_logged = set()
    for e in entries:
        mt = mapper.match(e.supplier_raw) if e.supplier_raw else None
        e.vendor_id = mt.vendor_id if mt else None
        if e.supplier_raw and e.vendor_id is None:
            e.flags.append("supplier-unknown")
            key = (e.supplier_raw, e.source_file)
            if key not in unknown_logged:
                unknown_logged.add(key)
                issues.add("supplier-unknown", "warning",
                           f"supplier '{e.supplier_raw}' is not in SAP (LFA1); kept and flagged",
                           source_file=e.source_file, sheet=e.sheet, row=e.row, material_id=e.material_id,
                           value=e.supplier_raw)
        if e.per is None:
            per = sap_per.get((e.vendor_id, e.material_id)) or sap_per_item.get(e.material_id)
            if per:
                e.per, e.per_source = int(per), "SAP"
            else:
                e.per, e.per_source = 1, "assumed"
                issues.add("per-unknown", "warning", "no Per in the price list or SAP; assumed 1",
                           source_file=e.source_file, sheet=e.sheet, row=e.row, material_id=e.material_id)
    pl = pd.DataFrame([e.as_dict() for e in entries])
    _cross_check(pl, cond, costing_date, issues)
    _direction_flags(pl)

    # ---------------- old BOMs ----------------
    old_lines, old_prices, old_totals, old_fx = [], [], [], []
    for p in _safe_files(company_dir / OLD_BOM_FOLDER, "*.xlsx", issues):
        try:
            b = oldbom.read_old_bom(p, issues)
        except Exception as exc:
            issues.add("file-unreadable", "error", f"old BOM could not be read: {exc}", source_file=p.name)
            continue
        for vp in b.vendor_prices:
            vp.vendor_id = mapper.vendor_id(vp.supplier_raw)
            if vp.vendor_id is None:
                issues.add("supplier-unknown", "warning", f"old BOM supplier '{vp.supplier_raw}' is not in SAP",
                           source_file=vp.source_file, sheet=vp.sheet, row=vp.row, material_id=vp.material_id)
        old_lines += [ln.as_dict() for ln in b.lines]
        old_prices += [vp.as_dict() for vp in b.vendor_prices]
        old_totals.append({"product_id": b.product_id, "product_desc": b.product_desc,
                           "costing_date": b.costing_date, **{k: b.totals.get(k) for k in
                                                              ("material", "labour", "overhead", "product")},
                           "source_file": b.path.name, "sheet": "Costing FY2025"})
        for cur, rate in b.fx.items():
            old_fx.append({"rate_type": "M", "from_currency": cur, "to_currency": "MYR", "valid_from": b.fx_valid_from,
                           "rate": rate, "source": f"OLD:{b.product_id}", "source_file": b.path.name,
                           "source_line": None})

    # ---------------- products ----------------
    prod = costed.groupby("product_id").agg(product_desc=("product_desc", "first"), lines=("item_no", "count"))
    prod = prod.reset_index().merge(totals, on="product_id", how="left")
    old_ids = {t["product_id"] for t in old_totals}
    prod["has_old_bom"] = prod.product_id.isin(old_ids)
    for pid in sorted(set(prod.product_id) - old_ids):
        issues.add("old-bom-missing", "warning", f"product {pid} has no old product BOM; cannot be compared",
                   value=pid)
    for pid in sorted(old_ids - set(prod.product_id)):
        issues.add("product-not-in-sap", "warning", f"old BOM product {pid} is not in the current costed BOM",
                   value=pid)

    bom_lines = costed.merge(bom[["product_id", "item_no", "component_id", "valid_from"]],
                             on=["product_id", "item_no", "component_id"], how="left")
    issue_df = pd.DataFrame([i.as_dict() for i in issues])
    if issue_df.empty:
        issue_df = pd.DataFrame(columns=["code", "severity", "message", "source_file", "sheet", "row", "material_id",
                                         "vendor_id", "value"])
    return Dataset(
        products=prod, bom_lines=bom_lines, items=materials, vendors=vendors,
        fx_rates=pd.concat([fx, pd.DataFrame(old_fx)], ignore_index=True), sap_prices=cond, pricelist_entries=pl,
        old_bom_lines=pd.DataFrame(old_lines), old_bom_vendor_prices=pd.DataFrame(old_prices),
        old_bom_totals=pd.DataFrame(old_totals), issues=issue_df,
        meta={"costing_date": costing_date.isoformat(), "price_list_files": len(pl_files),
              "old_bom_files": len(old_totals), "export_dir": str(export_dir), "company_dir": str(company_dir)},
    )


def _cross_check(pl: pd.DataFrame, cond: pd.DataFrame, run_date: date, issues: IssueLog) -> None:
    """SAP vs price list on vendor x item x date (Phase 1 task 1.7). Adds `sap_check` to every entry."""
    keys = {(r.vendor_id, r.material_id, r.valid_from): r for r in cond.itertuples()}
    by_vm: dict[tuple, list] = {}
    for r in cond.itertuples():
        by_vm.setdefault((r.vendor_id, r.material_id), []).append(r)
    checks, sap_price = [], []
    for e in pl.itertuples():
        cat, sp = "", None
        if not isinstance(e.vendor_id, str):
            cat = "unknown_vendor"
        elif e.effective_date is None:
            cat = "no_date"
        else:
            s = keys.get((e.vendor_id, e.material_id, e.effective_date))
            if s is not None:
                sp = s.net_price
                if e.price is not None and round2(e.price) != s.net_price:
                    cat = "price_conflict"
                elif e.currency != s.currency:
                    cat = "currency_conflict"
                else:
                    cat = "match"
            elif e.no_reply or e.price is None:
                cat = "no_reply"
            elif e.effective_date > run_date:
                cat = "future"
            else:
                cur = next((r for r in by_vm.get((e.vendor_id, e.material_id), [])
                            if r.valid_from <= e.effective_date <= r.valid_to), None)
                if cur is not None and round2(e.price) == cur.net_price and e.currency == cur.currency:
                    cat, sp = "same_price", cur.net_price
                else:
                    cat, sp = "missing_in_sap", (cur.net_price if cur is not None else None)
        checks.append(cat)
        sap_price.append(sp)
        where = dict(source_file=e.source_file, sheet=e.sheet, row=e.row, material_id=e.material_id,
                     vendor_id=e.vendor_id if isinstance(e.vendor_id, str) else "")
        if cat == "price_conflict":
            issues.add("sap-price-conflict", "warning",
                       f"price list says {e.price}, SAP says {sp} for the same supplier, item and date; "
                       "the cost uses SAP", value=str(e.price), **where)
        elif cat == "missing_in_sap":
            issues.add("not-in-sap", "warning",
                       f"price {e.price} from {e.effective_date} is in the price list but not in SAP "
                       f"(SAP still has {sp})", value=str(e.price), **where)
        elif cat == "currency_conflict":
            issues.add("sap-currency-conflict", "warning", "currency differs from SAP", **where)
    pl["sap_check"] = checks
    pl["sap_price"] = sap_price


def _direction_flags(pl: pd.DataFrame) -> None:
    """previous_price (same supplier, item) and a flag when the remark contradicts the move."""
    order = pl.sort_values(["material_id", "supplier_raw", "effective_date"], na_position="first").index
    sorted_pl = pl.loc[order].reset_index(drop=True)
    for c in pl.columns:  # reorder in place so the caller's frame is updated
        pl[c] = sorted_pl[c].values
    key = pl.vendor_id.where(pl.vendor_id.notna(), "?" + pl.supplier_raw)
    prev_prices, directions = [], []
    last: dict[tuple, Decimal] = {}
    for k, e in zip(zip(pl.material_id, key), pl.itertuples()):
        prev = e.old_price if isinstance(e.old_price, Decimal) else last.get(k)
        prev_prices.append(prev)
        d = None
        if e.price is not None and prev is not None:
            d = "up" if e.price > prev else ("down" if e.price < prev else "flat")
        directions.append(d)
        if e.price is not None:
            last[k] = e.price
    pl["previous_price"] = prev_prices
    pl["price_direction"] = directions
    flags = []
    for e, d in zip(pl.itertuples(), directions):
        f = [x for x in e.flags.split(";") if x]
        rd = remark_direction(e.remark) if e.reason_status in ("explained", "vague") else None
        if rd and d and rd != d:
            f.append(f"remark-says-{rd}-price-{d}")
        if "?" in (e.remark or "") and e.reason_status != "none":
            f.append("uncertain")
        if e.sap_check in ("price_conflict", "missing_in_sap", "currency_conflict"):
            f.append(f"sap-{e.sap_check.replace('_', '-')}")
        flags.append(";".join(f))
    pl["flags"] = flags
