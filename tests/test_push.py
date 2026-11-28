"""Web Push delivery of rider warnings (SIMULATED rider app)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.test_backend import app, client  # noqa: F401 - pytest fixture
from tests.test_rider import story
from thermaguard.backend.push import allowed_endpoint, notification_payload

FCM = "https://fcm.googleapis.com/fcm/send/abc123:xyz"
SUB = {"endpoint": FCM, "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}


class Now:
    """Executor that runs the job immediately (deterministic tests)."""

    def submit(self, fn, *args):
        fn(*args)


@pytest.fixture
def pushed(app, tmp_path):  # noqa: F811
    application, _ = app
    sent: list[tuple[dict, dict, int, str]] = []
    status = {"code": 201}
    push = application.state.live.push
    push.key_file, push._vapid, push.executor = tmp_path / "vapid.pem", None, Now()
    push.sender = lambda info, data, ttl, urgency: (
        sent.append((info, json.loads(data), ttl, urgency)) or status["code"]
    )
    return application, sent, status


def test_only_real_push_services_are_accepted():
    assert allowed_endpoint(FCM)
    assert allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert allowed_endpoint("https://web.push.apple.com/abc")
    for bad in (
        "http://fcm.googleapis.com/x",  # not https
        "https://evil.example/fcm.googleapis.com",
        "https://fcm.googleapis.com.evil.example/x",
        "https://127.0.0.1/x",
        "https://169.254.169.254/latest",
    ):
        assert not allowed_endpoint(bad), bad


def test_subscribe_is_scoped_and_validated(pushed):
    application, sent, _ = pushed
    viewer = client(application, "view@a.x")
    cfg = viewer.get("/api/push/config?vehicle_id=EV-002").json()
    assert cfg["enabled"] and len(cfg["public_key"]) > 80 and cfg["registered_phones"] == 0

    no_csrf = TestClient(application, cookies=viewer.cookies)
    body = {"vehicle_id": "EV-002", "subscription": SUB}
    assert no_csrf.post("/api/push/subscriptions", json=body).status_code == 403
    r = viewer.post("/api/push/subscriptions", json=body)
    assert r.status_code == 201 and "endpoint" not in r.text  # registration details never echoed
    assert sent[-1][1]["title"].startswith("ThermaGuard alerts are on")
    assert viewer.get("/api/push/config?vehicle_id=EV-002").json()["registered_phones"] == 1

    bad = {"vehicle_id": "EV-002", "subscription": {**SUB, "endpoint": "https://evil.example/x"}}
    assert viewer.post("/api/push/subscriptions", json=bad).status_code == 422
    b = client(application, "admin@b.x")
    assert b.post("/api/push/subscriptions", json=body).status_code == 404
    assert b.get("/api/push/config?vehicle_id=EV-002").status_code == 404
    raw = client(application, "admin@a.x").post("/api/api-keys", json={"name": "ro"}).json()["api_key"]
    key = TestClient(application, headers={"authorization": f"Bearer {raw}"})
    assert key.post("/api/push/subscriptions", json=body).status_code == 403
    assert TestClient(application).get("/api/push/config").status_code == 401

    # only the user who registered the phone can remove it
    assert b.request("DELETE", "/api/push/subscriptions", json={"endpoint": FCM}).status_code == 404
    assert viewer.request("DELETE", "/api/push/subscriptions", json={"endpoint": FCM}).status_code == 204


def test_critical_warning_is_pushed_with_high_urgency_and_reminded_once(pushed):
    application, sent, _ = pushed
    viewer = client(application, "view@a.x")
    viewer.post("/api/push/subscriptions", json={"vehicle_id": "EV-002", "subscription": SUB})
    sent.clear()
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    levels = [(p["level"], urgency) for _, p, _, urgency in sent]
    assert levels == [("advisory", "normal"), ("critical", "high")]
    crit = sent[-1][1]
    assert crit["require_interaction"] and crit["url"] == "/rider/EV-002"
    assert "pull over" in crit["body"] and crit["tag"].startswith("RA-EV-002")

    with live.sm() as db:
        later = datetime.now(UTC) + timedelta(seconds=31)
        live.publish_rider(live.rider.check_reminders(db, 30, later))
        live.publish_rider(live.rider.check_reminders(db, 30, later + timedelta(seconds=30)))
    reminders = [p for _, p, _, _ in sent if p["title"].startswith("Reminder:")]
    assert len(reminders) == 1 and reminders[0]["tag"] == crit["tag"]  # replaces, never stacks


def test_no_reminder_after_the_rider_acknowledged(pushed):
    application, sent, _ = pushed
    viewer = client(application, "view@a.x")
    viewer.post("/api/push/subscriptions", json={"vehicle_id": "EV-002", "subscription": SUB})
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    aid = viewer.get("/api/rider/EV-002").json()["current"]["alert"]["alert_id"]
    assert viewer.post(f"/api/rider/alerts/{aid}/ack").status_code == 200
    with live.sm() as db:
        assert live.rider.check_reminders(db, 30, datetime.now(UTC) + timedelta(seconds=90)) == []


def test_expired_phone_registrations_are_removed(pushed):
    application, sent, status = pushed
    viewer = client(application, "view@a.x")
    viewer.post("/api/push/subscriptions", json={"vehicle_id": "EV-002", "subscription": SUB})
    status["code"] = 410  # the browser unsubscribed
    story(("cell_imbalance", 420), live=application.state.live)
    assert viewer.get("/api/push/config?vehicle_id=EV-002").json()["registered_phones"] == 0


def test_push_text_keeps_the_safety_wording():
    alerts = story(("cell_imbalance", 420)) + story(("post_charge_heating", 600), vid="EV-003", seed=3)
    from thermaguard.contracts import RiderAlertView

    for a in alerts:
        p = notification_payload(RiderAlertView(alert=a, delivered_at=a.created_at))
        low = p["body"].lower()
        assert "certified" not in low and len(p["body"]) <= 240
        if a.level == "critical":
            assert p["require_interaction"] and ("pull over" in low or "do not ride" in low)
