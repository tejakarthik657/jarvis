"""The 'hey Friday, play MrBeast's latest video, tell me the world news, summarize my last 5 mails' demo pieces."""
import asyncio
import json

from app import tools_ext, youtube
from app.textutil import strip_address


def test_strip_address():
    assert strip_address("Hey Jarvis, play MrBeast's latest video") == "play MrBeast's latest video"
    assert strip_address("okay jarvis what's up") == "what's up"
    assert strip_address("Hey Jarvis") == "Hey Jarvis"
    assert strip_address("my friday plans") == "my friday plans"


def test_same_name():
    assert youtube.same_name("MrBeast", "MrBeast")
    assert youtube.same_name("Mr Beast", "MrBeast")
    assert not youtube.same_name("this-channel-does-not-exist-xyz", "Croom XYZ")


def test_play_latest_video_opens_desktop_link(monkeypatch):
    async def fake_latest(name, count=1):
        return {"channel": "MrBeast", "videos": [{"title": "T", "url": "https://www.youtube.com/watch?v=abcdefghijk", "published": "2026-11-20"}]}
    opened = []
    monkeypatch.setattr(youtube, "latest", fake_latest)
    monkeypatch.setattr("webbrowser.open", lambda u: opened.append(u) or True)
    monkeypatch.setattr("app.line.relay_ready", lambda: False)   # an earlier test may leave the bar "connected"
    out = json.loads(asyncio.run(tools_ext.play_latest_video("MrBeast", device="desktop")))
    assert out["status"] == "playing" and opened == ["https://www.youtube.com/watch?v=abcdefghijk"]


def test_play_latest_video_reports_unknown_channel(monkeypatch):
    async def fake_latest(name, count=1):
        return {"error": "nope"}
    monkeypatch.setattr(youtube, "latest", fake_latest)
    assert json.loads(asyncio.run(tools_ext.play_latest_video("zzz"))) == {"error": "nope"}


def test_yes_no_only_when_the_whole_reply():
    from app import intent
    assert intent.classify_clause("Yes.", "desktop").intent == "approve"
    assert intent.classify_clause("ok go ahead", "desktop").intent == "approve"
    assert intent.classify_clause("no, don't do it", "desktop").intent == "decline"
    for t in ["Okay, news.", "Okay, can you scroll it a bit?", "no way, show me news"]:
        assert intent.classify_clause(t, "desktop").intent not in {"approve", "decline"}


def test_open_site_opens_a_domain(monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda u: opened.append(u) or True)
    monkeypatch.setattr("app.line.relay_ready", lambda: False)   # an earlier test may leave the bar "connected"
    out = json.loads(asyncio.run(tools_ext.open_site("bbc.com", device="desktop")))
    assert out["status"] == "opened" and opened == ["https://bbc.com"]


def test_newest_count_reads_last_n_mails():
    from app.agents.email_agent import newest_count
    assert newest_count("Can you summarize my last five mails?") == 5
    assert newest_count("summarize my last 3 emails") == 3
    assert newest_count("show the latest ten messages") == 10
    assert newest_count("what did the bank send this week") == 0
    assert newest_count("last 5 minutes of the video") == 0


def test_phone_apps_get_human_names():
    from app.agents.phone_agent import app_name
    assert app_name("ai.equal.companion") == "Jarvis" and app_name("com.phonepe.app") == "PhonePe"
    assert app_name("com.google.android.youtube") == "Youtube"
    assert "." not in app_name("com.some.unknownthing")


def test_phone_sync_skips_sms_and_call_log_by_default():
    import asyncio as _a
    from app import main
    body = main.IngestIn(sms=[{"address": "AX-BANK", "date": 1, "body": "Rs 90 debited from your account"}],
                         calls=[{"number": "9876543210", "date": 1, "duration": 5, "type": "incoming"}])
    from app import db
    count = lambda: db.query("SELECT count(*) n FROM memories WHERE source IN ('sms','call')")[0]["n"]   # noqa: E731
    before = count()
    out = _a.run(main.ingest(body))
    assert out["sms"].get("skipped") and out["calls"].get("skipped")
    assert count() == before                                  # nothing from the phone's SMS or call log was stored


def test_a_stale_web_page_cannot_keep_sending_microphone_audio():
    from fastapi.testclient import TestClient
    from app import main
    client = TestClient(main.app)
    files = {"audio": ("speech.wav", b"RIFF0000WAVE", "audio/wav")}
    old_page = client.post("/api/v1/voice/transcribe", files=files, headers={"x-equal-surface": "web"})
    assert old_page.status_code == 409 and "out of date" in old_page.json()["detail"]
    new_page = client.post("/api/v1/voice/transcribe", files=files, headers={"x-equal-surface": "web", "x-equal-mic": "2"})
    assert new_page.status_code != 409                      # a current page passes the gate (what happens next depends on the provider)


def test_a_stale_web_page_cannot_get_its_audio_transcribed():
    import asyncio as _a
    import io
    from fastapi import HTTPException
    from starlette.datastructures import Headers, UploadFile
    from starlette.requests import Request
    from app import main

    def req(headers):
        scope = {"type": "http", "method": "POST", "path": "/api/v1/voice/transcribe", "query_string": b"",
                 "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]}
        return Request(scope)
    up = UploadFile(io.BytesIO(b"RIFF....WAVE"), filename="s.wav", headers=Headers({"content-type": "audio/wav"}))
    try:
        _a.run(main.transcribe(req({"X-Equal-Surface": "web"}), up, None, None))        # an old tab: no version marker
        raise AssertionError("an old page was accepted")
    except HTTPException as e:
        assert e.status_code == 409 and "out of date" in e.detail


def test_client_log_records_stages_and_is_readable(tmp_path, monkeypatch):
    from app import clientlog
    monkeypatch.setattr(clientlog.settings, "data_dir", tmp_path)
    clientlog._ready = False
    n = clientlog.record([{"surface": "line", "id": "ab12", "stage": "wake.ignored", "text": "x" * 500, "t": "01:02:03.004"},
                          {"surface": "web", "id": "cd34", "stage": "mic.on"}, "not an event"])
    assert n == 2
    rows = clientlog.recent(10, "line")
    assert rows[-1]["stage"] == "wake.ignored" and len(rows[-1]["text"]) <= 120      # long text is cut
    assert (tmp_path / "client.log").is_file()


def test_providers_map_is_honest_about_self_hosting():
    from app import providers
    caps = {c["id"]: c for c in providers.capabilities()}
    assert {"llm", "stt", "tts", "memory", "browser", "access_phone", "access_pc"} <= set(caps)
    selfhosted_speech = [o for k in ("stt", "tts") for o in caps[k]["options"] if o["kind"] == "self-hosted"]
    assert selfhosted_speech and all(not o["ready"] and "planned" in o["status"] for o in selfhosted_speech)   # never claimed as running
    compat = next(o for o in caps["llm"]["options"] if o["id"] == "compat")
    assert compat["kind"] == "self-hosted" and not compat["ready"]                  # no COMPAT_BASE_URL in tests


def test_memory_timeline_can_leave_out_the_calendar():
    from app import db, main
    for i in range(5):
        db.insert("memories", {"id": db.new_id("mem"), "category": "calendar", "content": f"Calendar: event {i}", "source": "calendar", "confidence": 1.0,
                               "status": "active", "sensitive": 0, "meta": {}, "occurred_at": db.now() + 86400 * (i + 1), "created_at": db.now(), "updated_at": db.now()})
    db.insert("memories", {"id": db.new_id("mem"), "category": "semantic", "content": "my gym is at 6 am", "source": "user", "confidence": 1.0,
                           "status": "active", "sensitive": 0, "meta": {}, "created_at": db.now(), "updated_at": db.now()})
    rows = main.memory_timeline(limit=5, skip_calendar=True)
    assert rows and all(r["category"] != "calendar" for r in rows)
