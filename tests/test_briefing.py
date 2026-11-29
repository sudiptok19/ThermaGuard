"""AI incident briefing: privacy, safety prompt, permissions, errors (fake AI client, no cost)."""

import json
from types import SimpleNamespace

import pytest

from tests.test_backend import app, client  # noqa: F401 - pytest fixture
from tests.test_rider import story
from thermaguard.backend.briefing import SYSTEM, BriefingService
from thermaguard.backend.briefing_local import template_summary, unsafe_advice, well_formed

BRIEF = (
    "What happened\n- EV-002 went Critical.\nWhy ThermaGuard raised it\n- G4 heating.\n"
    "Rider response\n- Acknowledged.\nRecommended next steps\n- Keep people away; OEM inspection.\n"
    "Confidence and limits\n- Synthetic data.\n"
)


@pytest.fixture(autouse=True)
def no_real_ollama(monkeypatch):
    """Tests never talk to a real local model."""
    monkeypatch.setattr("thermaguard.backend.briefing.ollama_model_available", lambda *a, **k: False)


class FakeMessages:
    def __init__(self, stop_reason="end_turn", text=BRIEF):
        self.calls = []
        self.stop_reason, self.text = stop_reason, text

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=self.text)],
            model=kw["model"],
            usage=SimpleNamespace(input_tokens=900, output_tokens=150),
        )


def fake_service(**kw):
    msgs = FakeMessages(**kw)
    return BriefingService(client=SimpleNamespace(beta=SimpleNamespace(messages=msgs))), msgs


@pytest.fixture
def incident(app):  # noqa: F811
    application, _ = app
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    op = client(application, "op@a.x")
    aid = op.get("/api/rider/EV-002").json()["current"]["alert"]["alert_id"]
    assert op.post(f"/api/rider/alerts/{aid}/ack").status_code == 200  # rider event with a person's name
    iid = op.get("/api/incidents?open=true").json()[0]["incident_id"]
    assert (
        op.post(f"/api/incidents/{iid}/ack", json={"note": "Called Ravi on +44 7700 900123"}).status_code
        == 200
    )
    return application, op, iid


def test_briefing_sends_only_synthetic_battery_data(incident):
    application, op, iid = incident
    svc, msgs = fake_service()
    application.state.live.briefing = svc
    r = op.post(f"/api/incidents/{iid}/briefing")
    assert r.status_code == 201, r.text
    b = r.json()["briefing"]
    assert b["text"].startswith("What happened") and b["ai_generated"] and b["model"] == "claude-opus-5-5"

    call = msgs.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    prompt = call["messages"][0]["content"]
    facts = json.loads(prompt.split("\n", 1)[1])
    assert (
        facts["vehicle"] == "EV-002"
        and facts["peak_state"] == "CRITICAL"
        and facts["localized_group"] == "G4"
    )
    assert facts["evidence_at_peak"] and facts["latest_sensor_features"]["group_temps_c"]
    assert {e["event"] for e in facts["timeline"]} >= {
        "opened",
        "escalated",
        "acknowledged",
        "rider_acknowledged",
    }
    # no people, no contact details, no free-text notes
    for secret in (
        "op@a.x",
        "Ravi",
        "+44 7700",
        "Called Ravi",
        "Rider (simulated app",
        "signed in as",
        "actor",
        "note",
    ):
        assert secret not in prompt, secret

    # stored and readable by viewers; the incident itself is unchanged
    viewer = client(application, "view@a.x")
    got = viewer.get(f"/api/incidents/{iid}/briefing").json()
    assert got["briefing"]["text"] == b["text"] and got["configured"] is True
    assert b["source"] == "claude" and got["sources"][0] == "Claude Opus 5.5"
    assert viewer.get(f"/api/incidents/{iid}").json()["incident"]["state"] == "CRITICAL"


def test_safety_rules_are_in_the_system_prompt():
    low = SYSTEM.lower()
    assert "never tell anyone to approach, open, touch" in low and "cool" in low
    assert "synthetic" in low and "illustrative" in low and "never contradict" in low
    assert "certified" in low and "112" in SYSTEM


def test_permissions_cooldown_and_tenancy(incident):
    application, op, iid = incident
    application.state.live.briefing, _ = fake_service()
    assert client(application, "view@a.x").post(f"/api/incidents/{iid}/briefing").status_code == 403
    assert client(application, "admin@b.x").get(f"/api/incidents/{iid}/briefing").status_code == 404
    assert op.post(f"/api/incidents/{iid}/briefing").status_code == 201
    assert op.post(f"/api/incidents/{iid}/briefing").status_code == 429  # cost control


def test_without_any_ai_the_auto_summary_is_used(incident, monkeypatch):
    application, op, iid = incident
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    application.state.live.briefing = BriefingService()
    got = op.get(f"/api/incidents/{iid}/briefing").json()
    assert got["configured"] is True and got["sources"] == ["auto-summary (no AI)"]
    r = op.post(f"/api/incidents/{iid}/briefing")
    assert r.status_code == 201
    b = r.json()["briefing"]
    assert b["source"] == "auto" and b["ai_generated"] is False and b["model"] == "auto-summary (no AI)"
    assert well_formed(b["text"]) and "EV-002" in b["text"] and "G4" in b["text"]
    assert "Do not open, touch or try to cool the battery." in b["text"] and "112" in b["text"]
    assert not unsafe_advice(b["text"])


def test_claude_refusal_falls_back_with_a_note(incident):
    application, op, iid = incident
    application.state.live.briefing, _ = fake_service(stop_reason="refusal", text="")
    b = op.post(f"/api/incidents/{iid}/briefing").json()["briefing"]
    assert b["source"] == "auto" and "declined" in b["note"]


def test_local_model_is_used_when_claude_is_unavailable(incident, monkeypatch):
    application, op, iid = incident
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    seen = []
    application.state.live.briefing = BriefingService(
        local_chat=lambda system, user: seen.append(user) or BRIEF
    )
    b = op.post(f"/api/incidents/{iid}/briefing").json()["briefing"]
    assert b["source"] == "local_ai" and b["ai_generated"] and "local" in b["model"]
    assert "Ravi" not in seen[0] and "+44 7700" not in seen[0]  # same privacy rules as Claude


def test_unsafe_or_broken_ai_text_is_discarded(incident, monkeypatch):
    application, op, iid = incident
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    bad = BRIEF.replace(
        "Keep people away; OEM inspection.", "Open the battery case and cool the cells with water."
    )
    application.state.live.briefing = BriefingService(local_chat=lambda s, u: bad)
    b = op.post(f"/api/incidents/{iid}/briefing").json()["briefing"]
    assert b["source"] == "auto" and "safety check" in b["note"]
    assert "cool the cells" not in b["text"]


def test_safety_filter_and_template_basics():
    assert unsafe_advice("Open the battery pack and check the cells.")
    assert unsafe_advice("Cool the battery with water.")
    assert not unsafe_advice("Do not open, touch or try to cool the battery.")
    assert not unsafe_advice("Never approach the vehicle if it smokes.")
    assert not unsafe_advice("The incident opened at 14:31.")  # 'opened' about the incident, not a battery
    facts = {
        "vehicle": "EV-9",
        "opened_at": "2026-11-28T14:31:03+00:00",
        "closed_at": None,
        "current_state": "SENSOR_FAULT",
        "peak_state": "SENSOR_FAULT",
        "peak_score": 0,
        "confidence": "low",
        "data_quality": "poor",
        "localized_group": None,
        "localization_basis": None,
        "evidence_at_peak": [],
        "timeline": [],
        "rider_warning_status": None,
        "operator_acknowledged": False,
    }
    text = template_summary(facts)
    assert well_formed(text) and "NOT confirmed safe" in text and "without AI" in text


def test_no_credit_is_explained(incident):
    import anthropic
    import httpx2

    application, op, iid = incident

    class NoCredit:
        def create(self, **kw):
            req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
            resp = httpx2.Response(400, request=req)
            raise anthropic.BadRequestError(
                "Your credit balance is too low to access the Anthropic API.", response=resp, body=None
            )

    application.state.live.briefing = BriefingService(
        client=SimpleNamespace(beta=SimpleNamespace(messages=NoCredit()))
    )
    b = op.post(f"/api/incidents/{iid}/briefing").json()["briefing"]
    assert b["source"] == "auto" and "no API credit" in b["note"]
