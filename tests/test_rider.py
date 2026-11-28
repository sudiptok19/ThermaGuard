"""Rider warnings (SIMULATED rider app): notifier policy, backend delivery, ack, escalation."""

import asyncio
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.test_backend import app, client  # noqa: F401 - pytest fixture
from thermaguard.bus import MemoryBus
from thermaguard.engine.engine import RiskEngine
from thermaguard.notifier.policy import RiderNotifier
from thermaguard.notifier.service import NotifierService
from thermaguard.processor.service import load_thresholds
from thermaguard.settings import Topics
from thermaguard.simulator.model import VehicleSim


def story(*steps, vid="EV-002", seed=5, live=None):
    """Run scenarios through engine + notifier; optionally deliver everything to the backend."""
    eng, notifier = RiskEngine(load_thresholds()), RiderNotifier()
    sim = VehicleSim(vid, "PK", seed)
    total = sum(s for _, s in steps)
    t = datetime.now(UTC) - timedelta(seconds=total)
    alerts = []
    for scenario, secs in steps:
        sim.set_scenario(scenario)
        for _ in range(secs):
            d = eng.process(sim.step(t), t).decision
            t += timedelta(seconds=1)
            if live is not None:
                live.ingest_decision(d)
            if (a := notifier.on_decision(d)) is not None:
                alerts.append(a)
                if live is not None:
                    live.ingest_rider_alert(a)
    if live is not None:
        live.flush()
    return alerts


def test_critical_warning_needs_ack_and_clears_after_recovery():
    alerts = story(("cell_imbalance", 420), ("recovery", 1000))
    levels = [a.level for a in alerts]
    assert levels == ["advisory", "critical", "cleared"]
    crit = alerts[1]
    assert crit.requires_ack and crit.group_id == "G4" and "stop safely" in crit.title
    assert not alerts[0].requires_ack and not alerts[2].requires_ack
    assert "inspected" in alerts[2].steps[0]
    assert all(a.simulated and a.synthetic for a in alerts)


def test_wording_matches_the_situation_and_never_sends_anyone_to_the_battery():
    parked = story(("post_charge_heating", 600), vid="EV-003", seed=3)
    crit = [a for a in parked if a.level == "critical"]
    assert crit and "keep away" in crit[0].title and "Do not ride" in crit[0].steps[0]
    dropout = story(("healthy_ride", 90), ("sensor_dropout", 120), vid="EV-005", seed=2)
    assert [a.level for a in dropout][:1] == ["monitoring_unavailable"]
    for a in parked + dropout + story(("cell_imbalance", 420)):
        for line in [a.title, a.message, *a.steps]:
            low = line.lower()
            for verb in ("open", "touch", "cool"):
                if f"{verb} " in low and "battery" in low:
                    assert low.startswith("do not") or "do not" in low, line
            assert "certified" not in low and "guaranteed" not in low


def test_notifier_service_publishes_to_the_rider_topic():
    async def run():
        bus, topics = MemoryBus(), Topics()
        out = bus.subscribe([topics.rider_alerts], "t")
        first = asyncio.ensure_future(anext(out))
        await asyncio.sleep(0)
        svc = NotifierService(bus, topics)
        eng, sim = RiskEngine(load_thresholds()), VehicleSim("EV-002", "PK", 5)
        sim.set_scenario("cell_imbalance")
        t = datetime.now(UTC) - timedelta(seconds=420)
        for _ in range(420):
            await svc.handle(eng.process(sim.step(t), t).decision.model_dump_json().encode())
            t += timedelta(seconds=1)
        msg = await asyncio.wait_for(first, 1)
        assert msg.key == "EV-002" and b'"advisory"' in msg.value
        assert svc.health()["alerts_sent"] == 2

    asyncio.run(run())


def test_backend_records_rider_ack_on_the_incident(app):  # noqa: F811
    application, _ = app
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    viewer = client(application, "view@a.x")
    inbox = viewer.get("/api/rider/EV-002").json()
    cur = inbox["current"]
    assert cur["alert"]["level"] == "critical" and cur["acknowledged_at"] is None
    assert inbox["ack_timeout_s"] == 60 and len(inbox["recent"]) == 2

    inc = viewer.get("/api/incidents?open=true").json()[0]
    assert inc["rider_status"] == "warned" and inc["rider_warned_at"]

    aid = cur["alert"]["alert_id"]
    no_csrf = TestClient(application, cookies=viewer.cookies)
    assert no_csrf.post(f"/api/rider/alerts/{aid}/ack").status_code == 403
    r = viewer.post(f"/api/rider/alerts/{aid}/ack")
    assert r.status_code == 200 and "Rider (simulated app" in r.json()["acknowledged_by"]
    assert viewer.post(f"/api/rider/alerts/{aid}/ack").status_code == 409

    detail = viewer.get(f"/api/incidents/{inc['incident_id']}").json()
    assert detail["incident"]["rider_status"] == "acknowledged"
    assert detail["incident"]["state"] == "CRITICAL"  # the rider's ack never changes the risk state
    kinds = [e["kind"] for e in detail["events"]]
    assert kinds == ["opened", "escalated", "rider_warned", "rider_acknowledged"]

    b = client(application, "admin@b.x")
    assert b.get("/api/rider/EV-002").status_code == 404
    assert b.post(f"/api/rider/alerts/{aid}/ack").status_code == 404
    assert TestClient(application).get("/api/rider/EV-002").status_code == 401


def test_unacknowledged_critical_warning_escalates_once(app):  # noqa: F811
    application, _ = app
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    with live.sm() as db:
        assert live.rider.check_unresponsive(db) == []  # not yet: timeout not reached
        later = datetime.now(UTC) + timedelta(seconds=61)
        assert len(live.rider.check_unresponsive(db, later)) == 1
        assert live.rider.check_unresponsive(db, later + timedelta(seconds=30)) == []
    op = client(application, "op@a.x")
    inc = op.get("/api/incidents?open=true").json()[0]
    assert inc["rider_status"] == "unresponsive"
    events = op.get(f"/api/incidents/{inc['incident_id']}").json()["events"]
    assert events[-1]["kind"] == "rider_unresponsive" and "60 s" in events[-1]["note"]

    # a late acknowledgement still counts
    aid = op.get("/api/rider/EV-002").json()["current"]["alert"]["alert_id"]
    assert op.post(f"/api/rider/alerts/{aid}/ack").status_code == 200
    assert op.get("/api/incidents?open=true").json()[0]["rider_status"] == "acknowledged"


def test_api_keys_cannot_acknowledge_for_the_rider(app):  # noqa: F811
    application, _ = app
    story(("cell_imbalance", 420), live=application.state.live)
    a = client(application, "admin@a.x")
    raw = a.post("/api/api-keys", json={"name": "ro"}).json()["api_key"]
    m = TestClient(application, headers={"authorization": f"Bearer {raw}"})
    r = m.get("/api/rider/EV-002")
    assert r.status_code == 200, r.text
    aid = r.json()["current"]["alert"]["alert_id"]
    assert m.post(f"/api/rider/alerts/{aid}/ack").status_code == 403


def test_redelivered_alert_is_ignored(app):  # noqa: F811
    application, _ = app
    live = application.state.live
    alerts = story(("cell_imbalance", 420), live=live)
    with live.sm() as db:
        assert live.rider.ingest(db, alerts[-1]) == []
