"""Make `config`, the archived Phase 1 library `p1lib` and the app package `pce` importable."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (HERE, ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import config  # noqa: E402,F401
