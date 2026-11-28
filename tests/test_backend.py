import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thermaguard.backend import auth
from thermaguard.backend.db import Org, SessionRow, User, Vehicle
from thermaguard.backend.main import create_app
from thermaguard.bus import MemoryBus
from thermaguard.engine.engine import RiskEngine
from thermaguard.processor.service import load_thresholds
from thermaguard.settings import Settings, Topics
from thermaguard.simulator.model import VehicleSim

PW = "correct-horse-42"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("SEED_DEMO", "0")
    settings = Settings(stream_mode="local", topics=Topics(), kafka=None)
    application = create_app(settings, f"sqlite:///{tmp_path / 't.db'}", MemoryBus(), run_pipeline=False)
    with TestClient(application) as c:
        sm = application.state.sessionmaker
        with sm() as db:
            now = datetime.now(UTC)
            for org, vids in (("org_a", ["EV-001", "EV-002"]), ("org_b", ["EV-006"])):
                db.add(Org(org_id=org, name=org.upper(), created_at=now))
                db.flush()
                for v in vids:
                    db.add(Vehicle(vehicle_id=v, org_id=org))
            for email, org, role in (
                ("admin@a.x", "org_a", "admin"),
                ("op@a.x", "org_a", "operator"),
                ("view@a.x", "org_a", "viewer"),
                ("admin@b.x", "org_b", "admin"),
            ):
                db.add(
                    User(
                        user_id=auth.new_id("USR"),
                        org_id=org,
                        email=email,
                        display_name=email,
                        role=role,
                        password_hash=auth.hash_password(PW),
                        created_at=now,
                    )
                )
            db.commit()
            application.state.live.reload_registry(db)
        yield application, c


def client(application, email=None):
    c = TestClient(application)
    if email:
        r = c.post("/api/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 200, r.text
        c.headers["x-csrf-token"] = r.json()["csrf_token"]
    return c


def feed(application, scenario="cell_imbalance", seconds=420, vid="EV-002"):
    eng = RiskEngine(load_thresholds())
    sim = VehicleSim(vid, "PK", 5)
    sim.set_scenario(scenario)
    t0 = datetime.now(UTC) - timedelta(seconds=seconds)
    live = application.state.live
    for i in range(seconds):
        now = t0 + timedelta(seconds=i)
        live.ingest_decision(eng.process(sim.step(now), now).decision)
    live.flush()


def test_public_endpoints_and_auth_required(app):
    application, c = app
    assert c.get("/api/healthz").json() == {"ok": True}
    caps = c.get("/api/capabilities").json()
    assert caps["auth"] is True and caps["stream_mode"] == "local"
    for path in ("/api/fleet", "/api/incidents", "/api/config", "/api/users", "/api/auth/me"):
        assert c.get(path).status_code == 401, path


def test_login_is_generic_and_session_is_hashed(app):
    application, c = app
    bad = c.post("/api/auth/login", json={"email": "admin@a.x", "password": "nope"})
    unknown = c.post("/api/auth/login", json={"email": "ghost@a.x", "password": "nope"})
    assert bad.status_code == unknown.status_code == 401 and bad.json() == unknown.json()
    a = client(application, "admin@a.x")
    me = a.get("/api/auth/me").json()
    assert me["role"] == "admin" and me["org_name"] == "ORG_A" and me["csrf_token"]
    token = a.cookies.get(auth.COOKIE)
    with application.state.sessionmaker() as db:
        assert db.get(SessionRow, auth.digest(token)) is not None
        assert db.get(SessionRow, token) is None  # raw token never stored
        u = db.scalar(select(User).where(User.email == "admin@a.x"))
        assert u.password_hash.startswith("$argon2id$")


def test_lockout_after_repeated_failures(app):
    application, c = app
    for _ in range(auth.MAX_FAILED_LOGINS):
        c.post("/api/auth/login", json={"email": "view@a.x", "password": "wrong"})
    r = c.post("/api/auth/login", json={"email": "view@a.x", "password": PW})
    assert r.status_code == 429


def test_fleet_incidents_ack_and_org_isolation(app):
    application, _ = app
    feed(application)
    a = client(application, "op@a.x")
    fleet = a.get("/api/fleet").json()
    assert [v["vehicle_id"] for v in fleet] == ["EV-002", "EV-001"]  # Critical first
    assert fleet[0]["risk_state"] == "CRITICAL" and fleet[0]["localization"]["group_id"] == "G4"
    assert fleet[1]["risk_state"] == "SENSOR_FAULT"  # registered, never seen: not Normal

    incs = a.get("/api/incidents?open=true").json()
    assert len(incs) == 1 and incs[0]["peak_state"] == "CRITICAL"
    iid = incs[0]["incident_id"]
    detail = a.get(f"/api/incidents/{iid}").json()
    assert [e["kind"] for e in detail["events"]] == ["opened", "escalated"]
    assert len(a.get("/api/vehicles/EV-002/history?seconds=300").json()) > 200

    # CSRF required for cookie writes
    no_csrf = TestClient(application, cookies=a.cookies)
    assert no_csrf.post(f"/api/incidents/{iid}/ack", json={}).status_code == 403
    r = a.post(f"/api/incidents/{iid}/ack", json={"note": "Rider contacted"})
    assert r.status_code == 200 and r.json()["acknowledged_by"] == "op@a.x"
    assert r.json()["state"] == "CRITICAL"  # ack never changes the risk state

    viewer = client(application, "view@a.x")
    assert viewer.post(f"/api/incidents/{iid}/ack", json={}).status_code == 403

    b = client(application, "admin@b.x")
    assert [v["vehicle_id"] for v in b.get("/api/fleet").json()] == ["EV-006"]  # only its own
    assert b.get("/api/vehicles/EV-002").status_code == 404
    assert b.get("/api/vehicles/EV-002/history").status_code == 404
    assert b.get(f"/api/incidents/{iid}").status_code == 404
    assert b.post(f"/api/incidents/{iid}/ack", json={}).status_code == 404
    assert b.get("/api/incidents").json() == []


def test_recovery_closes_the_incident(app):
    application, _ = app
    feed(application)
    eng_closed = client(application, "admin@a.x")
    live = application.state.live
    # continue the same story through recovery with a fresh engine run of the full sequence
    eng = RiskEngine(load_thresholds())
    sim = VehicleSim("EV-001", "PK", 9)
    t0 = datetime.now(UTC) - timedelta(seconds=1500)
    for scen, secs in (("cell_imbalance", 420), ("recovery", 1000)):
        sim.set_scenario(scen)
        for _ in range(secs):
            now = t0
            t0 += timedelta(seconds=1)
            live.ingest_decision(eng.process(sim.step(now), now).decision)
    incs = eng_closed.get("/api/incidents?vehicle_id=EV-001").json()
    assert incs[0]["closed_at"] is not None
    kinds = [e["kind"] for e in eng_closed.get(f"/api/incidents/{incs[0]['incident_id']}").json()["events"]]
    assert kinds[0] == "opened" and kinds[-1] == "closed" and "recovering" in kinds


def test_user_admin_and_forced_password_change(app):
    application, _ = app
    a = client(application, "admin@a.x")
    assert client(application, "op@a.x").get("/api/users").status_code == 403
    r = a.post("/api/users", json={"email": "new@a.x", "display_name": "New", "role": "viewer"})
    assert r.status_code == 201
    temp = r.json()["initial_password"]
    assert all("initial_password" not in u for u in a.get("/api/users").json())
    assert (
        a.post("/api/users", json={"email": "new@a.x", "display_name": "X", "role": "viewer"}).status_code
        == 409
    )

    n = TestClient(application)
    me = n.post("/api/auth/login", json={"email": "new@a.x", "password": temp}).json()
    assert me["must_change_password"] is True
    n.headers["x-csrf-token"] = me["csrf_token"]
    assert n.get("/api/fleet").status_code == 403  # must change first
    weak = n.post("/api/auth/change-password", json={"current_password": temp, "new_password": "short"})
    assert weak.status_code == 422
    ok = n.post(
        "/api/auth/change-password", json={"current_password": temp, "new_password": "brand-new-pw-7"}
    )
    assert ok.status_code == 204 and n.get("/api/fleet").status_code == 200

    # admin can't lock themselves out; other org's users are invisible
    my_id = a.get("/api/auth/me").json()["user_id"]
    assert a.patch(f"/api/users/{my_id}", json={"role": "viewer"}).status_code == 409
    b = client(application, "admin@b.x")
    assert b.patch(f"/api/users/{my_id}", json={"is_active": False}).status_code == 404


def test_api_keys_are_read_only_hashed_and_revocable(app):
    application, _ = app
    a = client(application, "admin@a.x")
    k = a.post("/api/api-keys", json={"name": "BI export"}).json()
    raw = k["api_key"]
    assert raw.startswith("tgk_") and "api_key" not in a.get("/api/api-keys").json()[0]
    m = TestClient(application, headers={"authorization": f"Bearer {raw}"})
    assert m.get("/api/fleet").status_code == 200
    assert m.get("/api/users").status_code == 403  # viewer-level only
    assert m.post("/api/incidents/x/ack", json={}).status_code == 403
    assert a.delete(f"/api/api-keys/{k['key_id']}").status_code == 204
    assert m.get("/api/fleet").status_code == 401


def test_websocket_requires_session_and_sends_org_snapshot(app):
    application, _ = app
    feed(application, seconds=60)
    anon = TestClient(application)
    with anon.websocket_connect("/ws/fleet") as ws, pytest.raises(Exception) as e:
        ws.receive_text()
    assert getattr(e.value, "code", None) == 4401

    a = client(application, "admin@a.x")
    with a.websocket_connect("/ws/fleet") as ws:
        msgs = [json.loads(ws.receive_text()) for _ in range(1)]
    assert msgs[0]["type"] == "vehicle_state" and msgs[0]["decision"]["vehicle_id"] == "EV-002"

    b = client(application, "admin@b.x")
    evil = TestClient(application, cookies=b.cookies, headers={"origin": "http://evil.example"})
    with pytest.raises(Exception) as e, evil.websocket_connect("/ws/fleet"):
        pass
    assert getattr(e.value, "code", None) == 1008  # cross-site socket refused


def test_config_is_illustrative(app):
    application, _ = app
    cfg = client(application, "view@a.x").get("/api/config").json()
    assert cfg["illustrative"] is True and cfg["score_bands"]["watch"] == 40


def test_pipeline_view(app):
    application, _ = app
    feed(application, seconds=30)
    a = client(application, "op@a.x")
    r = a.get("/api/pipeline")
    assert r.status_code == 200, r.text
    p = r.json()
    assert (
        p["topics"]["decisions"] == "vortex_risk_decisions"
        and p["topics"]["rider_alerts"] == "vortex_rider_alerts"
    )
    assert p["decisions"]["total"] == 30 and p["vehicles"] == 2
    assert p["outputs"]["text_channel"] in ("simulated", "sms", "whatsapp")
    assert TestClient(application).get("/api/pipeline").status_code == 401


def test_consumer_location_never_exposes_outside_addresses():
    from thermaguard.backend.pipeline import Rate, where

    assert where("10.224.4.175") == "condense"
    assert where("203.0.113.9") == "outside" and where("not-an-ip") == "unknown"
    r = Rate(window_s=10)
    for _ in range(20):
        r.add()
    assert r.total == 20 and r.per_s() == 2.0
