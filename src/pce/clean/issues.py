"""Every data problem found while reading and cleaning: one row each, shown in the UI."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass

# severity: info (fixed by a fixed rule), warning (flagged, kept, shown), error (could not read)
SEVERITIES = ("info", "warning", "error")


@dataclass(frozen=True)
class Issue:
    code: str  # short machine code, e.g. 'date-ambiguous'
    severity: str
    message: str  # plain-language explanation
    source_file: str = ""
    sheet: str = ""
    row: int | None = None
    material_id: str = ""
    vendor_id: str = ""
    value: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class IssueLog:
    def __init__(self) -> None:
        self.items: list[Issue] = []

    def add(self, code: str, severity: str, message: str, **where) -> None:
        if severity not in SEVERITIES:
            raise ValueError(severity)
        self.items.append(Issue(code, severity, message, **{k: ("" if v is None and k != "row" else v)
                                                             for k, v in where.items()}))

    def extend(self, other: "IssueLog") -> None:
        self.items.extend(other.items)

    def counts(self) -> Counter:
        return Counter(i.severity for i in self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)
