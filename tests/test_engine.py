from datetime import UTC, datetime, timedelta

import pytest

from thermaguard.contracts import TelemetryPacket
from thermaguard.engine.config import Thresholds
from thermaguard.engine.engine import RiskEngine
from thermaguard.engine.features import implausible_reasons
from thermaguard.processor.service import load_thresholds
from thermaguard.simulator.model import VehicleSim

T0 = datetime(2026, 11, 28, 6, 0, tzinfo=UTC)
TH = load_thresholds()


class Drive:
    """Feeds one simulated vehicle through the engine, 1 packet per (event-time) second."""

    def __init__(self, seed: int = 11):
        self.engine = RiskEngine(TH)
        self.sim = VehicleSim("EV-T", "PK-T", seed)
        self.i = 0
        self.decisions = []

    def run(self, scenario: str, seconds: int, intensity: float = 1.0, keep: bool = False):
        if not keep:
            self.sim.set_scenario(scenario, intensity)
        out = []
        for _ in range(seconds):
            now = T0 + timedelta(seconds=self.i)
            self.i += 1
            p = self.sim.step(now)
            d = self.engine.process(p, now).decision
            out.append(d)
        self.decisions += out
        return out


def states(ds):
    seq = []
    for d in ds:
        if not seq or seq[-1] != d.risk_state:
            seq.append(d.risk_state)
    return seq


def first(ds, state):
    return next((i for i, d in enumerate(ds) if d.risk_state == state), None)


def test_startup_is_unknown_never_normal():
    ds = Drive().run("healthy_ride", 25)
    assert all(d.risk_state == "SENSOR_FAULT" for d in ds[: TH.min_valid_points - 1])
    assert "insufficient data" in ds[0].explanation
    assert ds[-1].risk_state == "NORMAL"


@pytest.mark.parametrize("scenario", ["healthy_ride", "hot_ambient", "parked_healthy", "charging_healthy"])
def test_healthy_scenarios_stay_normal(scenario):
    ds = Drive().run(scenario, 900)[30:]
    assert {d.risk_state for d in ds} == {"NORMAL"}
    assert all(d.recommended_action == "CONTINUE_MONITORING" for d in ds)


def test_cell_imbalance_escalates_to_critical_localized_to_g4():
    ds = Drive().run("cell_imbalance", 420)
    assert states(ds)[:3] == ["SENSOR_FAULT", "NORMAL", "WATCH"]
    crit = first(ds, "CRITICAL")
    assert crit is not None and crit < 400
    d = ds[crit]
    assert d.state_changed and d.previous_state == "WATCH"
    assert d.localization.group_id == "G4"
    assert d.risk_score >= TH.critical
    assert {e.signal for e in d.evidence} >= {"temperature_spread", "voltage_deviation"}
    assert d.recommended_action == "URGENT_SAFE_STOP_AND_INSPECT"
    assert "Advisory only" in d.explanation


def test_post_charge_heating_flags_idle_heating_on_g3():
    ds = Drive().run("post_charge_heating", 420)
    watch = first(ds, "WATCH")
    assert watch is not None
    assert "idle_heating" in {e.signal for e in ds[watch].evidence}
    late = ds[-1]
    assert late.risk_state == "CRITICAL"
    assert "idle_heating" in {e.signal for e in late.evidence}
    assert late.localization.group_id == "G3"


def test_sensor_dropout_is_never_normal():
    drv = Drive()
    drv.run("healthy_ride", 60)
    ds = drv.run("sensor_dropout", 120)
    assert ds[-1].risk_state == "SENSOR_FAULT"
    assert ds[-1].recommended_action == "INSPECT_SENSORS_VISIBILITY_LOST"
    assert ds[-1].confidence == "low"
    assert all(d.risk_state != "NORMAL" for d in ds[45:])


def test_recovery_goes_through_recovering_back_to_normal():
    drv = Drive()
    drv.run("cell_imbalance", 420)
    ds = drv.run("recovery", 900)
    seq = states(ds)
    assert seq[0] == "CRITICAL" and seq[-1] == "NORMAL"
    assert "RECOVERING" in seq
    assert seq.index("RECOVERING") < len(seq) - 1


def test_losing_data_never_lowers_critical():
    drv = Drive()
    ds = drv.run("cell_imbalance", 420)
    assert ds[-1].risk_state == "CRITICAL"
    ds = drv.run("sensor_dropout", 90)
    assert ds[-1].risk_state == "CRITICAL"
    assert "never lowers a Critical" in ds[-1].explanation


def test_stale_vehicle_becomes_unknown_once():
    drv = Drive()
    drv.run("healthy_ride", 40)
    last = T0 + timedelta(seconds=39)
    assert drv.engine.check_stale(last + timedelta(seconds=5)) == []
    ds = drv.engine.check_stale(last + timedelta(seconds=TH.stale_after_s + 1))
    assert len(ds) == 1 and ds[0].risk_state == "SENSOR_FAULT" and "no telemetry" in ds[0].explanation
    assert drv.engine.check_stale(last + timedelta(seconds=60)) == []  # reported once


def test_duplicates_and_late_packets_are_counted_not_scored():
    drv = Drive()
    drv.run("healthy_ride", 30)
    p = drv.sim.step(T0 + timedelta(seconds=30))
    assert drv.engine.process(p, T0).status == "accepted"
    assert drv.engine.process(p, T0).status == "duplicate"
    old = p.model_copy(update={"timestamp": T0, "sequence": p.sequence + 1})
    assert drv.engine.process(old, T0).status == "late"


def flat(i: int, temp: float, groups: bool = True) -> TelemetryPacket:
    return TelemetryPacket(
        vehicle_id="EV-H",
        pack_id="PK-H",
        timestamp=T0 + timedelta(seconds=i),
        sequence=i + 1,
        max_cell_temp_c=temp,
        min_cell_temp_c=temp - 0.2,
        cell_voltage_delta_v=0.01,
        current_a=10,
        soc_pct=60,
        ambient_temp_c=45,
        pack_voltage_v=48,
        cell_temps_c=[temp, temp - 0.1, temp - 0.2, temp] if groups else None,
        cell_voltages_v=[3.7, 3.7, 3.71, 3.7] if groups else None,
        charging=False,
        operating_mode="riding",
        sensor_status="ok",
    )


def test_high_absolute_temperature_alone_never_reaches_watch():
    eng = RiskEngine(TH)
    ds = [eng.process(flat(i, 60.0), T0).decision for i in range(300)]
    assert {d.risk_state for d in ds[25:]} == {"NORMAL"}
    assert ds[-1].risk_score == TH.absolute.points
    assert ds[-1].evidence[0].signal == "high_absolute_temperature"


def test_no_group_arrays_means_no_localization():
    eng = RiskEngine(TH)
    d = [eng.process(flat(i, 30.0, groups=False), T0).decision for i in range(30)][-1]
    assert d.localization.group_id is None and "pack-level" in d.localization.basis


def test_bms_fault_flag_counts_as_evidence():
    eng = RiskEngine(TH)
    ds = [eng.process(flat(i, 30.0).model_copy(update={"bms_fault": True}), T0).decision for i in range(40)]
    assert any(e.signal == "bms_fault" for e in ds[-1].evidence)
    assert ds[-1].risk_state == "WATCH"  # 40 points = Watch band


def test_charging_critical_requests_stop_charging_simulated():
    drv = Drive()
    drv.run("cell_imbalance", 420)
    drv.sim.scenario = "charging_healthy"  # keep the fault heat, but now charging
    d = drv.run("charging_healthy", 1, keep=True)[-1]
    if d.risk_state == "CRITICAL":
        assert d.recommended_action == "REQUEST_STOP_CHARGING_SIMULATED"


def test_implausible_values_are_flagged():
    p = flat(0, 30.0)
    assert implausible_reasons(p) == []
    hot = p.model_copy(update={"max_cell_temp_c": 500.0})
    assert implausible_reasons(hot) == ["temperature_out_of_range"]
    assert "cell_voltage_out_of_range" in implausible_reasons(
        p.model_copy(update={"cell_voltages_v": [9.0, 3.7, 3.7, 3.7]})
    )


def test_config_validation_and_public_shape():
    pub = TH.public()
    assert pub["illustrative"] is True and pub["score_bands"]["critical"] == 65
    bad = dict(TH.raw, score_bands={"watch": 70, "critical": 65, "clear": 20})
    with pytest.raises(ValueError):
        Thresholds.from_dict(bad)


def test_critical_does_not_flap_while_the_fault_persists():
    ds = Drive().run("cell_imbalance", 900)
    seq = states(ds)
    assert seq == ["SENSOR_FAULT", "NORMAL", "WATCH", "CRITICAL"]


def test_restart_never_downgrades_a_restored_critical():
    drv = Drive()
    ds = drv.run("cell_imbalance", 420)
    assert ds[-1].risk_state == "CRITICAL"
    fresh = RiskEngine(TH)  # a restarted processor
    fresh.restore(ds[-1])
    drv.engine = fresh
    after = drv.run("cell_imbalance", 300, keep=True)
    assert {d.risk_state for d in after} == {"CRITICAL"}
    assert "processor restarted" in after[0].explanation
    assert after[0].risk_score == ds[-1].risk_score


def test_restored_critical_still_recovers_through_hysteresis():
    drv = Drive()
    last = drv.run("cell_imbalance", 420)[-1]
    drv.engine = RiskEngine(TH)
    drv.engine.restore(last)
    seq = states(drv.run("recovery", 900))
    assert seq[0] == "CRITICAL" and "RECOVERING" in seq and seq[-1] == "NORMAL"


def test_restore_ignores_normal_and_known_vehicles():
    drv = Drive()
    normal = drv.run("healthy_ride", 40)[-1]
    eng = RiskEngine(TH)
    eng.restore(normal)
    assert normal.vehicle_id not in eng.vehicles  # normal start-up path unchanged
