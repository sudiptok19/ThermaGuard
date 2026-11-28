"""Incident report PDF: content, safety framing, privacy and access."""

import io

from fastapi.testclient import TestClient
from pypdf import PdfReader

from tests.test_backend import app, client  # noqa: F401 - pytest fixture
from tests.test_briefing import fake_service, no_real_ollama  # noqa: F401 - fixtures
from tests.test_rider import story


def pdf_text(content: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)


def test_incident_report_pdf(app):  # noqa: F811
    application, _ = app
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    op = client(application, "op@a.x")
    aid = op.get("/api/rider/EV-002").json()["current"]["alert"]["alert_id"]
    op.post(f"/api/rider/alerts/{aid}/ack")
    iid = op.get("/api/incidents?open=true").json()[0]["incident_id"]
    live.briefing, _ = fake_service()
    assert op.post(f"/api/incidents/{iid}/briefing").status_code == 201

    r = op.get(f"/api/incidents/{iid}/report.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert f'filename="ThermaGuard_EV-002_{iid}.pdf"' in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF")
    text = pdf_text(r.content)
    for expected in (
        "ThermaGuard incident report",
        "EV-002",
        "Critical",
        "G4",
        "not a certified thermal-runaway predictor",
        "synthetic",
        "illustrative",
        "Rider acknowledged",
        "Why ThermaGuard raised it",
        "Audit timeline",
        "AI-generated (Claude), advisory",
        "Latest sensor snapshot",
        "At peak (Critical): advise the rider to stop safely",
    ):
        assert expected in text, expected


def test_report_access_rules(app):  # noqa: F811
    application, _ = app
    story(("cell_imbalance", 420), live=application.state.live)
    viewer = client(application, "view@a.x")
    iid = viewer.get("/api/incidents?open=true").json()[0]["incident_id"]
    assert viewer.get(f"/api/incidents/{iid}/report.pdf").status_code == 200  # viewers may download
    assert "No briefing was generated" in pdf_text(viewer.get(f"/api/incidents/{iid}/report.pdf").content)
    assert client(application, "admin@b.x").get(f"/api/incidents/{iid}/report.pdf").status_code == 404
    assert TestClient(application).get(f"/api/incidents/{iid}/report.pdf").status_code == 401
