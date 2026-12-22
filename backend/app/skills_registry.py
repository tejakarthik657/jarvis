"""Dynamic Skill Registry: Jarvis's hot-reloadable library of learned Python skills.

Every approved skill lives in DATA_DIR/skills/<name>.py (tracked by manifest.json) and runs inside an
isolated subprocess using DATA_DIR/skills_venv (never corrupts Jarvis's core backend venv).
Skills join agent.tool_specs() with the prefix `skill_` and hot-reload with zero server restart.
"""
from __future__ import annotations

import json
import logging
import os
import py_compile
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .config import settings

log = logging.getLogger("jarvis.skills")

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
PKG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-\[\]]*(?:[<>=!~]+[A-Za-z0-9._*,]+)?$")
SKILL_PREFIX = "skill_"
EXEC_TIMEOUT_S = 30
PIP_TIMEOUT_S = 180


def skills_dir() -> Path:
    d = settings.data_dir / "skills"
    d.mkdir(parents=True, exist_ok=True)
    return d


def manifest_path() -> Path:
    return skills_dir() / "manifest.json"


def venv_dir() -> Path:
    return settings.data_dir / "skills_venv"


def venv_python() -> Path:
    vd = venv_dir()
    return vd / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_venv() -> Path:
    """Create the isolated skills_venv once if needed (never modifies Jarvis's core venv)."""
    py = venv_python()
    if py.is_file():
        return py
    vd = venv_dir()
    vd.mkdir(parents=True, exist_ok=True)
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run([sys.executable, "-m", "venv", str(vd)], capture_output=True, text=True, timeout=120,
                       creationflags=creation)
    if r.returncode != 0 or not py.is_file():
        raise RuntimeError(f"Could not create skills_venv: {(r.stderr or r.stdout)[:300]}")
    return py


def _load_manifest() -> dict[str, dict]:
    p = manifest_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_manifest(data: dict[str, dict]) -> None:
    manifest_path().write_text(json.dumps(data, indent=2), encoding="utf-8")


def validate_name(name: str) -> str:
    n = (name or "").strip().lower().removeprefix(SKILL_PREFIX)
    if not NAME_RE.fullmatch(n):
        raise ValueError(f"Invalid skill name {name!r}: use 3-41 lowercase letters, digits, or underscores starting with a letter.")
    return n


def validate_packages(packages: list[str] | None) -> list[str]:
    out = []
    for raw in packages or []:
        p = (raw or "").strip()
        if not p:
            continue
        if not PKG_RE.fullmatch(p):
            raise ValueError(f"Unsafe or invalid PyPI package specifier: {p!r}")
        out.append(p)
    return out[:8]


def install_packages(packages: list[str]) -> dict:
    """Install approved PyPI packages into the isolated skills_venv only."""
    clean = validate_packages(packages)
    if not clean:
        return {"ok": True, "installed": [], "output": "No extra packages needed."}
    py = ensure_venv()
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run([str(py), "-m", "pip", "install", "--quiet", *clean],
                       capture_output=True, text=True, timeout=PIP_TIMEOUT_S, creationflags=creation)
    if r.returncode != 0:
        return {"ok": False, "installed": [], "error": (r.stderr or r.stdout)[:600]}
    return {"ok": True, "installed": clean, "output": f"Installed {', '.join(clean)} into skills_venv."}


_RUNNER = r"""
import importlib.util, json, sys
path = sys.argv[1]
args = json.loads(sys.stdin.read() or "{}")
spec = importlib.util.spec_from_file_location("jarvis_skill", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
if not hasattr(mod, "run") or not callable(mod.run):
    raise RuntimeError("Skill must define a callable `run(**kwargs)` function.")
res = mod.run(**args)
print("__JARVIS_RESULT__" + json.dumps(res, ensure_ascii=False, default=str))
"""


def compile_check(path: Path) -> tuple[bool, str]:
    try:
        py_compile.compile(str(path), doraise=True)
        return True, ""
    except py_compile.PyCompileError as e:
        return False, str(e)[:400]


def run_skill_file(path: Path, args: dict[str, Any] | None = None, *, timeout: float = EXEC_TIMEOUT_S,
                   use_venv: bool = True) -> dict:
    """Execute a skill file in an isolated subprocess with bounded timeout."""
    if not path.is_file():
        return {"ok": False, "error": f"Skill file not found: {path.name}"}
    ok, err = compile_check(path)
    if not ok:
        return {"ok": False, "error": f"Syntax error: {err}"}
    py = str(venv_python()) if (use_venv and venv_python().is_file()) else sys.executable
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    t0 = time.perf_counter()
    try:
        r = subprocess.run([py, "-c", _RUNNER, str(path)], input=json.dumps(args or {}),
                           capture_output=True, text=True, timeout=timeout, creationflags=creation)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Skill timed out after {timeout:.0f}s", "ms": int((time.perf_counter() - t0) * 1000)}
    ms = int((time.perf_counter() - t0) * 1000)
    if r.returncode != 0:
        return {"ok": False, "error": (r.stderr or r.stdout or "non-zero exit")[-600:], "exit_code": r.returncode, "ms": ms}
    marker = "__JARVIS_RESULT__"
    idx = (r.stdout or "").rfind(marker)
    if idx < 0:
        return {"ok": True, "result": (r.stdout or "").strip()[:2000], "exit_code": 0, "ms": ms}
    raw = r.stdout[idx + len(marker):].strip()
    try:
        return {"ok": True, "result": json.loads(raw), "exit_code": 0, "ms": ms}
    except json.JSONDecodeError:
        return {"ok": True, "result": raw[:2000], "exit_code": 0, "ms": ms}


def save_skill(name: str, description: str, code: str, *, schema: dict | None = None,
               packages: list[str] | None = None, test_args: dict | None = None,
               enabled: bool = True, run_smoke_test: bool = True) -> dict:
    """Validate, optionally smoke-test, persist, and hot-register a learned skill."""
    clean = validate_name(name)
    pkgs = validate_packages(packages)
    if "def run(" not in code:
        return {"ok": False, "error": "Skill code must define `def run(...):`."}
    target = skills_dir() / f"{clean}.py"
    tmp = skills_dir() / f".{clean}.tmp.py"
    tmp.write_text(code, encoding="utf-8")
    ok, err = compile_check(tmp)
    if not ok:
        tmp.unlink(missing_ok=True)
        return {"ok": False, "error": f"Syntax error: {err}"}
    test_res: dict = {"ok": True, "skipped": not run_smoke_test}
    if run_smoke_test:
        test_res = run_skill_file(tmp, test_args or {}, timeout=EXEC_TIMEOUT_S)
        if not test_res.get("ok"):
            tmp.unlink(missing_ok=True)
            return {"ok": False, "error": f"Smoke test failed: {test_res.get('error')}", "test": test_res}
    tmp.replace(target)
    manifest = _load_manifest()
    manifest[clean] = {
        "name": clean,
        "tool_name": f"{SKILL_PREFIX}{clean}",
        "description": (description or f"Custom skill: {clean}").strip()[:400],
        "schema": schema or {"type": "object", "properties": {}},
        "packages": pkgs,
        "test_args": test_args or {},
        "enabled": bool(enabled),
        "last_test_ok": bool(test_res.get("ok")),
        "created_at": manifest.get(clean, {}).get("created_at") or time.time(),
        "updated_at": time.time(),
    }
    _save_manifest(manifest)
    log.info("Registered skill %s (enabled=%s, pkgs=%s)", clean, enabled, pkgs)
    return {"ok": True, "skill": manifest[clean], "test": test_res}


def list_skills() -> list[dict]:
    manifest = _load_manifest()
    return sorted(manifest.values(), key=lambda x: x.get("updated_at", 0), reverse=True)


def get_skill(name: str) -> dict | None:
    try:
        clean = validate_name(name)
    except ValueError:
        return None
    return _load_manifest().get(clean)


def set_enabled(name: str, enabled: bool) -> dict | None:
    clean = validate_name(name)
    manifest = _load_manifest()
    if clean not in manifest:
        return None
    manifest[clean]["enabled"] = bool(enabled)
    manifest[clean]["updated_at"] = time.time()
    _save_manifest(manifest)
    return manifest[clean]


def delete_skill(name: str) -> bool:
    clean = validate_name(name)
    manifest = _load_manifest()
    existed = clean in manifest
    manifest.pop(clean, None)
    _save_manifest(manifest)
    (skills_dir() / f"{clean}.py").unlink(missing_ok=True)
    return existed


def smoke_test(name: str, args: dict | None = None) -> dict:
    clean = validate_name(name)
    manifest = _load_manifest()
    meta = manifest.get(clean)
    if not meta:
        return {"ok": False, "error": f"Unknown skill: {clean}"}
    res = run_skill_file(skills_dir() / f"{clean}.py", args if args is not None else meta.get("test_args") or {})
    meta["last_test_ok"] = bool(res.get("ok"))
    meta["updated_at"] = time.time()
    _save_manifest(manifest)
    return res


def has(tool_name: str) -> bool:
    if not (tool_name or "").startswith(SKILL_PREFIX):
        return False
    meta = get_skill(tool_name)
    return bool(meta and meta.get("enabled"))


def specs() -> dict[str, dict]:
    """Return all enabled skills in agent.tool_specs() format."""
    out: dict[str, dict] = {}
    for meta in list_skills():
        if not meta.get("enabled"):
            continue
        out[meta["tool_name"]] = {
            "description": f"[Learned skill] {meta['description']}"[:500],
            "schema": meta.get("schema") or {"type": "object", "properties": {}},
            "readonly": False,
        }
    return out


def call(tool_name: str, args: dict[str, Any] | None = None) -> str:
    clean = validate_name(tool_name)
    meta = _load_manifest().get(clean)
    if not meta or not meta.get("enabled"):
        return json.dumps({"ok": False, "error": f"Skill '{clean}' is not enabled or does not exist."})
    res = run_skill_file(skills_dir() / f"{clean}.py", args or {})
    return json.dumps(res, ensure_ascii=False, default=str)
