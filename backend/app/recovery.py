"""Self-healing failure classifier, Strategy-B advisor, and fast local Ollama availability probe.

Replaces opaque 'All workers failed' messages with structured diagnosis and bounded fallback routing.
Local Ollama (`qwen2.5-coder:3b`) is NEVER used on the voice/chat hot path — only as a zero-rate-limit
last-resort fallback for drafting Python skill code when cloud APIs hit 429 or are offline.
"""
from __future__ import annotations

import os
import re
import socket

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "127.0.0.1")
OLLAMA_PORT = int(os.getenv("OLLAMA_PORT", "11434"))
OLLAMA_CODER_MODEL = os.getenv("OLLAMA_CODER_MODEL", "qwen2.5-coder:3b")


def classify_error(err: str | BaseException) -> dict:
    """Return {kind, retryable, strategy, message} for a tool or worker error."""
    text = f"{type(err).__name__}: {err}" if isinstance(err, BaseException) else str(err or "")
    low = text.lower()
    if any(k in low for k in ("429", "rate limit", "ratelimit", "too many requests", "tpm")):
        return {"kind": "rate_limit", "retryable": True, "strategy": "switch_model_bucket",
                "message": "Model rate limit hit — switching to alternate model bucket."}
    if any(k in low for k in ("503", "temporarily", "overloaded", "unavailable")):
        return {"kind": "transient", "retryable": True, "strategy": "fallback_provider",
                "message": "Upstream service temporarily unavailable — trying fallback."}
    if any(k in low for k in ("no such tool", "modulenotfounderror", "no module named", "importerror")):
        return {"kind": "missing_tool", "retryable": False, "strategy": "build_skill",
                "message": "Missing tool or Python library — can build an isolated skill after your approval."}
    if any(k in low for k in ("accessibility", "permission", "phone hands", "not allowed", "403", "unauthorized")):
        return {"kind": "permission_needed", "retryable": False, "strategy": "ask_user_once",
                "message": "Needs an explicit user permission or sign-in."}
    if any(k in low for k in ("couldn't find an app", "not_found", "app not found")):
        return {"kind": "app_not_found", "retryable": True, "strategy": "try_web_fallback",
                "message": "Desktop app not found — checking official web version."}
    if any(k in low for k in ("element not found", "no matching element", "could not locate")):
        return {"kind": "ui_miss", "retryable": True, "strategy": "escalate_vision",
                "message": "UI label not found — escalating to screen vision snapshot."}
    if any(k in low for k in ("timed out", "timeout", "deadline")):
        return {"kind": "timeout", "retryable": False, "strategy": "report_honestly",
                "message": "Operation timed out."}
    return {"kind": "unknown", "retryable": False, "strategy": "report_honestly", "message": text[:200]}


def ollama_available(timeout: float = 0.25) -> bool:
    """Fast TCP probe (<250ms): True only when local Ollama daemon is listening on port 11434."""
    try:
        with socket.create_connection((OLLAMA_HOST, OLLAMA_PORT), timeout=timeout):
            return True
    except OSError:
        return False


def ollama_base_url() -> str:
    return f"http://{OLLAMA_HOST}:{OLLAMA_PORT}/v1"


def should_build_skill(goal: str) -> bool:
    """Quick hint when a request asks for file conversion, custom parsing, image/PDF/Excel generation, etc."""
    return bool(re.search(
        r"\b(?:convert|pdf|excel|xlsx|csv|qr code|chart|plot|resize image|watermark|compress|zip|unzip|merge pdf|split pdf|json to|xml to|scrape table)\b",
        goal or "", re.I,
    ))
