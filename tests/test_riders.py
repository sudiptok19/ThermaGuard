"""Rider accounts, vehicle assignment, access rules and WhatsApp messages (Critical only)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.test_backend import PW, app, client  # noqa: F401 - pytest fixture
from tests.test_rider import story
from thermaguard.backend import auth
from thermaguard.backend.messaging import TwilioSettings, critical_text, mask_phone, scrub

PHONE = "+447700900123"  # Ofcom range reserved for fiction: reaches no one


class Now:
    def submit(self, fn, *args):
        fn(*args)


@pytest.fixture
def riders(app):  # noqa: F811
    application, _ = app
    sent: list[tuple[str, str]] = []
    m = application.state.live.messaging
    m.twilio = TwilioSettings("AC_test", "token-test")
    m.sender = lambda to, body: sent.append((to, body)) or ("sent", "SM123", None)
    m.executor = Now()
    admin = client(application, "admin@a.x")
    r = admin.post(
        "/api/riders",
        json={
            "email": "rider@a.x",
            "display_name": "Kiran Das",
            "phone": "+44 7700 900123",
            "vehicle_ids": ["EV-002"],
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["phone"] == PHONE and created["vehicle_ids"] == ["EV-002"] and created["initial_password"]
    # the rider sets their own password on first sign-in
    rider = TestClient(application)
    login = rider.post(
        "/api/auth/login", json={"email": "rider@a.x", "password": created["initial_password"]}
    )
    rider.headers["x-csrf-token"] = login.json()["csrf_token"]
    assert (
        rider.post(
            "/api/auth/change-password",
            json={"current_password": created["initial_password"], "new_password": PW},
        ).status_code
        == 204
    )
    return application, admin, rider, created, sent


def test_rider_sees_only_their_own_vehicle(riders):
    application, admin, rider, created, _ = riders
    story(("healthy_ride", 30), live=application.state.live)
    assert rider.get("/api/auth/me").json()["role"] == "rider"
    mine = rider.get("/api/my/vehicles").json()
    assert [v["summary"]["vehicle_id"] for v in mine] == ["EV-002"]
    for path in (
        "/api/fleet",
        "/api/incidents",
        "/api/vehicles/EV-002",
        "/api/riders",
        "/api/messages",
        "/api/users",
    ):
        assert rider.get(path).status_code == 403, path
    assert rider.get("/api/rider/EV-002").status_code == 200
    assert rider.get("/api/rider/EV-001").status_code == 404  # same organisation, not assigned
    assert rider.get("/api/push/config?vehicle_id=EV-001").status_code == 404
    assert "phone" not in rider.get("/api/auth/me").text
    with pytest.raises(Exception) as e, rider.websocket_connect("/ws/fleet") as ws:
        ws.receive_text()
    assert getattr(e.value, "code", None) == 4403  # the fleet feed is staff-only


def test_rider_management_rules(riders):
    application, admin, _, created, _ = riders
    rid = created["user_id"]
    assert (
        admin.post(
            "/api/riders", json={"email": "x@a.x", "display_name": "X", "phone": "98123", "vehicle_ids": []}
        ).status_code
        == 422
    )
    assert (
        admin.post(
            "/api/riders", json={"email": "y@a.x", "display_name": "Y", "vehicle_ids": ["EV-006"]}
        ).status_code
        == 404
    )  # another organisation's vehicle
    op = client(application, "op@a.x")
    assert [r["user_id"] for r in op.get("/api/riders").json()] == [rid]
    assert op.patch(f"/api/riders/{rid}", json={"phone": None}).status_code == 403  # admin only
    assert client(application, "view@a.x").get("/api/riders").status_code == 403
    assert (
        client(application, "admin@b.x").patch(f"/api/riders/{rid}", json={"phone": None}).status_code == 404
    )
    assert all(u["role"] != "rider" for u in admin.get("/api/users").json())
    assert admin.patch(f"/api/users/{rid}", json={"role": "admin"}).status_code == 409

    # reassigning a vehicle moves it to the new rider
    other = admin.post("/api/riders", json={"email": "z@a.x", "display_name": "Z", "vehicle_ids": ["EV-002"]})
    assert other.json()["vehicle_ids"] == ["EV-002"]
    assert admin.get("/api/riders").json()[0]["vehicle_ids"] in ([], ["EV-002"])
    by_id = {r["user_id"]: r for r in admin.get("/api/riders").json()}
    assert by_id[rid]["vehicle_ids"] == []
    r = admin.patch(f"/api/riders/{rid}", json={"phone": "", "vehicle_ids": ["EV-001"]}).json()
    assert r["phone"] is None and r["vehicle_ids"] == ["EV-001"]


def test_critical_warning_is_sent_on_whatsapp_to_the_assigned_rider(riders):
    application, admin, rider, _, sent = riders
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    assert len(sent) == 1  # Critical only: no message for the Watch advisory
    to, body = sent[0]
    assert to == PHONE and "EV-002" in body and "Hi Kiran" in body and "pull over" in body
    assert "Do not open, touch or try to cool the battery." in body

    out = admin.get("/api/messages").json()
    assert out["status"]["channel"] == "whatsapp"
    msg = out["messages"][0]
    assert msg["status"] == "sent" and msg["to_masked"] == mask_phone(PHONE) and PHONE not in str(out)

    inc = admin.get("/api/incidents?open=true").json()[0]
    events = admin.get(f"/api/incidents/{inc['incident_id']}").json()["events"]
    texted = [e for e in events if e["kind"] == "rider_messaged"]
    assert texted and "WhatsApp" in texted[0]["note"] and PHONE not in texted[0]["note"]

    with live.sm() as db:
        live.publish_rider(live.rider.check_reminders(db, 30, datetime.now(UTC) + timedelta(seconds=31)))
    assert len(sent) == 2 and sent[1][1].startswith("REMINDER")


def test_no_phone_or_no_twilio_means_simulated(riders):
    application, admin, _, created, sent = riders
    admin.patch(f"/api/riders/{created['user_id']}", json={"phone": None})
    story(("cell_imbalance", 420), live=application.state.live)
    assert sent == []
    msg = admin.get("/api/messages").json()["messages"][0]
    assert msg["status"] == "simulated" and "No phone number" in msg["error"]


def test_test_message_and_provider_errors_hide_the_number(riders):
    application, admin, _, created, sent = riders
    m = application.state.live.messaging
    m.sender = lambda to, body: (
        "failed",
        None,
        scrub(f"400 code 63007: To number whatsapp:{to} is not valid"),
    )
    r = admin.post(f"/api/riders/{created['user_id']}/test-message")
    assert r.status_code == 202
    msg = admin.get("/api/messages").json()["messages"][0]
    assert msg["status"] == "failed" and "63007" in msg["error"] and "900123" not in msg["error"]


def test_message_text_and_masking():
    assert mask_phone(PHONE) == "+44 •••••• 0123" and mask_phone(None) == "no number"
    assert auth.RANK["rider"] < auth.RANK["viewer"]
    alerts = [a for a in story(("cell_imbalance", 420)) if a.level == "critical"]
    from thermaguard.contracts import RiderAlertView

    text = critical_text(
        RiderAlertView(alert=alerts[0], delivered_at=alerts[0].created_at), "Kiran Das (Rider)", False
    )
    assert text.startswith("⚠️ ThermaGuard alert for EV-002") and "certified" not in text.lower()
    assert "Only once you have stopped" in text and len(text) <= 1500


def test_sms_channel_sends_short_plain_text(riders, monkeypatch):
    application, admin, _, _, _ = riders
    m = application.state.live.messaging
    m.twilio = TwilioSettings("AC_test", "token-test", sms_from="+14155550100")
    calls = []

    class Resp:
        status_code = 201

        @staticmethod
        def json():
            return {"sid": "SM_sms_1"}

    monkeypatch.setattr(
        "thermaguard.backend.messaging.httpx.post",
        lambda url, data, auth, timeout: calls.append((url, data, auth)) or Resp(),
    )
    m.sender = m._twilio_send
    story(("cell_imbalance", 420), live=application.state.live)
    assert len(calls) == 1
    url, data, auth = calls[0]
    assert url.endswith("/Accounts/AC_test/Messages.json") and auth == ("AC_test", "token-test")
    assert data["From"] == "+14155550100" and data["To"] == PHONE  # plain SMS, no whatsapp: prefix
    body = data["Body"]
    assert body.isascii() and len(body) <= 306  # GSM-7, at most 2 segments
    assert "EV-002" in body and "pull over" in body and "112" in body
    msg = admin.get("/api/messages").json()
    assert msg["status"]["channel"] == "sms" and msg["status"]["provider"] == "Twilio SMS"
    assert msg["messages"][0]["status"] == "sent" and msg["messages"][0]["channel"] == "sms"
    inc = admin.get("/api/incidents?open=true").json()[0]
    notes = [e["note"] for e in admin.get(f"/api/incidents/{inc['incident_id']}").json()["events"]]
    assert any(n and n.startswith("SMS to the assigned rider") for n in notes)


def test_twilio_settings_from_env(monkeypatch):
    from thermaguard.backend.messaging import twilio_from_env

    for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_SMS_FROM", "TWILIO_WHATSAPP_FROM"):
        monkeypatch.delenv(k, raising=False)
    assert twilio_from_env() is None
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "secret-token")
    tw = twilio_from_env()
    assert tw.channel == "whatsapp" and "secret-token" not in repr(tw)
    monkeypatch.setenv("TWILIO_SMS_FROM", "+1 415 555 0100")
    assert twilio_from_env().channel == "sms" and twilio_from_env().sms_from == "+14155550100"
    monkeypatch.setenv("TWILIO_SMS_FROM", "12345")
    assert twilio_from_env().channel == "whatsapp"  # invalid number falls back, never guesses
