"""Evidence Verifier: require concrete proof before Jarvis claims a task succeeded."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def verify_file(path: str | Path, *, min_bytes: int = 1) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "evidence": f"File missing: {p}"}
    size = p.stat().st_size
    if size < min_bytes:
        return {"ok": False, "evidence": f"File too small ({size} bytes): {p}"}
    return {"ok": True, "evidence": f"Verified {p.name} ({size} bytes)", "path": str(p), "bytes": size}


def verify_skill_result(res: dict) -> dict[str, Any]:
    if not isinstance(res, dict):
        return {"ok": False, "evidence": "Invalid skill result payload"}
    if not res.get("ok"):
        return {"ok": False, "evidence": str(res.get("error") or "Skill returned ok=False")[:240]}
    code = res.get("exit_code", 0)
    if code != 0:
        return {"ok": False, "evidence": f"Non-zero exit code: {code}"}
    return {"ok": True, "evidence": f"Smoke test passed (exit 0, {res.get('ms', 0)} ms)"}


def verify_tool_outcome(name: str, raw_result: str, ok: bool) -> dict[str, Any]:
    """Lightweight evidence check for any tool call before synthesis."""
    if not ok:
        return {"ok": False, "evidence": f"{name} failed: {(raw_result or '')[:180]}"}
    low = (raw_result or "").lower()
    if '"status": "failed"' in low or '"ok": false' in low or '"error":' in low:
        return {"ok": False, "evidence": f"{name} reported failure inside payload"}
    if name == "pc_filesystem" and os.name == "nt":
        return {"ok": True, "evidence": f"{name} completed"}
    return {"ok": True, "evidence": f"{name} succeeded"}
