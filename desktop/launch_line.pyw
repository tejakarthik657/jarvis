"""Line app launcher (what the Line desktop / Start menu shortcut runs). No console windows.

1. If the backend is not answering on http://127.0.0.1:<PORT>/health, start it hidden (backend/.venv, logs in backend/data/).
2. Wait for it, then show Line bar (the backend starts it in the top-right corner).
Opening the app again while Line runs just brings the bar back.
"""
import json
import os
import pathlib
import subprocess
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
PORT = os.getenv("PORT", "8080")
BASE = f"http://127.0.0.1:{PORT}"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _read_token() -> str:
    tok = os.getenv("APP_TOKEN", "").strip()
    if tok:
        return tok
    env_file = ROOT / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if line.startswith("APP_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def healthy() -> bool:
    try:
        with urllib.request.urlopen(f"{BASE}/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def start_backend() -> None:
    logs = BACKEND / "data"
    logs.mkdir(parents=True, exist_ok=True)
    python = BACKEND / ".venv" / "Scripts" / "python.exe"     # not pythonw: the firewall lets python.exe take the phone's connections
    subprocess.Popen([str(python), "-m", "app.main"], cwd=BACKEND, creationflags=HIDDEN,
                     stdin=subprocess.DEVNULL, stdout=open(logs / "line_app.out.log", "ab"),
                     stderr=open(logs / "line_app.err.log", "ab"))


def show_bar() -> None:
    tok = _read_token()
    headers = {"content-type": "application/json", **({"X-Equal-Token": tok} if tok else {})}
    req = urllib.request.Request(f"{BASE}/api/v1/line", data=json.dumps({"visible": True}).encode(), method="PUT",
                                 headers=headers)
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass                                  # the backend also opens the bar by itself at startup


def main() -> None:
    if not healthy():
        start_backend()
        for _ in range(120):                  # first start loads models: allow up to 2 minutes
            if healthy():
                break
            time.sleep(1)
    show_bar()


if __name__ == "__main__":
    main()
