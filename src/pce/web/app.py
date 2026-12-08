"""FastAPI routes (task 2.7) and the first-run pop-up / settings (task 2.8).

Security:
- the server binds to 127.0.0.1 only; requests from any other address, or with a Host
  header that is not 127.0.0.1/localhost, are refused (blocks DNS rebinding)
- every POST needs the CSRF token of this run (form field or X-CSRF-Token header)
- Jinja auto-escapes all HTML, so supplier text is shown as text
- strict security headers; no CDN, no inline script
- the API key never goes to the browser, only ••••abcd
"""
from __future__ import annotations

import secrets
import subprocess
import sys
import tempfile
import threading
from decimal import Decimal
from importlib import resources
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import config
from ..clean.issues import IssueLog
from ..explain.llm import PROMPT_VERSION
from ..explain.pipeline import explain, test_key
from ..explain.schema import Answer
from ..model import store
from ..model.build import DataError, check_folders
from ..service import ProductError, analyse_product, products

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
UPLOAD_TYPES = {".csv", ".txt", ".xlsx"}
UPLOAD_MAX_BYTES = 5 * 1024 * 1024


class State:
    def __init__(self, settings_loader=config.load, client_factory=None):
        self.load_settings = settings_loader
        self.settings = settings_loader()
        self.csrf = secrets.token_urlsafe(24)
        self.answers: dict[tuple, Answer] = {}
        self.client_factory = client_factory  # tests inject a fake LLM here
        self.key_rejected = False
        self.lock = threading.Lock()

    def dataset(self):
        exp, com = self.settings.folders
        cache = config.data_dir() / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        return store.get_dataset(exp, com, cache)


def _money(x, places=4, sign=False):
    if x is None:
        return ""
    x = Decimal(x)
    return f"{x:+,.{places}f}" if sign else f"{x:,.{places}f}"


def _pct(x, places=1):
    return "" if x is None else f"{Decimal(x):+.{places}f}%"


def create_app(state: State | None = None) -> FastAPI:
    st = state or State()
    app = FastAPI(title="Price Change Explainer", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.pce = st
    web = resources.files("pce.web")
    templates = Jinja2Templates(directory=str(web / "templates"))
    templates.env.autoescape = True
    templates.env.filters["money"] = _money
    templates.env.filters["pct"] = _pct
    templates.env.globals["prompt_version"] = PROMPT_VERSION
    app.mount("/static", StaticFiles(directory=str(web / "static")), name="static")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        client = request.client.host if request.client else ""
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if client not in {"127.0.0.1", "::1", "testclient"} or host not in ALLOWED_HOSTS | {"testserver"}:
            return Response("Only available on this computer.", status_code=403)
        # POSTs carry the token in a header (fetch); the one plain form (/check-file) checks its
        # hidden field in the route, because reading the body here would consume the upload
        if request.method == "POST" and request.url.path != "/check-file":
            if not _token_ok(request.headers.get("x-csrf-token"), st.csrf):
                return Response(EXPIRED, status_code=403)
        resp = await call_next(request)
        resp.headers.update({
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:;"
                                       " frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        })
        return resp

    def page(request: Request, name: str, **ctx):
        ctx.update(request=request, csrf=st.csrf, settings=st.settings.public(), key_rejected=st.key_rejected,
                   has_key=st.settings.has_key)
        return templates.TemplateResponse(request, name, ctx)

    def needs_setup() -> bool:
        return not st.settings.setup_done or not st.settings.ready

    # ------------------------------------------------------------------ pages
    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        if needs_setup():
            return RedirectResponse("/setup", status_code=303)
        try:
            ds = st.dataset()
        except DataError as e:
            return page(request, "error.html", title="The data folders cannot be used", message=str(e),
                        action=("/settings", "Change folders"))
        sev = ds.issues.severity.value_counts().to_dict() if len(ds.issues) else {}
        return page(request, "home.html", products=products(ds), meta=ds.meta, issues=len(ds.issues), sev=sev,
                    sample=st.settings.use_sample)

    @app.get("/go")
    def go(pid: str = ""):
        return RedirectResponse(f"/product/{pid}" if pid.isdigit() else "/", status_code=303)

    @app.get("/product/{pid}", response_class=HTMLResponse)
    def product(request: Request, pid: str):
        if needs_setup():
            return RedirectResponse("/setup", status_code=303)
        if not pid.isdigit() or len(pid) > 12:
            return page(request, "error.html", title="Unknown product", message="Choose a product from the list.",
                        action=("/", "Back"))
        try:
            ds = st.dataset()
            a = analyse_product(ds, pid)
        except (DataError, ProductError) as e:
            return page(request, "error.html", title="This product cannot be compared", message=str(e),
                        action=("/", "Back"))
        items = sorted(a.items, key=lambda i: (-abs(i.change.contribution), i.change.item_no))
        return page(request, "product.html", a=a, items=items, products=products(ds), pid=pid)

    @app.get("/product/{pid}/answer", response_class=HTMLResponse)
    def answer(request: Request, pid: str, fresh: int = 0):
        try:
            ds = st.dataset()
            a = analyse_product(ds, pid)
        except (DataError, ProductError) as e:
            return HTMLResponse(f'<p class="error">{_esc(str(e))}</p>')
        s = st.settings
        key = (ds.meta.get("fingerprint"), pid, s.llm_model, PROMPT_VERSION, s.has_key)
        with st.lock:
            ans = None if fresh else st.answers.get(key)
        if ans is None:
            client = st.client_factory() if st.client_factory else None
            ans = explain(a, s, client)
            if ans.mode == "fallback" and "rejected" in ans.fallback_reason:
                st.key_rejected = True
            elif ans.mode == "ai":
                st.key_rejected = False
            if ans.mode == "ai" or not s.has_key:
                with st.lock:
                    st.answers[key] = ans
        return page(request, "answer.html", a=a, ans=ans, pid=pid)

    @app.get("/source/{pid}/{sid}", response_class=HTMLResponse)
    def source(request: Request, pid: str, sid: str):
        try:
            a = analyse_product(st.dataset(), pid)
        except (DataError, ProductError) as e:
            return page(request, "error.html", title="Not found", message=str(e), action=("/", "Back"))
        e = a.sources.get(sid.upper())
        if e is None:
            return page(request, "error.html", title="Unknown source", message=f"{sid} is not a source of {pid}.",
                        action=(f"/product/{pid}", "Back"))
        return page(request, "source.html", a=a, e=e, pid=pid)

    @app.get("/issues", response_class=HTMLResponse)
    def issues(request: Request, severity: str = "", code: str = ""):
        if needs_setup():
            return RedirectResponse("/setup", status_code=303)
        try:
            ds = st.dataset()
        except DataError as e:
            return page(request, "error.html", title="The data folders cannot be used", message=str(e),
                        action=("/settings", "Change folders"))
        df = ds.issues
        codes = df.code.value_counts().to_dict() if len(df) else {}
        if severity:
            df = df[df.severity == severity]
        if code:
            df = df[df.code == code]
        rows = df.fillna("").to_dict("records")
        return page(request, "issues.html", rows=rows, codes=codes, severity=severity, code=code, total=len(ds.issues))

    # ------------------------------------------------------------------ setup / settings
    @app.get("/setup", response_class=HTMLResponse)
    def setup(request: Request):
        if st.settings.setup_done and st.settings.ready and not st.key_rejected:
            return RedirectResponse("/settings", status_code=303)
        return page(request, "setup.html", first_run=True, models=config.MODELS)

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request):
        return page(request, "setup.html", first_run=not st.settings.setup_done, models=config.MODELS)

    @app.post("/setup/test-key")
    def setup_test_key(api_key: str = Form(""), model: str = Form(config.DEFAULT_MODEL)):
        key = api_key.strip() or st.settings.llm_api_key  # blank = test the saved key
        if model not in config.MODELS:
            return JSONResponse({"ok": False, "message": "Unknown model."})
        ok, msg = test_key(st.settings, key, model, st.settings.llm_base_url)
        return JSONResponse({"ok": ok, "message": msg, "masked": config.mask_key(key) if ok else ""})

    @app.post("/setup/check-folders")
    def setup_check(export_dir: str = Form(""), company_dir: str = Form(""), use_sample: str = Form("")):
        if use_sample:
            exp, com = config.sample_dirs()
        else:
            exp, com = _folder(export_dir), _folder(company_dir)
        return JSONResponse(check_folders(exp, com))

    @app.post("/setup/browse")
    def setup_browse():
        return JSONResponse({"path": pick_folder()})

    @app.post("/setup/save")
    def setup_save(api_key: str = Form(""), model: str = Form(config.DEFAULT_MODEL), export_dir: str = Form(""),
                   company_dir: str = Form(""), use_sample: str = Form(""), key_tested: str = Form(""),
                   skip_ai: str = Form("")):
        s = st.settings
        new_key = api_key.strip()
        if model not in config.MODELS:
            return JSONResponse({"ok": False, "message": "Unknown model."}, status_code=400)
        if new_key and not key_tested:
            return JSONResponse({"ok": False, "message": "Test the key first."}, status_code=400)
        if not new_key and not s.has_key and not skip_ai:
            return JSONResponse({"ok": False, "message": "Enter and test an API key, or tick 'Continue without AI'."},
                                status_code=400)
        exp, com = config.sample_dirs() if use_sample else (_folder(export_dir), _folder(company_dir))
        chk = check_folders(exp, com)
        if not (chk["export_ok"] and chk["company_ok"]):
            return JSONResponse({"ok": False, "message": "Folders: " + chk["export_msg"] + " " + chk["company_msg"]},
                                status_code=400)
        if new_key:
            s.llm_api_key = new_key
        s.llm_model = model
        s.use_sample = bool(use_sample)
        if not use_sample:
            s.export_dir, s.company_dir = str(exp), str(com)
        s.setup_done = True
        config.save(s)
        st.key_rejected = False
        st.answers.clear()
        return JSONResponse({"ok": True, "redirect": "/"})

    # ------------------------------------------------------------------ check a file (upload rules)
    @app.get("/check-file", response_class=HTMLResponse)
    def check_file_page(request: Request):
        return page(request, "check_file.html", result=None)

    @app.post("/check-file", response_class=HTMLResponse)
    async def check_file(request: Request, file: UploadFile = File(...), csrf: str = Form("")):
        if not _token_ok(csrf, st.csrf):
            return Response(EXPIRED, status_code=403)
        result = await _check_upload(file)
        return page(request, "check_file.html", result=result)

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


EXPIRED = "This form has expired. Reload the page and try again."


def _token_ok(token, expected: str) -> bool:
    return bool(token) and secrets.compare_digest(str(token), expected)


def _folder(text: str) -> Path | None:
    text = (text or "").strip()
    return Path(text).expanduser() if text else None


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


async def _check_upload(file: UploadFile) -> dict:
    """Read one uploaded file with the matching parser, in a temp folder. The data folders are
    never written to. Only .csv/.txt/.xlsx, at most 5 MB; a broken file gives a message."""
    from ..ingest import oldbom, pricelist, sap_csv, se16
    name = Path(file.filename or "").name
    ext = Path(name).suffix.lower()
    if ext not in UPLOAD_TYPES:
        return {"ok": False, "name": name, "message": "Only .csv, .txt and .xlsx files are accepted."}
    data = await file.read(UPLOAD_MAX_BYTES + 1)
    if len(data) > UPLOAD_MAX_BYTES:
        return {"ok": False, "name": name, "message": "The file is larger than 5 MB."}
    if ext == ".xlsx" and not data.startswith(b"PK"):
        return {"ok": False, "name": name, "message": "This is not a real .xlsx file (it may be renamed or damaged)."}
    issues = IssueLog()
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / name
        p.write_bytes(data)
        try:
            if name.upper() == sap_csv.BOM_FILE.upper():
                n, what = len(sap_csv.read_bom(Path(tmp), issues)), "SAP BOM lines"
            elif name.upper() == sap_csv.COSTED_FILE.upper():
                n, what = len(sap_csv.read_costed_bom(Path(tmp), issues)[0]), "costed BOM lines"
            elif name.upper() == sap_csv.CONDITIONS_FILE.upper():
                n, what = len(sap_csv.read_price_conditions(Path(tmp), issues)), "price conditions"
            elif name.upper() == se16.MARA.upper():
                n, what = len(se16.read_materials(Path(tmp))), "materials"
            elif name.upper() == se16.LFA1.upper():
                n, what = len(se16.read_vendors(Path(tmp))), "vendors"
            elif name.upper() == se16.TCURR.upper():
                n, what = len(se16.read_fx(Path(tmp))), "exchange rates"
            elif pricelist.FILE_RE.match(name):
                f = pricelist.read_price_list(p, issues)
                n, what = len(f.entries), f"price-list rows (layout {f.layout})"
            elif oldbom.FILE_RE.match(name):
                b = oldbom.read_old_bom(p, issues)
                n, what = len(b.lines), "old BOM items"
            else:
                return {"ok": False, "name": name, "message": "The file name does not match any file this tool reads "
                        "(SAP_EXPORT_*.csv, SE16_*.txt, PriceList_<item>_<NAME>.xlsx, OldBOM_FY<year>_<product>_<NAME>.xlsx)."}
        except Exception as e:  # any parser error becomes a message, never a crash
            return {"ok": False, "name": name, "message": f"The file could not be read: {e}"}
    return {"ok": True, "name": name, "message": f"Read {n} {what}.",
            "issues": [i.as_dict() for i in issues][:200]}


def pick_folder() -> str:
    """Native folder dialog, run as a child process (Tk must own the main thread)."""
    cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "pce"]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "folder.txt"
        try:
            subprocess.run(cmd + ["--pick-folder", str(out)], timeout=600, check=False)
            return out.read_text(encoding="utf-8").strip() if out.is_file() else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""
