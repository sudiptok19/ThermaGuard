"""Fleet map: simulated movement in Kolkata, positions topic, map API scoping."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.test_backend import app, client  # noqa: F401 - pytest fixture
from tests.test_rider import story
from thermaguard.contracts import VehiclePosition
from thermaguard.geo import ROUTES, STATIONS, distance_km, point_along, route_length_km
from thermaguard.simulator.model import VehicleSim
from thermaguard.simulator.movement import make_movers

KOLKATA = ((22.40, 22.70), (88.25, 88.55))


def in_kolkata(lat, lon):
    return KOLKATA[0][0] < lat < KOLKATA[0][1] and KOLKATA[1][0] < lon < KOLKATA[1][1]


def test_routes_and_stations_are_in_kolkata():
    for r in ROUTES.values():
        assert all(in_kolkata(*p) for p in r) and 5 < route_length_km(r) < 40
        (lat, lon), heading = point_along(r, 1.0)
        assert in_kolkata(lat, lon) and 0 <= heading < 360
    assert all(in_kolkata(s.lat, s.lon) and s.illustrative for s in STATIONS)


def test_vehicles_ride_park_and_charge():
    fleet = {"EV-001": VehicleSim("EV-001", "PK", 1), "EV-002": VehicleSim("EV-002", "PK", 2)}
    movers = make_movers(fleet)
    t = datetime.now(UTC)
    first = movers["EV-001"].step(fleet["EV-001"], t, 1.0)
    for i in range(60):
        p = movers["EV-001"].step(fleet["EV-001"], t + timedelta(seconds=i + 1), 1.0)
    moved = distance_km((first.latitude, first.longitude), (p.latitude, p.longitude))
    assert p.mode == "riding" and 0.1 < moved < 0.7 and 10 < p.speed_kmh < 40  # ~25 km/h for a minute

    fleet["EV-001"].set_scenario("parked_healthy")
    a = movers["EV-001"].step(fleet["EV-001"], t, 1.0)
    b = movers["EV-001"].step(fleet["EV-001"], t, 1.0)
    assert a.mode == "parked" and (a.latitude, a.longitude) == (b.latitude, b.longitude) and b.speed_kmh == 0

    fleet["EV-002"].set_scenario("charging_healthy")
    c = movers["EV-002"].step(fleet["EV-002"], t, 1.0)
    assert c.mode == "charging" and any((s.lat, s.lon) == (c.latitude, c.longitude) for s in STATIONS)

    fleet["EV-002"].paused = True
    assert movers["EV-002"].step(fleet["EV-002"], t, 1.0) is None  # no data -> stale on the map


def test_map_api_shows_own_fleet_with_risk_state(app):  # noqa: F811
    application, _ = app
    live = application.state.live
    story(("cell_imbalance", 420), live=live)
    now = datetime.now(UTC)
    for vid, lat in (("EV-002", 22.55), ("EV-006", 22.60)):
        live.ingest_position(
            VehiclePosition(
                vehicle_id=vid,
                timestamp=now,
                latitude=lat,
                longitude=88.36,
                speed_kmh=20,
                heading_deg=90,
                mode="riding",
            )
        )
    live.ingest_position(  # an older reading never overwrites a newer one
        VehiclePosition(
            vehicle_id="EV-002",
            timestamp=now - timedelta(seconds=30),
            latitude=1,
            longitude=1,
            speed_kmh=0,
            heading_deg=0,
            mode="parked",
        )
    )
    m = client(application, "view@a.x").get("/api/map").json()
    assert [v["vehicle_id"] for v in m["vehicles"]] == ["EV-002"]  # EV-006 belongs to another org
    v = m["vehicles"][0]
    assert v["lat"] == 22.55 and v["risk_state"] == "CRITICAL" and v["group_id"] == "G4" and not v["stale"]
    assert len(m["stations"]) == len(STATIONS) and "illustrative" in m["note"]
    assert TestClient(application).get("/api/map").status_code == 401
