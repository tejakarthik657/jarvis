import json

from app import db, knowledge, profile, tools_ext


def test_profile_reaches_the_agent_context_and_memory():
    saved = profile.save({"name": "Sai Preetham", "call_me": "Preetham", "city": "Hyderabad", "work": "builds AI agents"})
    assert saved["name"] == "Sai Preetham" and profile.get()["call_me"] == "Preetham"
    prompt = knowledge.user_model_prompt()                         # what every request's core context contains
    assert "Sai Preetham" in prompt and "Preetham" in prompt and "Hyderabad" in prompt
    assert db.get_profile()["name"] == "Sai Preetham"
    facts = [r["content"] for r in db.query("SELECT content FROM memories WHERE category = 'profile' AND status = 'active' AND invalid_at IS NULL")]
    assert any("name is Sai Preetham" in f for f in facts)


def test_editing_replaces_the_fact_and_clearing_retires_it():
    profile.save({"city": "Hyderabad"})
    profile.save({"city": "Bengaluru"})
    live = [r["content"] for r in db.query("SELECT content FROM memories WHERE fact_key = 'profile:city' AND invalid_at IS NULL")]
    assert live == ["The user lives in Bengaluru (they told Jarvis this themselves)."]
    profile.save({"city": ""})
    assert db.query("SELECT id FROM memories WHERE fact_key = 'profile:city' AND invalid_at IS NULL") == []
    assert profile.get()["city"] == ""


def test_the_agent_can_save_the_profile_by_voice_and_ignores_empty_calls():
    out = json.loads(tools_ext.update_profile(name="Ravi", work="designer"))
    assert out["saved"]["name"] == "Ravi" and out["saved"]["work"] == "designer"
    assert "error" in json.loads(tools_ext.update_profile())


def test_a_nickname_alone_counts_as_the_name():
    profile.save({"name": "", "call_me": ""})           # start from blank
    profile.save({"call_me": "Boss"})
    assert profile.get()["name"] == "Boss"
    profile.save({"name": "Sai Preetham"})              # a real name replaces it
    assert profile.get()["name"] == "Sai Preetham" and profile.get()["call_me"] == "Boss"
