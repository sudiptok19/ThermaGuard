"""Deterministic, explainable risk engine. Pure: no I/O, no clock reads.

Event time comes from packet timestamps. The caller passes the wall-clock arrival time only for
staleness ("no data for N seconds"), which is a property of the stream, not of the packet.

ADVISORY ONLY. Thresholds are ILLUSTRATIVE; this is not a certified thermal-runaway predictor
and it never overrides the vehicle BMS.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from thermaguard.contracts import (
    Confidence,
    Evidence,
    FeatureSet,
    Localization,
    RecommendedAction,
    RiskDecision,
    RiskState,
    TelemetryPacket,
)
from thermaguard.engine.config import Thresholds
from thermaguard.engine.features import Window, compute_features

ACTIONS: dict[str, RecommendedAction] = {
    "NORMAL": "CONTINUE_MONITORING",
    "WATCH": "INSPECT_AND_OPERATE_CONSERVATIVELY",
    "CRITICAL": "URGENT_SAFE_STOP_AND_INSPECT",
    "SENSOR_FAULT": "INSPECT_SENSORS_VISIBILITY_LOST",
    "RECOVERING": "MONITOR_RECOVERY",
}
ACTION_TEXT: dict[str, str] = {
    "CONTINUE_MONITORING": "continue normal monitoring",
    "INSPECT_AND_OPERATE_CONSERVATIVELY": "inspect soon and operate conservatively (follow OEM procedure)",
    "URGENT_SAFE_STOP_AND_INSPECT": "advise the rider to stop safely and follow OEM / emergency guidance",
    "REQUEST_STOP_CHARGING_SIMULATED": "request that charging stops (simulated) and follow OEM guidance",
    "INSPECT_SENSORS_VISIBILITY_LOST": (
        "visibility lost: the vehicle is NOT classified as safe; inspect sensors / telemetry"
    ),
    "MONITOR_RECOVERY": "keep monitoring until readings are stable",
}
STATE_TEXT = {
    "NORMAL": "Normal",
    "WATCH": "Watch",
    "CRITICAL": "Critical",
    "SENSOR_FAULT": "Sensor fault / Unknown",
    "RECOVERING": "Recovering",
}
RANK = {"NORMAL": 0, "RECOVERING": 1, "SENSOR_FAULT": 1, "WATCH": 2, "CRITICAL": 3}


@dataclass
class VehicleState:
    window: Window
    state: RiskState = "SENSOR_FAULT"  # start-up: Unknown until enough data (never Normal)
    last_seq: int = -1
    last_ts: float | None = None
    last_arrival: datetime | None = None
    last_packet: TelemetryPacket | None = None
    last_decision: RiskDecision | None = None
    rule_since: dict[str, float] = field(default_factory=dict)
    watch_since: float | None = None
    crit_since: float | None = None
    clear_since: float | None = None
    recovering_since: float | None = None
    stale: bool = False
    warming: bool = False  # restored after a restart: keep the last state until re-evaluated


@dataclass
class Outcome:
    decision: RiskDecision | None
    status: str  # accepted | duplicate | late


class RiskEngine:
    def __init__(self, th: Thresholds) -> None:
        self.th = th
        self.vehicles: dict[str, VehicleState] = {}

    # ------------------------------------------------------------------ public

    def restore(self, d: RiskDecision) -> None:
        """Seed a vehicle's state from its last published decision (after a restart).

        Only alert/recovery states are carried over; the window is rebuilt from new packets, and
        until it is, the restored state is kept (a restart never lowers an alert)."""
        if d.vehicle_id in self.vehicles or d.risk_state not in ("WATCH", "CRITICAL", "RECOVERING"):
            return
        vs = VehicleState(Window(self.th.window_s), state=d.risk_state, warming=True)
        vs.last_decision = d
        if d.risk_state == "RECOVERING":
            vs.recovering_since = None
        self.vehicles[d.vehicle_id] = vs

    def process(self, p: TelemetryPacket, arrival: datetime) -> Outcome:
        vs = self.vehicles.get(p.vehicle_id)
        if vs is None:
            vs = self.vehicles[p.vehicle_id] = VehicleState(Window(self.th.window_s))
        t = p.timestamp.timestamp()
        if vs.last_ts is not None:
            if t <= vs.last_ts and p.sequence <= vs.last_seq:
                return Outcome(None, "duplicate")
            if t < vs.last_ts:
                return Outcome(None, "late")
            if p.sequence <= vs.last_seq or t - vs.last_ts > self.th.window_s:
                vs.window.clear()  # source restarted or long gap: old window no longer applies
                vs.rule_since.clear()
        vs.last_seq, vs.last_ts, vs.last_arrival, vs.last_packet = p.sequence, t, arrival, p
        vs.stale = False
        vs.window.add(p)
        features = compute_features(vs.window, self.th, p.timestamp)
        return Outcome(self._decide(vs, p, features, t), "accepted")

    def check_stale(self, now: datetime) -> list[RiskDecision]:
        """Vehicles that went silent: one decision when visibility is lost."""
        out: list[RiskDecision] = []
        for vs in self.vehicles.values():
            if vs.stale or vs.last_arrival is None or vs.last_packet is None:
                continue
            if now - vs.last_arrival > timedelta(seconds=self.th.stale_after_s):
                vs.stale = True
                vs.window.clear()
                vs.rule_since.clear()
                vs.watch_since = vs.crit_since = vs.clear_since = None
                prev = vs.state
                # Losing data never lowers a Critical state; otherwise -> Unknown.
                if prev != "CRITICAL":
                    vs.state = "SENSOR_FAULT"
                silent = int((now - vs.last_arrival).total_seconds())
                d = self._build(
                    vs,
                    vs.last_packet,
                    None,
                    [],
                    vs.last_decision.risk_score if vs.last_decision and prev == "CRITICAL" else 0,
                    prev,
                    now,
                    f"no telemetry for {silent} s",
                )
                out.append(d)
        return out

    # ------------------------------------------------------------------ rules

    def _held(self, vs: VehicleState, name: str, cond: bool, t: float, persist: float) -> float | None:
        """Seconds the condition has held continuously, or None if not met / not yet persisted."""
        if not cond:
            vs.rule_since.pop(name, None)
            return None
        since = vs.rule_since.setdefault(name, t)
        held = t - since
        return held if held >= persist else None

    def _evidence(self, vs: VehicleState, f: FeatureSet, p: TelemetryPacket, t: float) -> list[Evidence]:
        th, ev = self.th, []
        win = f.window_s

        slope = f.temp_slope_c_per_min
        held = self._held(
            vs, "slope", slope is not None and slope >= th.slope.threshold, t, th.slope.persist_s
        )
        if held is not None and slope is not None:
            ev.append(
                Evidence(
                    signal="temperature_slope",
                    value=slope,
                    unit="°C/min",
                    threshold=th.slope.threshold,
                    window_s=win,
                    persisted_s=round(held, 1),
                    contribution=th.slope.points,
                    group_id=f.hottest_group,
                    description=f"Hottest reading rising {slope:.2f} °C/min (> {th.slope.threshold} °C/min) "
                    f"for {held:.0f} s",
                )
            )

        spread = f.temp_spread_c
        held = self._held(
            vs, "spread", spread is not None and spread >= th.spread.threshold, t, th.spread.persist_s
        )
        if held is not None and spread is not None:
            growing = (f.spread_slope_c_per_min or 0) > 0.2
            pts = th.spread.points + (int(th.spread.extra) if growing else 0)
            grow_txt = f" and growing {f.spread_slope_c_per_min:+.2f} °C/min" if growing else ""
            ev.append(
                Evidence(
                    signal="temperature_spread",
                    value=spread,
                    unit="°C",
                    threshold=th.spread.threshold,
                    window_s=win,
                    persisted_s=round(held, 1),
                    contribution=pts,
                    group_id=f.hottest_group,
                    description=f"Cell temperature spread {spread:.1f} °C (> {th.spread.threshold:g} °C)"
                    f"{grow_txt} for {held:.0f} s",
                )
            )

        res = f.max_voltage_residual_v
        held = self._held(
            vs, "voltage", res is not None and abs(res) >= th.voltage.threshold, t, th.voltage.persist_s
        )
        if held is not None and res is not None:
            ev.append(
                Evidence(
                    signal="voltage_deviation",
                    value=res,
                    unit="V",
                    threshold=th.voltage.threshold,
                    window_s=win,
                    persisted_s=round(held, 1),
                    contribution=th.voltage.points,
                    group_id=f.voltage_outlier_group,
                    description=f"Group {f.voltage_outlier_group} voltage {abs(res) * 1000:.0f} mV "
                    f"{'below' if res < 0 else 'above'} the median of the other groups "
                    f"(> {th.voltage.threshold * 1000:.0f} mV) for {held:.0f} s",
                )
            )

        idle_hot = bool(f.idle) and slope is not None and slope >= th.idle.threshold
        held = self._held(vs, "idle", idle_hot, t, th.idle.persist_s)
        if held is not None and slope is not None:
            ev.append(
                Evidence(
                    signal="idle_heating",
                    value=slope,
                    unit="°C/min",
                    threshold=th.idle.threshold,
                    window_s=win,
                    persisted_s=round(held, 1),
                    contribution=th.idle.points,
                    group_id=f.hottest_group,
                    description=f"Temperature rising {slope:.2f} °C/min with no load (parked, not charging) "
                    f"for {held:.0f} s",
                )
            )

        if any(e.signal == "idle_heating" for e in ev):
            # Same measurement (the temperature slope), more specific meaning: count it once.
            ev = [e for e in ev if e.signal != "temperature_slope"]

        if f.max_cell_temp_c is not None and f.max_cell_temp_c >= th.absolute.threshold:
            ev.append(
                Evidence(
                    signal="high_absolute_temperature",
                    value=f.max_cell_temp_c,
                    unit="°C",
                    threshold=th.absolute.threshold,
                    window_s=None,
                    persisted_s=None,
                    contribution=th.absolute.points,
                    group_id=f.hottest_group,
                    description=f"Hottest reading {f.max_cell_temp_c:.1f} °C is in the warning band "
                    f"(≥ {th.absolute.threshold:g} °C, illustrative); not a fault on its own",
                )
            )

        if p.bms_fault:
            ev.append(
                Evidence(
                    signal="bms_fault",
                    value=None,
                    unit="",
                    threshold=None,
                    window_s=None,
                    persisted_s=None,
                    contribution=th.bms.points,
                    group_id=None,
                    description="The vehicle BMS reports a fault flag",
                )
            )
        return ev

    # ------------------------------------------------------------------ state machine

    def _next_state(self, vs: VehicleState, score: int, t: float, valid: bool) -> RiskState:
        th, cur = self.th, vs.state

        def since(attr: str, cond: bool) -> float | None:
            v = getattr(vs, attr)
            v = (v if v is not None else t) if cond else None
            setattr(vs, attr, v)
            return v

        ws = since("watch_since", score >= th.watch)
        cs = since("crit_since", score >= th.critical)
        cl = since("clear_since", score <= th.clear)

        if not valid:
            if vs.warming:
                return cur  # restored after a restart: never downgrade while re-collecting data
            return "CRITICAL" if cur == "CRITICAL" else "SENSOR_FAULT"
        if vs.warming:
            vs.warming = False  # enough data again: continue hysteresis from the restored state
        if cur == "SENSOR_FAULT":  # visibility restored: classify from evidence
            return "CRITICAL" if score >= th.critical else "WATCH" if score >= th.watch else "NORMAL"
        if cs is not None and t - cs >= th.enter_persist_s:
            return "CRITICAL"
        if cur in ("NORMAL", "RECOVERING") and ws is not None and t - ws >= th.enter_persist_s:
            return "WATCH"
        # Critical holds until the evidence clears (no Critical -> Watch flapping when a slope fades
        # while the spread / voltage outlier persist).
        if cur in ("WATCH", "CRITICAL") and cl is not None and t - cl >= th.exit_persist_s:
            vs.recovering_since = t
            return "RECOVERING"
        if cur == "RECOVERING" and cl is not None:
            start = max(cl, vs.recovering_since or cl)
            if t - start >= th.recovering_hold_s:
                return "NORMAL"
        return cur

    def _decide(self, vs: VehicleState, p: TelemetryPacket, f: FeatureSet, t: float) -> RiskDecision:
        valid = (
            f.valid_points >= self.th.min_valid_points
            and "temperature_missing" not in f.quality_flags
            and p.sensor_status != "fault"
        )
        ev = self._evidence(vs, f, p, t) if valid else []
        score = min(100, sum(e.contribution for e in ev))
        prev = vs.state
        vs.state = self._next_state(vs, score, t, valid)
        reason = None
        if not valid:
            reason = (
                f"insufficient data ({f.valid_points}/{self.th.min_valid_points} valid points)"
                if f.valid_points < self.th.min_valid_points
                else "temperature sensors not reporting"
            )
            if vs.warming:
                reason = f"processor restarted: re-evaluating ({reason}); last known state kept"
            if vs.state in ("CRITICAL", "WATCH") and vs.last_decision is not None:
                score = vs.last_decision.risk_score  # keep the last known alert score
        return self._build(vs, p, f, ev, score, prev, p.timestamp, reason)

    # ------------------------------------------------------------------ output

    def _build(
        self,
        vs: VehicleState,
        p: TelemetryPacket,
        f: FeatureSet | None,
        ev: list[Evidence],
        score: int,
        prev: RiskState,
        at: datetime,
        visibility_reason: str | None,
    ) -> RiskDecision:
        state = vs.state
        action = ACTIONS[state]
        if state == "CRITICAL" and p.charging:
            action = "REQUEST_STOP_CHARGING_SIMULATED"

        loc = self._localize(ev, p)
        quality = f.data_quality if f is not None else "poor"
        signals = {e.signal for e in ev if e.signal != "high_absolute_temperature"}
        conf: Confidence
        if visibility_reason or quality == "poor":
            conf = "low"
        elif quality == "good" and (len(signals) >= 2 or state == "NORMAL"):
            conf = "high"
        else:
            conf = "medium"

        parts = [f"{STATE_TEXT[state]} (score {score})"]
        if visibility_reason:
            parts.append(visibility_reason)
            if state == "CRITICAL":
                parts.append("last evaluated state kept: losing data never lowers a Critical alert")
        elif ev:
            parts.append("; ".join(e.description for e in sorted(ev, key=lambda e: -e.contribution)))
        else:
            parts.append("no risk evidence in the last window")
        if loc.group_id:
            parts.append(f"localized to {loc.group_id}")
        explanation = (
            ". ".join(parts)
            + f". Recommended: {ACTION_TEXT[action]}. Advisory only: the vehicle BMS retains authority."
        )

        d = RiskDecision(
            vehicle_id=p.vehicle_id,
            risk_state=state,
            previous_state=prev,
            state_changed=state != prev,
            risk_score=score,
            confidence=conf,
            data_quality=quality,
            evidence=ev,
            localization=loc,
            recommended_action=action,
            explanation=explanation,
            features=f,
            source_sequence=p.sequence,
            event_timestamp=p.timestamp,
            created_at=at,
            synthetic=p.synthetic,
        )
        vs.last_decision = d
        return d

    @staticmethod
    def _localize(ev: list[Evidence], p: TelemetryPacket) -> Localization:
        if p.cell_temps_c is None and p.cell_voltages_v is None:
            return Localization(group_id=None, basis="pack-level data only: no per-group readings")
        weights: dict[str, int] = {}
        for e in ev:
            if e.group_id and e.signal in (
                "temperature_slope",
                "temperature_spread",
                "voltage_deviation",
                "idle_heating",
            ):
                weights[e.group_id] = weights.get(e.group_id, 0) + e.contribution
        if not weights:
            return Localization(group_id=None, basis="no anomaly localized")
        g = max(weights, key=lambda k: weights[k])
        sigs = sorted({e.signal.replace("_", " ") for e in ev if e.group_id == g})
        return Localization(group_id=g, basis=f"{g}: {', '.join(sigs)}")
