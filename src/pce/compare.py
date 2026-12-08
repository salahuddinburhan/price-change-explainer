"""Old BOM (FY2025) vs current costed BOM: which items changed and by how much.

Spec: docs/phase1/comparison_spec.md. Everything is MYR, material cost only
(labour 8 % and overhead 12 % are percentages of material, see costing_rule.md).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal

ZERO = Decimal(0)


@dataclass
class VendorSide:
    vendor_id: str
    currency: str
    price: Decimal  # local currency, per `per`
    per: int
    fx: Decimal
    myr_per_unit: Decimal
    source: str


@dataclass
class ItemSide:
    material_id: str
    item_no: str
    description: str
    qty: Decimal
    unit_cost: Decimal
    value: Decimal  # as stated in the source (never recomputed)
    vendors: list[VendorSide]
    source: str


@dataclass
class VendorChange:
    product_id: str
    material_id: str
    vendor_id: str
    status: str  # both | added | removed
    currency: str
    old_price: Decimal | None
    new_price: Decimal | None
    per: int | None
    old_fx: Decimal | None
    new_fx: Decimal | None
    old_myr: Decimal | None
    new_myr: Decimal | None
    contribution: Decimal  # qty_new*new/n_new - qty_old*old/n_old (unrounded)
    price_effect: Decimal | None  # change of the supplier's own price, at the old FX rate
    fx_effect: Decimal | None  # change of the FX rate, on the new price
    old_source: str
    new_source: str

    def as_dict(self):
        return asdict(self)


@dataclass
class ItemChange:
    product_id: str
    material_id: str
    item_no: str
    description: str
    status: str  # up | down | unchanged | added | removed
    qty_old: Decimal | None
    qty_new: Decimal | None
    unit_old: Decimal | None
    unit_new: Decimal | None
    value_old: Decimal
    value_new: Decimal
    contribution: Decimal  # value_new - value_old (stated values -> adds up exactly)
    pct_of_total_change: Decimal | None
    price_effect: Decimal  # (unit_new - unit_old) * qty_old
    qty_effect: Decimal  # (qty_new - qty_old) * unit_new
    rounding: Decimal  # contribution - price_effect - qty_effect (last-digit rounding of the sources)
    vendor_set: str  # 'same' or '+V1 -V2'
    flags: list[str] = field(default_factory=list)
    vendors: list[VendorChange] = field(default_factory=list)
    old_source: str = ""
    new_source: str = ""

    def as_dict(self):
        d = asdict(self)
        d.pop("vendors")
        d["flags"] = ";".join(self.flags)
        return d


@dataclass
class ProductComparison:
    product_id: str
    old_total: Decimal
    new_total: Decimal
    items: list[ItemChange]

    @property
    def total_change(self) -> Decimal:
        return self.new_total - self.old_total

    @property
    def contributions_sum(self) -> Decimal:
        return sum((i.contribution for i in self.items), ZERO)

    @property
    def adds_up(self) -> bool:
        return self.contributions_sum == self.total_change


def _vendor_changes(product_id: str, old: ItemSide | None, new: ItemSide | None) -> list[VendorChange]:
    ov = {v.vendor_id: v for v in (old.vendors if old else [])}
    nv = {v.vendor_id: v for v in (new.vendors if new else [])}
    n_old, n_new = len(ov), len(nv)
    q_old = old.qty if old else ZERO
    q_new = new.qty if new else ZERO
    same_structure = old is not None and new is not None and ov.keys() == nv.keys() and q_old == q_new
    out = []
    for vid in sorted(ov.keys() | nv.keys()):
        o, n = ov.get(vid), nv.get(vid)
        contrib = (q_new * n.myr_per_unit / n_new if n else ZERO) - (q_old * o.myr_per_unit / n_old if o else ZERO)
        price_eff = fx_eff = None
        if same_structure and o.per == n.per and o.currency == n.currency:
            price_eff = q_old * (n.price - o.price) / n.per * o.fx / n_old
            fx_eff = q_old * n.price / n.per * (n.fx - o.fx) / n_old
        out.append(VendorChange(
            product_id=product_id, material_id=(new or old).material_id, vendor_id=vid,
            status="both" if o and n else ("added" if n else "removed"),
            currency=(n or o).currency, old_price=o.price if o else None, new_price=n.price if n else None,
            per=(n or o).per, old_fx=o.fx if o else None, new_fx=n.fx if n else None,
            old_myr=o.myr_per_unit if o else None, new_myr=n.myr_per_unit if n else None,
            contribution=contrib, price_effect=price_eff, fx_effect=fx_eff,
            old_source=o.source if o else "", new_source=n.source if n else "",
        ))
    return out


def compare_product(product_id: str, old_items: list[ItemSide], new_items: list[ItemSide],
                    old_total: Decimal, new_total: Decimal) -> ProductComparison:
    """Join by material number (part no), never by description (the old sheets abbreviate)."""
    old_by = {i.material_id: i for i in old_items}
    new_by = {i.material_id: i for i in new_items}
    if len(old_by) != len(old_items) or len(new_by) != len(new_items):
        raise ValueError(f"{product_id}: a material appears twice in one BOM; join key must be unique")
    total_change = new_total - old_total
    items = []
    for mat in sorted(old_by.keys() | new_by.keys(), key=lambda m: (new_by.get(m) or old_by[m]).item_no):
        o, n = old_by.get(mat), new_by.get(mat)
        v_old = o.value if o else ZERO
        v_new = n.value if n else ZERO
        contrib = v_new - v_old
        flags = []
        if o and n:
            status = "up" if contrib > 0 else ("down" if contrib < 0 else "unchanged")
            price_eff = (n.unit_cost - o.unit_cost) * o.qty
            qty_eff = (n.qty - o.qty) * n.unit_cost
            if n.qty != o.qty:
                flags.append("qty-changed")
            if n.item_no != o.item_no:
                flags.append(f"item-no-changed {o.item_no}->{n.item_no}")
        elif n:
            status, price_eff, qty_eff = "added", ZERO, contrib
            flags.append("item-added")
        else:
            status, price_eff, qty_eff = "removed", ZERO, contrib
            flags.append("item-removed")
        vchanges = _vendor_changes(product_id, o, n)
        added = [v.vendor_id for v in vchanges if v.status == "added"]
        removed = [v.vendor_id for v in vchanges if v.status == "removed"]
        vendor_set = "same" if not (added or removed) else " ".join([f"+{x}" for x in added] + [f"-{x}" for x in removed])
        if o and n and vendor_set != "same":
            flags.append("supplier-set-changed")
        items.append(ItemChange(
            product_id=product_id, material_id=mat, item_no=(n or o).item_no, description=(n or o).description,
            status=status, qty_old=o.qty if o else None, qty_new=n.qty if n else None,
            unit_old=o.unit_cost if o else None, unit_new=n.unit_cost if n else None,
            value_old=v_old, value_new=v_new, contribution=contrib,
            pct_of_total_change=(contrib / total_change * 100) if total_change else None,
            price_effect=price_eff, qty_effect=qty_eff, rounding=contrib - price_eff - qty_eff,
            vendor_set=vendor_set, flags=flags, vendors=vchanges,
            old_source=o.source if o else "", new_source=n.source if n else "",
        ))
    return ProductComparison(product_id, old_total, new_total, items)
