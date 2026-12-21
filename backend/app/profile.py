"""Who the user is, told by the user: name, what to call them, city, work, and a line about them.

One save writes it in three places so the agent really knows it:
  - the user model's `identity` (added to the core context of EVERY request),
  - the profile table (also shown to the agent as "Profile"),
  - memory facts (so "who am I" and "what do you know about me" find it, and a later edit supersedes the old fact
    while the history is kept).
Nothing here is guessed or detected: the city, for example, is only what the user typed, and `nearby` uses it only if present."""

from __future__ import annotations

from . import db, knowledge, memory

FIELDS = ("name", "call_me", "city", "work", "about")
MAX_LEN = 300

_SENTENCE = {
    "name": "The user's name is {v}.",
    "call_me": "The user likes to be called {v}.",
    "city": "The user lives in {v} (they told Jarvis this themselves).",
    "work": "The user's work: {v}.",
    "about": "About the user, in their own words: {v}",
}


def get() -> dict:
    identity = knowledge.user_model().get("identity") or {}
    return {k: str(identity.get(k) or "") for k in FIELDS}


def save(values: dict, source: str = "user") -> dict:
    """Save any of the fields given (a field sent empty clears it). Returns the profile as stored."""
    clean = {k: " ".join(str(values[k]).split())[:MAX_LEN] for k in FIELDS if k in values and values[k] is not None}
    if not clean:
        return get()
    have = get()
    if clean.get("call_me") and not (clean.get("name") or have["name"]):
        clean["name"] = clean["call_me"]              # a nickname is still a name: "what is my name" must not answer "I don't know"
    knowledge.update_user_model({"identity": clean}, source=source)
    for key, value in clean.items():
        db.set_profile(key, value, source)
        fact_key = f"profile:{key}"
        if value:
            memory.add_memory(_SENTENCE[key].format(v=value), category="profile", source="user", fact_key=fact_key, confidence=1.0)
        else:                                                   # cleared: the old fact stops being current (kept as history)
            old = db.query("SELECT id FROM memories WHERE fact_key = ? AND status = 'active' AND invalid_at IS NULL", [fact_key])
            for row in old:
                db.update("memories", "id", row["id"], {"invalid_at": db.now(), "updated_at": db.now()})
    return get()
