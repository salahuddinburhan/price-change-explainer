"""Task 2.13 launcher: free port on 127.0.0.1, open the browser, stop when the window closes.

A small window says the tool is running, with 'Open in browser' and 'Stop'. Closing it
stops the server. Without a display (or with --no-window) it runs until Ctrl+C.
"""
from __future__ import annotations

import socket
import sys
import threading
import time
import urllib.request
import webbrowser

HOST = "127.0.0.1"


def free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOST, port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("no free port")


def _wait_until_up(url: str, seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url + "health", timeout=1) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.2)
    return False


def run(port: int | None = None, open_browser: bool = True, window: bool = True) -> None:
    import uvicorn

    from .web.app import create_app

    port = port or free_port()
    url = f"http://{HOST}:{port}/"
    # log_config=None: a windowed .exe has no console, uvicorn's default handlers would fail
    server = uvicorn.Server(uvicorn.Config(create_app(), host=HOST, port=port, log_level="warning",
                                           access_log=False, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    if not _wait_until_up(url):
        server.should_exit = True
        raise SystemExit("The server did not start.")
    if sys.stdout:  # None in the windowed .exe
        print(f"Price Change Explainer is running at {url}  (close the window or press Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        if window and _window(url):
            return
        while thread.is_alive():
            thread.join(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(5)


def _window(url: str) -> bool:
    """Blocks until the window is closed. False if no window could be shown."""
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:
        return False
    root.title("Price Change Explainer")
    root.resizable(False, False)
    tk.Label(root, text="Price Change Explainer is running.", font=("Segoe UI", 11, "bold")).pack(padx=24, pady=(18, 4))
    tk.Label(root, text=url, fg="#1f5fae").pack(padx=24)
    tk.Label(root, text="Close this window to stop it.", fg="#5d6778").pack(padx=24, pady=(4, 10))
    row = tk.Frame(root)
    row.pack(pady=(0, 16))
    tk.Button(row, text="Open in browser", command=lambda: webbrowser.open(url)).pack(side="left", padx=6)
    tk.Button(row, text="Stop", command=root.destroy).pack(side="left", padx=6)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
    return True


def pick_folder() -> str:
    """Used by `--pick-folder` (a child process) for the setup page's Browse button."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askdirectory(title="Choose a folder", mustexist=True)
    root.destroy()
    return path or ""
