"""Which devices are using this server's access token.

The token is one shared secret, so the server cannot tell people apart by it. This registry records each browser or app that
presents it: a random id the page keeps (header X-Equal-Client), or when there is none a fingerprint of address and browser
name. It shows who has the key (first seen, last seen, how often), so a stranger who scanned a code shows up, and the owner can
sign everyone out by changing the token (deploy/publish.py --rotate-token)."""

from __future__ import annotations

import hashlib
import re
import time

from fastapi import Request

from . import db

_ready = False
_last_write: dict[str, float] = {}
THROTTLE_S = 30


def _ensure() -> None:
    global _ready
    if not _ready:
        db.execute("CREATE TABLE IF NOT EXISTS clients (id TEXT PRIMARY KEY, label TEXT, ip TEXT, ua TEXT, "
                   "first_seen REAL, last_seen REAL, requests INTEGER DEFAULT 0)")
        _ready = True


def _ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return (forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "")) or "unknown"


def client_id(request: Request) -> str:
    given = re.sub(r"[^A-Za-z0-9_-]", "", request.headers.get("x-equal-client", ""))[:40]
    if given:
        return "c_" + given
    return "f_" + hashlib.sha256((_ip(request) + "|" + request.headers.get("user-agent", "")).encode()).hexdigest()[:12]


def label(request: Request) -> str:
    ua = request.headers.get("user-agent", "")
    surface = request.headers.get("x-equal-surface", "")
    if surface == "line":
        return "PC bar (Jarvis bar)"
    if "; wv)" in ua and "Android" in ua:
        model = re.search(r"Android [\d.]+; ([^;)]+)", ua)
        return "Android app" + (f" ({model.group(1).strip()})" if model else "")
    os_name = ("Android phone" if "Android" in ua else "iPhone" if "iPhone" in ua else "Windows PC" if "Windows" in ua
               else "Mac" if "Macintosh" in ua else "Linux" if "Linux" in ua else "Device")
    browser = ("Edge" if "Edg/" in ua else "Firefox" if "Firefox/" in ua else "Chrome-based browser" if "Chrome/" in ua
               else "Safari" if "Safari/" in ua else "")
    return f"{os_name}, {browser}".strip(", ")


def touch(request: Request) -> None:
    """Called for every request that passed the token check. Cheap: a write at most every 30 s per device."""
    try:
        cid, now = client_id(request), time.time()
        if now - _last_write.get(cid, 0) < THROTTLE_S:
            return
        _last_write[cid] = now
        _ensure()
        row = db.get("clients", "id", cid)
        if row:
            db.update("clients", "id", cid, {"last_seen": now, "requests": (row["requests"] or 0) + 1, "ip": _ip(request)})
        else:
            db.insert("clients", {"id": cid, "label": label(request), "ip": _ip(request),
                                  "ua": request.headers.get("user-agent", "")[:200], "first_seen": now, "last_seen": now, "requests": 1})
    except Exception:
        pass                                                   # bookkeeping must never break a request


def listing(request: Request | None = None, active_s: int = 120) -> list[dict]:
    _ensure()
    me = client_id(request) if request is not None else ""
    now = time.time()
    return [{"id": r["id"], "label": r["label"], "ip": r["ip"], "first_seen": r["first_seen"], "last_seen": r["last_seen"],
             "requests": r["requests"], "active": now - r["last_seen"] < active_s, "you": r["id"] == me}
            for r in db.query("SELECT * FROM clients ORDER BY last_seen DESC LIMIT 100")]
