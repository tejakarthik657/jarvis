"""Builder Worker: lets Jarvis safely upgrade its own abilities with new Python skills.

Flow:
  1. Reuse an existing skill in skills_registry if one already covers the request.
  2. Draft a minimal Python skill (via Groq -> OpenRouter -> local Ollama qwen2.5-coder:3b fallback).
  3. Show an EXPLICIT Approval Card (name, exact PyPI packages, full source code preview). Silence = cancel.
  4. On Approve: install packages into isolated DATA_DIR/skills_venv, run py_compile + 30s smoke test.
  5. Only if the smoke test passes with exit code 0, register it into skills_registry (hot-reload, no restart!).
"""
from __future__ import annotations

import json
import logging
import re

from .. import approvals, recovery, skills_registry, verifier
from ..config import settings

log = logging.getLogger("jarvis.builder")

_CODE_PROMPT = """Write a minimal, safe, self-contained Python skill for Jarvis.
Requirements:
- Define `def run(**kwargs):` (or typed keyword arguments) that returns a JSON-serializable dict `{"ok": True, ...}`.
- Return ONLY a JSON object with keys:
  {"name": "snake_case_name", "description": "short one-line summary", "packages": ["optional-pypi-pkg"], "schema": {"type": "object", "properties": {...}}, "test_args": {...}, "code": "python source"}
- Keep code short (<80 lines), standard library preferred, NO destructive OS/registry/network-exfiltration code.
- If a file is created, return its path and verify it exists.
"""


def _extract_json(text: str) -> dict:
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    if m:
        raw = m.group(1)
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        return json.loads(raw[start : end + 1])
    return json.loads(raw)


async def draft_skill(goal: str) -> dict:
    """Draft a skill spec via primary LLM -> OpenRouter -> local Ollama qwen2.5-coder:3b (if running)."""
    from ..llm.openai_compat import OpenAICompatible

    candidates: list[OpenAICompatible] = []
    if settings.compat_api_key and settings.compat_base_url and settings.compat_smart_model:
        candidates.append(OpenAICompatible("compat", settings.compat_api_key, settings.compat_smart_model,
                                           settings.compat_fast_model or settings.compat_smart_model, settings.compat_base_url))
    if settings.vision_api_key and settings.vision_base_url and settings.vision_model:
        candidates.append(OpenAICompatible("compat", settings.vision_api_key, settings.vision_model,
                                           settings.vision_model, settings.vision_base_url))
    if recovery.ollama_available():
        candidates.append(OpenAICompatible("compat", "ollama", recovery.OLLAMA_CODER_MODEL,
                                           recovery.OLLAMA_CODER_MODEL, recovery.ollama_base_url()))

    last_err = "No model available to draft skill."
    messages = [{"role": "system", "content": _CODE_PROMPT}, {"role": "user", "content": f"Goal: {goal}"}]
    for p in candidates:
        try:
            resp = await p._get().chat.completions.create(model=p._smart, messages=messages, max_completion_tokens=1500)
            content = (resp.choices[0].message.content or "").strip()
            spec = _extract_json(content)
            spec["_drafted_by"] = p._smart
            return {"ok": True, "spec": spec}
        except Exception as e:
            last_err = f"{p._smart}: {type(e).__name__}: {str(e)[:180]}"
            log.warning("builder draft failed on %s", last_err)
    return {"ok": False, "error": last_err}


async def propose_and_install(name: str, description: str, code: str, *, packages: list[str] | None = None,
                              schema: dict | None = None, test_args: dict | None = None,
                              task_id: str | None = None, require_approval: bool = True) -> dict:
    """Validate, request explicit user Approval Card, install deps in skills_venv, smoke-test, and register."""
    try:
        clean = skills_registry.validate_name(name)
        pkgs = skills_registry.validate_packages(packages)
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    if require_approval:
        from ..groww import _anchor_task
        anchor = task_id or _anchor_task(f"Build skill {clean}")
        pkg_line = ", ".join(pkgs) if pkgs else "none (standard library only)"
        preview = code.strip()[:1200] + ("\n... (truncated)" if len(code) > 1200 else "")
        try:
            decision = await approvals.request(
                task_id=anchor,
                agent_id=None,
                kind="approval",
                action_type="skill.install",
                risk="high",
                title=f"Install new Jarvis skill “{clean}”?",
                target=f"Packages: {pkg_line}",
                payload={"skill": clean, "description": description, "packages": pkgs,
                         "message": f"{description}\n\nPackages (isolated skills_venv): {pkg_line}\n\n```python\n{preview}\n```"},
                options=[{"id": "approve", "label": "Approve & build"}, {"id": "deny", "label": "Cancel"}],
                timeout=120,
            )
            if not decision.get("approved") or decision.get("choice") == "deny":
                return {"ok": False, "error": "Skill installation declined by user."}
        except approvals.ApprovalRejected:
            return {"ok": False, "error": "Skill installation cancelled (no approval received)."}

    if pkgs:
        inst = skills_registry.install_packages(pkgs)
        if not inst.get("ok"):
            return {"ok": False, "error": f"Package install failed: {inst.get('error')}"}

    saved = skills_registry.save_skill(clean, description, code, schema=schema, packages=pkgs,
                                       test_args=test_args, enabled=True, run_smoke_test=True)
    if not saved.get("ok"):
        return saved
    check = verifier.verify_skill_result(saved.get("test") or {})
    if not check["ok"]:
        skills_registry.set_enabled(clean, False)
        return {"ok": False, "error": f"Verification failed: {check['evidence']}"}
    return {"ok": True, "skill": saved["skill"], "evidence": check["evidence"], "test": saved["test"]}
