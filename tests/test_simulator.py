import asyncio
import statistics
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thermaguard.bus import MemoryBus
from thermaguard.contracts import TelemetryPacket
from thermaguard.simulator.model import VehicleSim, make_fleet
from thermaguard.simulator.runner import control_app, publish_loop

T0 = datetime(2026, 11, 28, 6, 0, tzinfo=UTC)


def run(
    scenario: str, seconds: int, intensity: float = 1.0, v: VehicleSim | None = None
) -> list[TelemetryPacket]:
    v = v or VehicleSim("EV-T", "PK-T", seed=7)
    v.set_scenario(scenario, intensity)
    out = []
    for i in range(seconds):
        p = v.step(T0 + timedelta(seconds=i))
        assert p is not None
        out.append(p)
    return out


def spread(p: TelemetryPacket) -> float:
    return p.max_cell_temp_c - p.min_cell_temp_c


def slope_per_min(pkts: list[TelemetryPacket], g: int, a: int, b: int) -> float:
    return (pkts[b].cell_temps_c[g] - pkts[a].cell_temps_c[g]) / (b - a) * 60


def test_healthy_ride_stays_uniform_and_moderate():
    pk = run("healthy_ride", 900)
    assert max(p.max_cell_temp_c for p in pk) < 45
    assert max(spread(p) for p in pk[60:]) < 1.5
    assert all(p.synthetic and p.sensor_status == "ok" for p in pk)


def test_hot_ambient_is_warm_but_uniform_and_below_warning_band():
    pk = run("hot_ambient", 900)
    assert 42 < pk[-1].max_cell_temp_c < 55
    assert spread(pk[-1]) < 1.5


def test_cell_imbalance_heats_and_sags_group_g4():
    pk = run("cell_imbalance", 240)
    last = pk[-1]
    assert last.cell_temps_c.index(max(last.cell_temps_c)) == 3
    assert spread(last) > 6
    others = statistics.median(last.cell_voltages_v[:3])
    assert others - last.cell_voltages_v[3] > 0.1
    assert slope_per_min(pk, 3, 60, 120) > 1.0


def test_post_charge_heating_warms_g3_with_no_load():
    pk = run("post_charge_heating", 240)
    assert all(abs(p.current_a) < 2 and p.operating_mode == "parked" for p in pk)
    assert pk[-1].cell_temps_c.index(max(pk[-1].cell_temps_c)) == 2
    assert slope_per_min(pk, 2, 90, 150) > 0.5


def test_sensor_dropout_goes_null_never_zero():
    pk = run("sensor_dropout", 60)
    assert pk[-1].sensor_status == "fault"
    assert pk[-1].max_cell_temp_c is None and pk[-1].cell_temps_c == [None] * 4
    assert all(t is None or t > 20 for p in pk for t in p.cell_temps_c)


def test_recovery_cools_back_to_uniform():
    v = VehicleSim("EV-T", "PK-T", seed=7)
    run("cell_imbalance", 240, v=v)
    pk = run("recovery", 900, v=v)
    assert spread(pk[-1]) < 2


def test_same_seed_same_data_and_monotonic_sequence():
    a = run("cell_imbalance", 50)
    b = run("cell_imbalance", 50)
    assert [p.model_dump() for p in a] == [p.model_dump() for p in b]
    assert [p.sequence for p in a] == list(range(1, 51))


def test_paused_vehicle_sends_nothing():
    v = VehicleSim("EV-T", "PK-T", seed=1)
    v.paused = True
    assert v.step(T0) is None


def test_control_api():
    fleet = make_fleet(3)
    c = TestClient(control_app(fleet))
    assert {s["key"] for s in c.get("/scenarios").json()} >= {"cell_imbalance", "sensor_dropout"}
    r = c.post("/vehicles/EV-002/scenario", json={"scenario": "cell_imbalance", "intensity": 2})
    assert r.status_code == 200 and r.json()["intensity_label"].endswith("exaggerated demo setting")
    assert c.post("/vehicles/EV-002/scenario", json={"scenario": "nope"}).status_code == 422
    assert (
        c.post("/vehicles/EV-002/scenario", json={"scenario": "recovery", "intensity": 9}).status_code == 422
    )
    assert c.post("/vehicles/EV-999/pause").status_code == 404
    assert c.post("/vehicles/EV-001/pause").json()["paused"] is True


async def test_publish_loop_sends_keyed_valid_packets():
    bus, fleet = MemoryBus(), make_fleet(2)
    sub = bus.subscribe(["vortex_telemetry_raw"], "test")
    first = asyncio.ensure_future(anext(sub))
    await asyncio.sleep(0)
    task = asyncio.create_task(publish_loop(bus, "vortex_telemetry_raw", fleet, interval_s=0.01))
    msg = await asyncio.wait_for(first, 2)
    task.cancel()
    pkt = TelemetryPacket.model_validate_json(msg.value)
    assert msg.key == pkt.vehicle_id == "EV-001"


@pytest.mark.parametrize("bad", [0.1, 3.5])
def test_intensity_bounds(bad):
    with pytest.raises(ValueError):
        VehicleSim("EV-T", "PK-T", 1).set_scenario("cell_imbalance", bad)


def test_fleet_starts_settled_at_each_scenarios_ambient():
    fleet = make_fleet(5)
    hot = fleet["EV-004"]
    assert hot.scenario == "hot_ambient" and min(hot.temps_c) > 42
    assert max(fleet["EV-001"].temps_c) < 32


async def test_publish_loop_survives_broker_errors():
    class FlakyBus(MemoryBus):
        calls = 0

        async def publish(self, topic, key, value):
            FlakyBus.calls += 1
            if FlakyBus.calls <= 3:
                raise TimeoutError("broker hiccup")
            await super().publish(topic, key, value)

    bus, fleet = FlakyBus(), make_fleet(2)
    sub = bus.subscribe(["raw"], "test")
    first = asyncio.ensure_future(anext(sub))
    await asyncio.sleep(0)
    task = asyncio.create_task(publish_loop(bus, "raw", fleet, interval_s=0.01))
    msg = await asyncio.wait_for(first, 2)
    assert not task.done()  # still running after the failures
    task.cancel()
    assert msg.key in fleet
