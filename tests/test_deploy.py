"""Cloud deployment pieces: public demo viewer login, fixed demo password, dashboard serving."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.test_backend import app, client  # noqa: F401 - pytest fixture
from thermaguard.backend import seed
from thermaguard.backend.live import backend_group
from thermaguard.backend.main import create_app
from thermaguard.bus import MemoryBus
from thermaguard.settings import Settings, Topics


def test_demo_viewer_login_is_off_by_default_and_read_only_when_on(app, monkeypatch):  # noqa: F811
    application, c = app
    monkeypatch.delenv("PUBLIC_DEMO_LOGIN", raising=False)
    assert c.get("/api/capabilities").json()["demo_login"] is False
    assert c.post("/api/auth/demo-login").status_code == 404

    monkeypatch.setenv("PUBLIC_DEMO_LOGIN", "1")
    monkeypatch.setenv("DEMO_VIEWER_EMAIL", "view@a.x")
    assert c.get("/api/capabilities").json()["demo_login"] is True
    demo = TestClient(application)
    r = demo.post("/api/auth/demo-login")
    assert r.status_code == 200 and r.json()["role"] == "viewer"
    demo.headers["x-csrf-token"] = r.json()["csrf_token"]
    assert demo.get("/api/fleet").status_code == 200  # can look
    assert (
        demo.post("/api/scenarios/EV-001", json={"scenario": "recovery"}).status_code == 403
    )  # cannot change
    assert demo.get("/api/users").status_code == 403

    monkeypatch.setenv("DEMO_VIEWER_EMAIL", "admin@a.x")  # never hands out a non-viewer account
    assert TestClient(application).post("/api/auth/demo-login").status_code == 404


def test_fixed_demo_password_and_backend_group(monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "short")
    assert seed.demo_password() != "short"  # too short: falls back to a random one
    monkeypatch.setenv("DEMO_PASSWORD", "a-long-demo-pass-42")
    assert seed.demo_password() == "a-long-demo-pass-42"
    t = Topics()
    monkeypatch.setenv("BACKEND_CONSUMER_GROUP", "vortex_backend_cloud")
    assert backend_group(t) == "vortex_backend_cloud"
    monkeypatch.setenv("BACKEND_CONSUMER_GROUP", "other_group")  # must keep the ACL prefix
    assert backend_group(t) == "vortex_backend"


def test_built_dashboard_is_served_with_client_routes(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>ThermaGuard</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    monkeypatch.setenv("SEED_DEMO", "0")
    settings = Settings(stream_mode="local", topics=Topics(), kafka=None)
    application = create_app(settings, f"sqlite:///{tmp_path / 't.db'}", MemoryBus(), run_pipeline=False)
    with TestClient(application) as c:
        assert "ThermaGuard" in c.get("/fleet").text  # client route -> index.html
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/api/healthz").json() == {"ok": True}  # API still wins
        assert c.get("/api/nope").status_code == 404
        assert "nope" not in c.get("/../secret.txt").text  # no escaping the dist folder
    assert Path(dist / "index.html").exists()


def test_demo_admin_login_is_shown_only_when_enabled(app, monkeypatch):  # noqa: F811
    application, c = app
    monkeypatch.delenv("PUBLIC_DEMO_SHOW_ADMIN", raising=False)
    monkeypatch.setenv("DEMO_PASSWORD", "a-long-demo-pass-42")
    assert c.get("/api/capabilities").json()["demo_admin"] is None  # off by default
    monkeypatch.setenv("PUBLIC_DEMO_SHOW_ADMIN", "1")
    assert c.get("/api/capabilities").json()["demo_admin"] == {
        "email": "admin@vortex.example",
        "password": "a-long-demo-pass-42",
    }
    monkeypatch.setenv("DEMO_PASSWORD", "short")  # not in use (too short) -> nothing to show
    assert c.get("/api/capabilities").json()["demo_admin"] is None
