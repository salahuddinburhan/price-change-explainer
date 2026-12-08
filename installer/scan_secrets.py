"""Fail the release if anything that looks like an API key, a .env file or the full company
data ended up in the build (task 2.13 step 5)."""
import re
import sys
import zipfile
from pathlib import Path

KEY = re.compile(rb"sk-(?:proj-|live-|test-)?[A-Za-z0-9_\-]{20,}")
SAMPLE_PRODUCTS = {"200005", "200009", "200012"}


def main(paths: list[str]) -> int:
    bad = []
    for root in map(Path, paths):
        files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file()]
        for f in files:
            if f.name == ".env" or f.suffix == ".env":
                bad.append(f"{f}: .env file")
            data = f.read_bytes()
            if KEY.search(data):
                bad.append(f"{f}: looks like an API key ({KEY.search(data).group()[:8]}...)")
            m = re.match(r"OldBOM_FY\d{4}_(\d+)_", f.name)
            if m and m.group(1) not in SAMPLE_PRODUCTS:
                bad.append(f"{f}: full company data (product {m.group(1)})")
            if f.suffix == ".zip":
                with zipfile.ZipFile(f) as z:
                    bad += [f"{f}!{n}: .env" for n in z.namelist() if n.endswith(".env")]
    for b in bad:
        print("FAIL", b)
    print(f"scanned {paths}: {'FAILED' if bad else 'clean'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
