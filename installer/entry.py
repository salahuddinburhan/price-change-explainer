"""PyInstaller entry point: the installed PriceChangeExplainer.exe."""
import multiprocessing
import sys

from pce.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main(sys.argv[1:])
