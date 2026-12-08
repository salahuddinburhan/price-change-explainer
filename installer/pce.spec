# PyInstaller spec: one-folder build of the app (task 2.13).
#   pyinstaller installer/pce.spec --noconfirm
# Bundles: the pce package with its templates, static files, prompts and reviewed supplier
# aliases, and sample_data/ (fictional). Never .env, never the full company data.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src" / "pce"

datas = [
    (str(SRC / "web" / "templates"), "pce/web/templates"),
    (str(SRC / "web" / "static"), "pce/web/static"),
    (str(SRC / "explain" / "prompts"), "pce/explain/prompts"),
    (str(SRC / "data" / "supplier_aliases.csv"), "pce/data"),
    (str(ROOT / "sample_data" / "exports"), "sample_data/exports"),
    (str(ROOT / "sample_data" / "company_files"), "sample_data/company_files"),
    (str(ROOT / "LICENSE"), "."),
]
hidden = collect_submodules("uvicorn") + ["pce.web.app", "multipart", "python_multipart"]

a = Analysis([str(ROOT / "installer" / "entry.py")], pathex=[str(ROOT / "src")], datas=datas,
             hiddenimports=hidden, excludes=["pytest", "IPython", "matplotlib", "PyQt5", "PySide6"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PriceChangeExplainer", console=False,
          icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PriceChangeExplainer", upx=False)
