"""Settings: environment variables first (developers use .env), then the user's settings.json.

settings.json lives in the user data folder:
  Windows  %APPDATA%\\PriceChangeExplainer\\settings.json
  macOS    ~/Library/Application Support/PriceChangeExplainer/settings.json
  Linux    ~/.local/share/PriceChangeExplainer/settings.json
(PCE_DATA_DIR overrides the folder, which the tests use.)

The API key is only ever read here and in explain/llm.py. It is never logged and never
sent to the browser: the UI only sees `mask_key()` (••••abcd).
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from datetime import date
from pathlib import Path

APP_NAME = "PriceChangeExplainer"
MODELS = ["gpt-6-luna", "gpt-5.6-luna"]
DEFAULT_MODEL = MODELS[0]


def _load_dotenv() -> None:
    if getattr(sys, "frozen", False):  # the installed app never reads a .env
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    root = Path(__file__).resolve().parents[2]
    load_dotenv(root / ".env", override=False)


def data_dir() -> Path:
    if os.getenv("PCE_DATA_DIR"):
        d = Path(os.environ["PCE_DATA_DIR"]).expanduser()
    elif sys.platform == "win32":
        d = Path(os.getenv("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_NAME
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        d = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings_path() -> Path:
    return data_dir() / "settings.json"


def app_root() -> Path:
    """Folder holding bundled resources (sample_data, prompts) in dev and in the installed app."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def sample_dirs() -> tuple[Path, Path]:
    root = app_root() / "sample_data"
    return root / "exports", root / "company_files"


@dataclass
class Settings:
    llm_api_key: str = ""
    llm_model: str = DEFAULT_MODEL
    llm_base_url: str = ""
    llm_timeout_s: float = 30.0
    llm_retries: int = 2
    export_dir: str = ""
    company_dir: str = ""
    use_sample: bool = False
    costing_date: str = ""  # empty = read from the costed BOM header
    log_dir: str = ""
    setup_done: bool = False

    ENV = {"llm_api_key": "LLM_API_KEY", "llm_model": "LLM_MODEL", "llm_base_url": "LLM_BASE_URL",
           "llm_timeout_s": "LLM_TIMEOUT_S", "llm_retries": "LLM_RETRIES", "export_dir": "EXPORT_DIR",
           "company_dir": "COMPANY_DIR", "use_sample": "USE_SAMPLE", "costing_date": "COSTING_DATE",
           "log_dir": "LOG_DIR"}

    # ------------------------------------------------------------------ derived
    @property
    def folders(self) -> tuple[Path, Path]:
        if self.use_sample:
            return sample_dirs()
        if not (self.export_dir.strip() and self.company_dir.strip()):
            return Path("/nonexistent-export-folder"), Path("/nonexistent-company-folder")
        return Path(self.export_dir).expanduser(), Path(self.company_dir).expanduser()

    @property
    def costing_date_override(self) -> date | None:
        return date.fromisoformat(self.costing_date) if self.costing_date else None

    @property
    def logs(self) -> Path:
        d = Path(self.log_dir).expanduser() if self.log_dir else (
            app_root() / "logs" if not getattr(sys, "frozen", False) else data_dir() / "logs")
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def has_key(self) -> bool:
        return bool(self.llm_api_key.strip())

    @property
    def ready(self) -> bool:
        """Enough to show answers (the key is optional: without it the answer comes without AI)."""
        exp, com = self.folders
        return exp.is_dir() and com.is_dir()

    def public(self) -> dict:
        """What the browser may see: never the key itself."""
        d = asdict(self)
        d["llm_api_key"] = mask_key(self.llm_api_key)
        return d


def mask_key(key: str) -> str:
    key = (key or "").strip()
    return "" if not key else "••••" + key[-4:]


def _coerce(name: str, value):
    typ = {f.name: f.type for f in fields(Settings)}[name]
    if typ == "bool":
        return value if isinstance(value, bool) else str(value).strip().lower() in {"1", "true", "yes", "y"}
    if typ == "int":
        return int(value)
    if typ == "float":
        return float(value)
    return str(value)


def load() -> Settings:
    """settings.json, then environment variables on top (env wins)."""
    _load_dotenv()
    s = Settings()
    p = settings_path()
    if p.is_file():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            saved = {}
        for f in fields(Settings):
            if f.name in saved:
                try:
                    setattr(s, f.name, _coerce(f.name, saved[f.name]))
                except (TypeError, ValueError):
                    pass
    env_used = False
    for name, var in Settings.ENV.items():
        if os.getenv(var):
            setattr(s, name, _coerce(name, os.environ[var]))
            env_used = env_used or name in ("export_dir", "company_dir", "use_sample")
    if env_used and s.ready:
        s.setup_done = True  # a developer with a filled-in .env skips the pop-up
    if s.llm_model not in MODELS and not s.llm_base_url:
        s.llm_model = DEFAULT_MODEL
    return s


def save(s: Settings) -> Path:
    p = settings_path()
    data = asdict(s)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if sys.platform != "win32":
        os.chmod(tmp, 0o600)  # the key is in here: owner only
    tmp.replace(p)
    return p
