"""API keys that the user pastes into the app (Setup page), instead of editing .env.

Saved in DATA_DIR/keys.json (never committed; it lives next to the database), applied at once to the running server and
loaded again at startup, so nothing needs a restart. A key is checked with one tiny real call before it is saved: a wrong
or expired key is refused with a plain reason instead of silently breaking the agent later.
"""
from __future__ import annotations

import json
import logging
import os

import httpx

from .config import settings

log = logging.getLogger("equal.keys")

# name = the environment variable; attr = the field on `settings`
FIELDS = [
    {"name": "OPENAI_API_KEY", "attr": "openai_api_key", "label": "OpenAI API key", "secret": True, "check": "openai",
     "group": "Brain", "enables": "Open-ended requests, the agent team, memory questions, research and the browser agent.",
     "get": "https://platform.openai.com/api-keys"},
    {"name": "OPENAI_SMART_MODEL", "attr": "openai_smart_model", "label": "OpenAI model for hard tasks", "secret": False,
     "group": "Brain", "enables": "Optional. Leave as it is unless your key cannot use it (for example gpt-4o).", "get": ""},
    {"name": "OPENAI_FAST_MODEL", "attr": "openai_fast_model", "label": "OpenAI model for quick tasks", "secret": False,
     "group": "Brain", "enables": "Optional. A smaller, cheaper model (for example gpt-4o-mini).", "get": ""},
    {"name": "SARVAM_API_KEY", "attr": "sarvam_api_key", "label": "Sarvam API key", "secret": True, "check": "sarvam",
     "group": "Voice", "enables": "Talking to Jarvis: speech to text and text to speech in Telugu, Hindi and English (\"Hey Jarvis\").",
     "get": "https://dashboard.sarvam.ai"},
    {"name": "TAVILY_API_KEY", "attr": "tavily_api_key", "label": "Tavily API key", "secret": True, "check": "tavily",
     "group": "Web", "enables": "Web and news search with sources.", "get": "https://app.tavily.com"},
    {"name": "EMAIL_ADDRESS", "attr": "email_address", "label": "Gmail address", "secret": False, "private": True,
     "group": "Mail", "enables": "Reading your inbox (and sending, always after your Yes).", "get": ""},
    {"name": "EMAIL_APP_PASSWORD", "attr": "email_password", "label": "Gmail app password", "secret": True,
     "group": "Mail", "enables": "A 16-letter app password, not your normal password.", "get": "https://myaccount.google.com/apppasswords"},
    {"name": "CALENDAR_ICS_URL", "attr": "calendar_ics_url", "label": "Google Calendar secret iCal address", "secret": True,
     "group": "Calendar", "enables": "Reading your calendar (read-only).", "get": "https://calendar.google.com/calendar/u/0/r/settings"},
]
BY_NAME = {f["name"]: f for f in FIELDS}
ENV0 = {f["name"]: getattr(settings, f["attr"], "") or "" for f in FIELDS}     # what .env gave, to fall back to when an app key is removed


PROVIDERS = [   # what the Keys card offers in its dropdown, besides "Add your own type"
    {"id": "groq", "label": "Groq (fast free-tier text models: GPT-OSS, Qwen…)", "fields": [], "preset": {
        "label": "Groq", "base_url": "https://api.groq.com/openai/v1", "get": "https://console.groq.com/keys",
        "smart": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
        "fast": ["openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"]}},
    {"id": "gemini", "label": "Google Gemini (needs billing / free-tier-enabled project + Vision)", "fields": [], "preset": {
        "label": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "get": "https://aistudio.google.com/apikey",
        "smart": ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"],
        "fast": ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]}},
    {"id": "openrouter", "label": "OpenRouter (any model: Claude, GPT, Gemini…)", "fields": [], "preset": {
        "label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1", "get": "https://openrouter.ai/settings/keys",
        "smart": ["openai/gpt-6-luna", "anthropic/claude-haiku-5.5", "deepseek/deepseek-v4.1-flash", "anthropic/claude-sonnet-5.5", "google/gemini-4-hydrogen"],
        "fast": ["anthropic/claude-haiku-5.5", "openai/gpt-6-luna", "deepseek/deepseek-v4.1-flash", "google/gemini-3.8-flash"]}},   # cheap and fast first (tested 16 Dec)
    {"id": "openai", "label": "OpenAI (language model)", "fields": ["OPENAI_API_KEY", "OPENAI_SMART_MODEL", "OPENAI_FAST_MODEL"]},
    {"id": "sarvam", "label": "Sarvam (speech: Telugu, Hindi, English)", "fields": ["SARVAM_API_KEY"]},
    {"id": "tavily", "label": "Tavily (web and news search)", "fields": ["TAVILY_API_KEY"]},
    {"id": "gmail", "label": "Gmail (read mail)", "fields": ["EMAIL_ADDRESS", "EMAIL_APP_PASSWORD"]},
    {"id": "calendar", "label": "Google Calendar (read only)", "fields": ["CALENDAR_ICS_URL"]},
]
LLM0 = list(settings.llm_providers)
COMPAT0 = {"base_url": settings.compat_base_url, "api_key": settings.compat_api_key,
           "smart": settings.compat_smart_model, "fast": settings.compat_fast_model}
if not hasattr(settings, "custom_keys"):
    settings.custom_keys = {}


def _file():
    return settings.data_dir / "keys.json"


def _load_file() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_file(data: dict) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(_file(), 0o600)                 # owner only (no effect on Windows, harmless there)
    except OSError:
        pass


def _rebuild() -> None:
    """Things that captured a key when they were built."""
    try:
        from .llm import _REGISTRY, llm
        llm.providers = [_REGISTRY[n]() for n in settings.llm_providers if n in _REGISTRY]
    except Exception as e:
        log.warning("could not rebuild the model chain: %s", e)
    try:
        from . import voice
        voice._openai_client = None              # the old client holds the old key
    except Exception:
        pass


def _apply(name: str, value: str) -> None:
    f = BY_NAME[name]
    setattr(settings, f["attr"], value)
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


def load() -> None:
    """At startup: keys saved in the app win over .env."""
    for name, value in _load_file().items():
        if name in BY_NAME and isinstance(value, str) and value:
            _apply(name, value)
    _apply_customs()
    _rebuild()


# ---- the user's own types: any OpenAI-compatible model server, or any other named secret --------------------------
def customs() -> list[dict]:
    return list(_load_file().get("_custom", []))


def _slug(label: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:24] or "custom"


def _apply_customs() -> None:
    active = None
    settings.custom_keys = {}
    for c in customs():
        if c["kind"] == "llm":
            active = c                                   # the one saved last is the one in use
        else:
            settings.custom_keys[c["id"]] = c["key"]
            os.environ[f"CUSTOM_{c['id'].upper()}_KEY"] = c["key"]
    if active:
        settings.compat_base_url, settings.compat_api_key = active["base_url"], active["key"]
        settings.compat_smart_model, settings.compat_fast_model = active["smart_model"], active.get("fast_model") or active["smart_model"]
        settings.llm_providers = ["compat", *[n for n in settings.llm_providers if n != "compat"]]   # the model you pasted goes first
    else:
        settings.llm_providers = list(LLM0)
        settings.compat_base_url, settings.compat_api_key = COMPAT0["base_url"], COMPAT0["api_key"]
        settings.compat_smart_model, settings.compat_fast_model = COMPAT0["smart"], COMPAT0["fast"]


def custom_listing() -> list[dict]:
    return [{"id": c["id"], "label": c["label"], "kind": c["kind"], "base_url": c.get("base_url", ""), "shown": mask(c["key"]),
             "smart_model": c.get("smart_model", ""), "fast_model": c.get("fast_model", "")} for c in customs()]


async def check_custom(c: dict) -> dict:
    if c["kind"] != "llm":
        return {"ok": True, "tested": False, "message": "Saved. It is used when a tool asks for it by name."}
    url = c["base_url"].rstrip("/") + ("/key" if "openrouter.ai" in c["base_url"] else "/models")   # OpenRouter's model list is public
    try:
        r = await _get(url, headers={"Authorization": f"Bearer {c['key']}"})
    except httpx.RequestError:
        return {"ok": False, "tested": True, "message": "Could not reach that address. Check the base URL (it usually ends in /v1)."}
    if r.status_code == 200:
        return {"ok": True, "tested": True, "message": "The server accepted the key."}
    if r.status_code in (401, 403):
        return {"ok": False, "tested": True, "message": "The server refused this key."}
    return {"ok": False, "tested": True, "message": f"The server answered HTTP {r.status_code} at {url}. Check the base URL."}


async def set_custom(label: str, kind: str, key: str, base_url: str = "", smart_model: str = "", fast_model: str = "") -> dict:
    label, key, base_url = (label or "").strip(), (key or "").strip(), (base_url or "").strip()
    if not label or not key:
        return {"ok": False, "tested": False, "message": "Give it a name and paste the key."}
    if kind == "llm" and not (base_url.startswith("http") and smart_model.strip()):
        return {"ok": False, "tested": False, "message": "A model server needs its base URL (https://…/v1) and a model name."}
    c = {"id": _slug(label), "label": label, "kind": "llm" if kind == "llm" else "other", "key": key, "base_url": base_url,
         "smart_model": smart_model.strip(), "fast_model": fast_model.strip()}
    result = await check_custom(c)
    if not result["ok"]:
        return result
    saved = _load_file()
    saved["_custom"] = [x for x in saved.get("_custom", []) if x["id"] != c["id"]] + [c]
    _save_file(saved)
    _apply_customs()
    _rebuild()
    return result


def clear_custom(cid: str) -> dict:
    saved = _load_file()
    saved["_custom"] = [x for x in saved.get("_custom", []) if x["id"] != cid]
    _save_file(saved)
    _apply_customs()
    _rebuild()
    return {"ok": True, "tested": False, "message": "Removed."}


def mask(value: str) -> str:
    return "" if not value else ("•" * 8 + value[-4:] if len(value) > 8 else "•" * len(value))


def listing() -> list[dict]:
    saved = _load_file()
    out = []
    for f in FIELDS:
        value = getattr(settings, f["attr"], "") or ""
        out.append({"name": f["name"], "label": f["label"], "group": f["group"], "enables": f["enables"], "get": f["get"],
                    "secret": f["secret"], "private": bool(f.get("private")), "set": bool(value), "source": "app" if f["name"] in saved else ("env" if value else ""),
                    "shown": mask(value) if (f["secret"] or f.get("private")) else value, "checkable": bool(f.get("check"))})
    return out


async def _get(url: str, **kw) -> httpx.Response:
    async with httpx.AsyncClient(timeout=12) as c:
        return await c.get(url, **kw)


async def _post(url: str, **kw) -> httpx.Response:
    async with httpx.AsyncClient(timeout=15) as c:
        return await c.post(url, **kw)


async def check(name: str, value: str) -> dict:
    """{ok, tested, message}. ok False = the provider refused the key. tested False = could not reach it (saved anyway)."""
    kind = BY_NAME[name].get("check")
    if not kind:
        return {"ok": True, "tested": False, "message": "Saved (this one is not tested until you use it)."}
    try:
        if kind == "openai":
            r = await _get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {value}"})
            if r.status_code == 200:
                return {"ok": True, "tested": True, "message": "OpenAI accepted the key."}
            if r.status_code == 429:
                return {"ok": True, "tested": True, "message": "The key is valid, but OpenAI says you are out of quota or rate-limited."}
            return {"ok": False, "tested": True, "message": "OpenAI refused this key (wrong, expired or revoked)." if r.status_code in (401, 403)
                    else f"OpenAI answered HTTP {r.status_code}."}
        if kind == "sarvam":
            r = await _post("https://api.sarvam.ai/text-to-speech", headers={"api-subscription-key": value},
                            json={"text": "ok", "language_code": "en-IN", "model": settings.sarvam_tts_model, "speech_sample_rate": 24000})
            if r.status_code in (400, 422):          # the key passed authentication; the tiny request was just not to its taste
                return {"ok": True, "tested": True, "message": "Sarvam accepted the key."}
            if r.status_code == 200:
                return {"ok": True, "tested": True, "message": "Sarvam accepted the key."}
            return {"ok": False, "tested": True, "message": "Sarvam refused this key." if r.status_code in (401, 403)
                    else f"Sarvam answered HTTP {r.status_code}."}
        if kind == "tavily":
            r = await _post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {value}"},
                            json={"query": "test", "max_results": 1})
            if r.status_code == 200:
                return {"ok": True, "tested": True, "message": "Tavily accepted the key."}
            return {"ok": False, "tested": True, "message": "Tavily refused this key." if r.status_code in (401, 403)
                    else f"Tavily answered HTTP {r.status_code}."}
    except httpx.RequestError:
        return {"ok": True, "tested": False, "message": "Saved, but I could not reach the service to check it. Are you online?"}
    return {"ok": True, "tested": False, "message": "Saved."}


async def set_key(name: str, value: str, *, test: bool = True) -> dict:
    if name not in BY_NAME:
        return {"ok": False, "tested": False, "message": "Unknown setting."}
    value = (value or "").strip()
    if not value:
        return clear_key(name)
    result = await check(name, value) if test else {"ok": True, "tested": False, "message": "Saved."}
    if not result["ok"]:
        return result                              # refused keys are never stored
    saved = _load_file()
    saved[name] = value
    _save_file(saved)
    _apply(name, value)
    _rebuild()
    return result


def clear_key(name: str) -> dict:
    saved = _load_file()
    saved.pop(name, None)
    _save_file(saved)
    _apply(name, ENV0.get(name, ""))
    _rebuild()
    return {"ok": True, "tested": False, "message": "Removed." if not ENV0.get(name) else "Removed. Using the value from .env again."}
