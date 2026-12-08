"""Unit tests for the Phase 1 rules. Synthetic data only (no company files needed).

Run: .venv/bin/python -m pytest -q   (or: .venv/bin/python tests/test_phase1.py)
"""
import sys
from datetime import date
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pce.clean.dates import excel_date, inverted_date  # noqa: E402
from pce.clean.numbers import eu_decimal, excel_per, excel_price  # noqa: E402
from pce.clean.remarks import remark_direction  # noqa: E402
from pce.clean.suppliers import match, normalise  # noqa: E402
from pce.compare import ItemSide, VendorSide, compare_product  # noqa: E402
from pce.costing import line_cost  # noqa: E402

VENDORS = [("100015", "STUTTGART TECHNIK KOMPONENTEN GMBH"), ("100018", "HO CHI MINH HARDWARE JSC"),
           ("100004", "SINAR PRECISION SDN BHD"), ("100014", "HAMBURG PRAEZISION MOTOREN GMBH"),
           ("100003", "BINTANG SUPPLIES SDN BHD")]


# ---------------- parsing ----------------
def test_eu_decimal():
    assert eu_decimal("0,70012") == D("0.70012")
    assert eu_decimal("1.000") == D(1000)
    assert eu_decimal("3,45-") == D("-3.45")
    assert eu_decimal("") is None


def test_inverted_date():
    assert inverted_date("79759898") == date(2024, 1, 1)


def test_excel_dates():
    assert excel_date("01-Jan-27").value == date(2027, 1, 1)
    d = excel_date("01/10/2025")
    assert d.value == date(2025, 10, 1) and d.ambiguous
    assert not excel_date("13/10/2025").ambiguous
    assert excel_date(None).value is None


def test_price_and_per():
    p = excel_price("CNY 3.74")
    assert p.value == D("3.74") and p.currency_in_text == "CNY"
    assert excel_price(0.5602).value == D("0.5602")  # no float noise
    assert excel_per("pc") == (1, "text-pc")
    assert excel_per(1000) == (1000, "number")


# ---------------- suppliers ----------------
def test_supplier_matching():
    assert normalise("Bintang Supplies Sdn. Bhd.") == "BINTANG SUPPLIES"
    assert match("Ho Chi", VENDORS).vendor_id == "100018"
    assert match("Stuttgart Technik", VENDORS).vendor_id == "100015"
    assert match("BINTANG SUPPLIES", VENDORS).method == "exact"
    # look-alikes must NOT be matched
    assert match("Munich Sensortechnik", VENDORS).status == "flagged"
    assert match("PENANG PRECISION PARTS SDN BHD", VENDORS).status == "flagged"


# ---------------- costing ----------------
def test_line_cost_rice_cooker_seal_ring():
    # 200001 item 0010 FY2025: Anggun 0.6513 MYR, Stuttgart 0.1117 EUR @ 4.95 -> unit 0.60211
    avg, unit, value = line_cost([D("0.6513"), D("0.1117") * D("4.95")], D(1))
    assert unit == D("0.60211") and value == D("0.6021")


def test_line_cost_per_1000():
    avg, unit, value = line_cost([D("20.05") / 1000, D("4.17") / 1000 * D("4.95")], D(12))
    assert unit == D("0.02035")


# ---------------- comparison ----------------
def _v(vid, myr, price=None, fx=D(1), cur="MYR", per=1):
    return VendorSide(vid, cur, price if price is not None else myr, per, fx, myr, "src")


def _i(mat, qty, unit, value, vendors, item="0010"):
    return ItemSide(mat, item, f"ITEM {mat}", D(qty), D(unit), D(value), vendors, "src")


def test_comparison_adds_up_with_all_cases():
    old = [
        _i("1", 1, "1.00000", "1.0000", [_v("A", D("1.0")), _v("B", D("1.0"))], "0010"),  # price up
        _i("2", 2, "0.50000", "1.0000", [_v("A", D("0.5"))], "0020"),  # qty change
        _i("3", 1, "2.00000", "2.0000", [_v("A", D("2.0"))], "0030"),  # removed
        _i("5", 1, "1.00000", "1.0000", [_v("A", D("1.0")), _v("B", D("1.0"))], "0050"),  # supplier dropped
    ]
    new = [
        _i("1", 1, "1.10000", "1.1000", [_v("A", D("1.2")), _v("B", D("1.0"))], "0010"),
        _i("2", 3, "0.50000", "1.5000", [_v("A", D("0.5"))], "0020"),
        _i("4", 1, "0.70000", "0.7000", [_v("A", D("0.7"))], "0040"),  # added
        _i("5", 1, "1.20000", "1.2000", [_v("A", D("1.2"))], "0050"),
    ]
    c = compare_product("P", old, new, D("5.0000"), D("4.5000"))
    by = {i.material_id: i for i in c.items}
    assert c.adds_up and c.total_change == D("-0.5")
    assert by["1"].status == "up" and by["1"].contribution == D("0.1")
    assert "qty-changed" in by["2"].flags and by["2"].qty_effect == D("0.5")
    assert by["3"].status == "removed" and by["3"].contribution == D("-2")
    assert by["4"].status == "added" and by["4"].contribution == D("0.7")
    assert "supplier-set-changed" in by["5"].flags and by["5"].vendor_set == "-B"
    # supplier shares add up to the item
    for it in c.items:
        assert sum(v.contribution for v in it.vendors) == it.contribution


def test_price_and_fx_split():
    old = [_i("1", 1, "4.20000", "4.2000", [_v("A", D("4.2"), D(1), D("4.2"), "USD")])]
    new = [_i("1", 1, "4.28000", "4.2800", [_v("A", D("4.28"), D(1), D("4.28"), "USD")])]
    c = compare_product("P", old, new, D("4.2"), D("4.28"))
    v = c.items[0].vendors[0]
    assert v.price_effect == 0 and v.fx_effect == D("0.08")  # unchanged price, all FX


# ---------------- reasons ----------------
def test_remark_direction():
    assert remark_direction("supplier said cost up") == "up"
    assert remark_direction("Volume discount") == "down"
    assert remark_direction("No change ?") == "flat"
    assert remark_direction("Annual price review") is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
