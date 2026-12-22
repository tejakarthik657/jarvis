"""Two-speed memory: cheap capture while talking, heavy understanding after the call.

DURING a call: nothing. Turns are plain rows; embeddings are switched off (embeddings.live()), so recall uses BM25
only (~3 ms) and no vector/LLM work can add latency to the conversation.

AFTER the call (call ended, or the session has been idle, or a scheduler tick) — consolidate():
  index_session(): every turn is tagged and embedded in ONE batch with rich metadata — language/script, intent,
  people / money / dates found in it, device, daypart (IST), the task it belongs to, question or not — so
  "what did we say about X" works across calls.
  ONE model pass over the whole conversation (instead of one per sentence): durable facts -> memory + graph,
  commitments -> the prioritised pending list, profile signals -> the user model, plus a short session summary
  stored as an episodic memory. Then act_after(): start the work those commitments imply on the right device
  (approvals still gate sends and payments)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from datetime import datetime, timedelta, timezone

import numpy as np

from . import db, embeddings

log = logging.getLogger("equal.consolidate")
IST = timezone(timedelta(hours=5, minutes=30))
IDLE_S = 150            # no turns for this long -> the conversation is over (calls end sooner via /session/end)
SCAN_EVERY_S = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS turn_vectors (seq INTEGER PRIMARY KEY, session_id TEXT, role TEXT, device TEXT, ts REAL,
    meta TEXT, vec BLOB);
CREATE INDEX IF NOT EXISTS idx_tv_session ON turn_vectors(session_id);
"""


def init() -> None:
    with db._lock:
        c = db.conn()
        c.executescript(SCHEMA)
        cols = db.columns("sessions")
        for col, typ in (("consolidated_at", "REAL"), ("summary", "TEXT")):
            if col not in cols:
                c.executescript(f"ALTER TABLE sessions ADD COLUMN {col} {typ}")
        c.commit()


# ---- metadata ------------------------------------------------------------------------------------------------
def _script(text: str) -> str:
    counts = {"telugu": 0, "devanagari": 0, "latin": 0}
    for ch in text:
        o = ord(ch)
        if 0x0C00 <= o <= 0x0C7F:
            counts["telugu"] += 1
        elif 0x0900 <= o <= 0x097F:
            counts["devanagari"] += 1
        elif ch.isalpha():
            counts["latin"] += 1
    used = [k for k, v in counts.items() if v]
    return "mixed" if len(used) > 1 else (used[0] if used else "none")


def build_meta(text: str, role: str, device: str, session_id: str, extra: dict | None = None) -> dict:
    """Everything useful to know about one turn, computed locally and fast."""
    from . import indic_itn, intent, names
    now = datetime.now(IST)
    meta: dict = {"role": role, "device": device or "unknown", "session_id": session_id,
                  "script": _script(text), "words": len(text.split()), "question": "?" in text,
                  "at": now.isoformat(timespec="seconds"), "weekday": now.strftime("%A"),
                  "daypart": ("night" if now.hour < 5 else "morning" if now.hour < 12 else
                              "afternoon" if now.hour < 17 else "evening" if now.hour < 21 else "night")}
    try:
        corrected, hits = names.find_names(text)
        meta["people"] = [{"heard": h.span, "ids": list(h.entity_ids), "ambiguous": bool(h.ambiguous)} for h in hits]
        ents = indic_itn.annotate(corrected)["entities"]
        meta["money"] = [e for e in ents if e.get("kind") == "money"][:5]
        meta["dates"] = [e for e in ents if e.get("kind") == "date"][:5]
    except Exception as e:      # metadata must never break capture
        log.debug("meta entities failed: %s", e)
    if role == "user":
        try:
            c = intent.classify_clause(text, device)
            meta["intent"], meta["intent_confidence"] = c.intent, c.confidence
            meta["app"] = (c.slots or {}).get("app")
        except Exception:
            pass
    meta.update(extra or {})
    return meta


def _embed_text(text: str, meta: dict) -> str:
    """What we embed: the words plus a few semantic tags, so retrieval can match intent/people/time, not only words."""
    tags = [meta.get("intent"), meta.get("app"), meta.get("daypart"), meta.get("weekday")]
    return text + " | " + " ".join(t for t in tags if t)


# ---- after the call: index the whole conversation in one batch ------------------------------------------------
def index_session(session_id: str) -> int:
    """Tag and embed every turn of a finished conversation in ONE batch (cheap, and never during a live call)."""
    from . import sessions
    init()
    turns = [t for t in sessions.transcript(session_id, 400) if t["text"].strip()]
    done = {r["seq"] for r in db.query("SELECT seq FROM turn_vectors WHERE session_id = ?", [session_id])}
    todo = [t for t in turns if t["seq"] not in done]
    if not todo:
        return 0
    metas = [build_meta(t["text"], t["role"], t["device"], session_id, {"task_id": (t.get("meta") or {}).get("task_id")})
             for t in todo]
    vecs = embeddings.embed([_embed_text(t["text"], m) for t, m in zip(todo, metas)])
    with db._lock:
        c = db.conn()
        for i, (t, m) in enumerate(zip(todo, metas)):
            c.execute("INSERT OR REPLACE INTO turn_vectors (seq, session_id, role, device, ts, meta, vec) VALUES (?,?,?,?,?,?,?)",
                      [t["seq"], session_id, t["role"], t["device"], t["ts"], json.dumps(m, ensure_ascii=False),
                       vecs[i].tobytes() if vecs is not None else None])
            c.execute("UPDATE session_turns SET meta = ? WHERE seq = ?", [json.dumps({**(t.get("meta") or {}), **m}, ensure_ascii=False), t["seq"]])
        c.commit()
    return len(todo)


def recall_turns(query: str, k: int = 5, session_id: str | None = None) -> list[dict]:
    """Search what was actually said (this or past conversations) by meaning."""
    q = embeddings.embed([query]) if embeddings.ready() else None
    if q is None:
        return []
    init()
    rows = db.query("SELECT t.seq, t.session_id, t.role, t.device, t.ts, t.meta, t.vec, s.text FROM turn_vectors t "
                    "JOIN session_turns s ON s.seq = t.seq WHERE t.vec IS NOT NULL"
                    + (" AND t.session_id = ?" if session_id else ""), [session_id] if session_id else [])
    if not rows:
        return []
    mat = np.frombuffer(b"".join(r["vec"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
    sims = mat @ q[0]
    out = []
    for i in np.argsort(-sims)[:k]:
        r = rows[int(i)]
        out.append({"text": r["text"], "role": r["role"], "device": r["device"], "ts": r["ts"],
                    "score": round(float(sims[i]), 3), "session_id": r["session_id"]})
    return out


# ---- after the call -------------------------------------------------------------------------------------------
async def consolidate(session_id: str, *, force: bool = False) -> dict:
    """One pass over the whole conversation. Idempotent: a session is consolidated once (unless forced)."""
    from . import knowledge, memory, sessions
    from .events import bus
    init()
    s = db.get("sessions", "id", session_id)
    if not s:
        return {"skipped": "no such session"}
    # Incremental: one long-running session is consolidated in chunks. consolidated_at is the watermark, so only
    # turns after the last pass are processed (a session that never ends must still become memory).
    mark = 0 if force else (s.get("consolidated_at") or 0)
    turns = [t for t in sessions.transcript(session_id, 200) if t["role"] in ("user", "assistant") and t["text"] and t["ts"] > mark]
    users = [t for t in turns if t["role"] == "user"]
    if not users:
        return {"skipped": "nothing new"}
    db.execute("UPDATE sessions SET consolidated_at = ? WHERE id = ?", [max(t["ts"] for t in turns), session_id])   # claim these turns first
    convo = "\n".join(f"{t['role']} ({t['device'] or '?'}): {t['text']}" for t in turns)
    device = users[-1]["device"] or ""
    bus.publish("consolidate.started", {"turns": len(turns), "device": device}, actor="memory", session_id=session_id)
    out = {"indexed_turns": await asyncio.to_thread(index_session, session_id)}
    out |= await knowledge.extract_turn("\n".join(t["text"] for t in users), device=device, session_id=session_id,
                                       context=convo, whole=True)
    summary = await _summarise(convo)
    if summary:
        db.execute("UPDATE sessions SET summary = ? WHERE id = ?", [summary, session_id])
        memory.add_memory(f"Conversation on {datetime.fromtimestamp(s['started_at'], IST):%d %b %Y, %I:%M %p}: {summary}",
                          category="episodic", source=f"conversation:{device or 'unknown'}", confidence=0.7,
                          meta={"session_id": session_id, "turns": len(turns), "devices": s.get("devices") or []})
    out["summary"] = summary
    out["embedded_facts"] = await asyncio.to_thread(embeddings.backfill)    # facts written during the call
    bus.publish("consolidate.done", out, actor="memory", session_id=session_id)
    out["started"] = act_after(device)
    return out


async def _summarise(convo: str) -> str:
    from .llm import llm
    if not llm.active() or len(convo) < 80:
        return ""
    try:
        return (await llm.text("Summarise this conversation between a user and their assistant in 1-2 plain sentences: "
                               "what they wanted, what was decided or done. Mention names, amounts and dates exactly.",
                               convo[-6000:], tier="fast", max_tokens=200)).strip()
    except Exception as e:
        log.warning("summary failed: %s", e)
        return ""


def act_after(device: str) -> str:
    """Only start queued background work if the user explicitly enabled auto_background (default OFF)."""
    from . import devices, knowledge, router
    if not (knowledge.user_model().get("preferences") or {}).get("auto_background", False):
        return ""
    target = device if device in ("phone", "desktop") else (devices.active() or "desktop")
    if not devices.is_online(target) and devices.status():
        return ""        # the device-queue flow handles offline devices
    return router.run_pending(target, limit=3) if knowledge.prioritized(target) else ""


# ---- scheduler ------------------------------------------------------------------------------------------------
async def scheduler() -> None:
    """Consolidate any conversation that has gone quiet. Runs forever alongside the app."""
    while True:
        try:
            await asyncio.sleep(SCAN_EVERY_S)
            init()
            cutoff = db.now() - IDLE_S
            for s in db.query("SELECT id FROM sessions WHERE last_active < ? AND last_active > COALESCE(consolidated_at, 0)", [cutoff]):
                try:
                    await consolidate(s["id"])
                except Exception as e:
                    log.warning("consolidate %s failed: %s", s["id"], e)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("scheduler tick failed: %s", e)


def end_session(session_id: str | None = None) -> None:
    """A call/app session just ended: consolidate now instead of waiting for idleness."""
    from . import sessions
    sid = session_id or (sessions.current(create=False) or {}).get("id")
    if sid:
        asyncio.get_running_loop().create_task(consolidate(sid))
