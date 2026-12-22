import asyncio
import json
from pathlib import Path

from app import recovery, skills_registry, verifier
from app.agents import builder_agent
from app.config import settings


def test_skill_registry_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)

    # Bad name rejected
    try:
        skills_registry.validate_name("Bad Name!")
        assert False, "expected ValueError"
    except ValueError:
        pass

    # Unsafe package rejected
    try:
        skills_registry.validate_packages(["requests; rm -rf /"])
        assert False, "expected ValueError"
    except ValueError:
        pass

    # Syntax error rejected safely without saving
    bad = skills_registry.save_skill("broken_skill", "bad syntax", "def run(:\n  pass")
    assert not bad["ok"] and not skills_registry.get_skill("broken_skill")

    # Valid skill compiles, smoke-tests, persists, hot-loads into specs(), and runs
    code = (
        "def run(a=0, b=0):\n"
        "    return {'ok': True, 'sum': a + b}\n"
    )
    saved = skills_registry.save_skill(
        "add_numbers",
        "Add two numbers together",
        code,
        schema={"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}},
        test_args={"a": 2, "b": 3},
    )
    assert saved["ok"] and saved["test"]["result"] == {"ok": True, "sum": 5}
    assert "skill_add_numbers" in skills_registry.specs()

    out = json.loads(skills_registry.call("skill_add_numbers", {"a": 10, "b": 25}))
    assert out["ok"] and out["result"]["sum"] == 35

    # Disable removes from live specs
    skills_registry.set_enabled("add_numbers", False)
    assert "skill_add_numbers" not in skills_registry.specs()

    # Delete removes cleanly
    assert skills_registry.delete_skill("add_numbers")
    assert skills_registry.get_skill("add_numbers") is None


def test_recovery_error_classification():
    assert recovery.classify_error("HTTP 429 Too Many Requests")["strategy"] == "switch_model_bucket"
    assert recovery.classify_error("503 temporarily unavailable")["strategy"] == "fallback_provider"
    assert recovery.classify_error("ModuleNotFoundError: No module named 'pypdf'")["strategy"] == "build_skill"
    assert recovery.classify_error("Accessibility permission required")["strategy"] == "ask_user_once"
    assert recovery.classify_error("I couldn't find an app called foo")["strategy"] == "try_web_fallback"
    assert recovery.classify_error("Element not found on screen")["strategy"] == "escalate_vision"
    assert recovery.classify_error("timed out after 25s")["kind"] == "timeout"
    assert recovery.should_build_skill("Convert this PDF to images")
    assert not recovery.should_build_skill("Open YouTube")


def test_verifier_checks(tmp_path):
    assert not verifier.verify_file(tmp_path / "nope.txt")["ok"]
    f = tmp_path / "ok.txt"
    f.write_text("hello", encoding="utf-8")
    assert verifier.verify_file(f)["ok"]
    assert verifier.verify_skill_result({"ok": True, "exit_code": 0, "ms": 12})["ok"]
    assert not verifier.verify_skill_result({"ok": False, "error": "boom"})["ok"]
    assert not verifier.verify_tool_outcome("open_site", '{"status": "failed"}', True)["ok"]


def test_builder_denies_without_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)

    async def deny(**_kwargs):
        return {"approved": False, "choice": "deny"}

    monkeypatch.setattr(builder_agent.approvals, "request", deny)
    out = asyncio.run(builder_agent.propose_and_install(
        "temp_skill", "test skill", "def run(): return {'ok': True}", packages=["nonexistent-pkg-xyz"], task_id="t1"
    ))
    assert not out["ok"] and "declined" in out["error"].lower()
    assert skills_registry.get_skill("temp_skill") is None
