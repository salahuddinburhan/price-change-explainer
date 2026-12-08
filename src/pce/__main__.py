"""python -m pce [--port N] [--no-browser] [--no-window] | --pick-folder OUTFILE"""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="pce", description="Price Change Explainer")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-window", action="store_true")
    ap.add_argument("--pick-folder", metavar="OUTFILE", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.pick_folder:
        from .launcher import pick_folder
        from pathlib import Path
        Path(args.pick_folder).write_text(pick_folder(), encoding="utf-8")  # a file: the .exe has no stdout
        return
    from .launcher import run
    run(port=args.port, open_browser=not args.no_browser, window=not args.no_window)


if __name__ == "__main__":
    main(sys.argv[1:])
