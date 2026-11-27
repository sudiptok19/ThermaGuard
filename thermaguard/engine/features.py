"""Event-time window features. Pure: time comes only from packet timestamps."""

from __future__ import annotations

import statistics
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from thermaguard.contracts import FeatureSet, TelemetryPacket
from thermaguard.engine.config import Thresholds

# Physically plausible ranges for a two-wheeler pack (illustrative). Outside => reject packet.
PLAUSIBLE = {
    "temp_c": (-40.0, 120.0),
    "cell_v": (2.0, 4.6),
    "current_a": (-250.0, 400.0),
    "ambient_c": (-40.0, 65.0),
}


def implausible_reasons(p: TelemetryPacket) -> list[str]:
    """Reasons a structurally valid packet is physically implausible (empty = fine)."""
    out: list[str] = []
    lo, hi = PLAUSIBLE["temp_c"]
    temps = [p.max_cell_temp_c, p.min_cell_temp_c, *(p.cell_temps_c or [])]
    if any(t is not None and not lo <= t <= hi for t in temps):
        out.append("temperature_out_of_range")
    vlo, vhi = PLAUSIBLE["cell_v"]
    if any(v is not None and not vlo <= v <= vhi for v in p.cell_voltages_v or []):
        out.append("cell_voltage_out_of_range")
    if not PLAUSIBLE["current_a"][0] <= p.current_a <= PLAUSIBLE["current_a"][1]:
        out.append("current_out_of_range")
    if not PLAUSIBLE["ambient_c"][0] <= p.ambient_temp_c <= PLAUSIBLE["ambient_c"][1]:
        out.append("ambient_out_of_range")
    return out


def slope_per_min(points: list[tuple[float, float]]) -> float | None:
    """Least-squares slope in units/min over (seconds, value) points; None if too few."""
    if len(points) < 5:
        return None
    n = len(points)
    mt = sum(t for t, _ in points) / n
    mv = sum(v for _, v in points) / n
    den = sum((t - mt) ** 2 for t, _ in points)
    if den == 0:
        return None
    return sum((t - mt) * (v - mv) for t, v in points) / den * 60.0


def group_name(i: int) -> str:
    return f"G{i + 1}"


@dataclass
class Window:
    """Packets of one vehicle inside the rolling event-time window."""

    window_s: float
    packets: deque[tuple[float, TelemetryPacket]] = field(default_factory=deque)
    idle_since: float | None = None

    def add(self, p: TelemetryPacket) -> None:
        t = p.timestamp.timestamp()
        self.packets.append((t, p))
        while self.packets and t - self.packets[0][0] > self.window_s:
            self.packets.popleft()

    def clear(self) -> None:
        self.packets.clear()
        self.idle_since = None


def compute_features(w: Window, th: Thresholds, at: datetime) -> FeatureSet:
    pk = list(w.packets)
    latest = pk[-1][1]
    t0 = pk[0][0]
    valid = [(t - t0, p) for t, p in pk if p.max_cell_temp_c is not None]
    expected = max(1, int(th.window_s / th.expected_interval_s))
    coverage = min(1.0, len(pk) / expected)
    seqs = [p.sequence for _, p in pk]
    gaps = sum(max(0, b - a - 1) for a, b in zip(seqs, seqs[1:], strict=False))

    max_t = latest.max_cell_temp_c
    min_t = latest.min_cell_temp_c
    slope = slope_per_min([(t, p.max_cell_temp_c) for t, p in valid])  # type: ignore[misc]
    spreads = [(t, p.max_cell_temp_c - p.min_cell_temp_c) for t, p in valid if p.min_cell_temp_c is not None]
    spread = spreads[-1][1] if spreads and max_t is not None and min_t is not None else None
    spread_slope = slope_per_min(spreads)

    # Per-group signals: only when the packet carries per-group arrays.
    groups = latest.cell_temps_c
    group_temps = list(groups) if groups is not None else None
    group_slopes: list[float | None] | None = None
    hottest = hottest_slope = None
    if groups is not None:
        n = len(groups)
        group_slopes = []
        for g in range(n):
            pts = [
                (t - t0, p.cell_temps_c[g])
                for t, p in pk
                if p.cell_temps_c is not None and len(p.cell_temps_c) == n and p.cell_temps_c[g] is not None
            ]
            group_slopes.append(None if (s := slope_per_min(pts)) is None else round(s, 3))  # type: ignore[arg-type]
        known = [(v, g) for g, v in enumerate(groups) if v is not None]
        if known:
            g = max(known)[1]
            hottest, hottest_slope = group_name(g), group_slopes[g]

    residuals: list[float | None] | None = None
    v_spread = max_res = None
    outlier = None
    volts = latest.cell_voltages_v
    if volts is not None and sum(v is not None for v in volts) >= 3:
        residuals = []
        for g, v in enumerate(volts):
            others = [x for i, x in enumerate(volts) if i != g and x is not None]
            residuals.append(None if v is None else round(v - statistics.median(others), 4))
        known_v = [v for v in volts if v is not None]
        v_spread = round(max(known_v) - min(known_v), 4)
        g = max((abs(r), i) for i, r in enumerate(residuals) if r is not None)[1]
        max_res, outlier = residuals[g], group_name(g)

    idle = abs(latest.current_a) < th.idle.extra and not latest.charging
    t_latest = pk[-1][0]
    if idle:
        w.idle_since = w.idle_since if w.idle_since is not None else t_latest
    else:
        w.idle_since = None
    idle_duration = t_latest - w.idle_since if w.idle_since is not None else 0.0

    flags: list[str] = []
    if len(valid) < th.min_valid_points:
        flags.append("insufficient_valid_points")
    if latest.sensor_status != "ok":
        flags.append(f"sensor_{latest.sensor_status}")
    if all(p.max_cell_temp_c is None for _, p in pk[-5:]):
        flags.append("temperature_missing")
    if gaps:
        flags.append("sequence_gaps")
    if groups is None:
        flags.append("no_group_data")
    if latest.sensor_status == "fault" or "temperature_missing" in flags or coverage < 0.5:
        quality = "poor"
    elif coverage < 0.8 or latest.sensor_status == "degraded" or len(valid) < len(pk):
        quality = "degraded"
    else:
        quality = "good"

    def r(x: float | None, nd: int = 3) -> float | None:
        return None if x is None else round(x, nd)

    return FeatureSet(
        vehicle_id=latest.vehicle_id,
        computed_at=at,
        window_s=round(t_latest - t0, 1),
        valid_points=len(valid),
        coverage=round(coverage, 3),
        max_cell_temp_c=max_t,
        min_cell_temp_c=min_t,
        temp_slope_c_per_min=r(slope),
        temp_spread_c=r(spread),
        spread_slope_c_per_min=r(spread_slope),
        voltage_spread_v=v_spread,
        max_voltage_residual_v=max_res,
        voltage_outlier_group=outlier,
        hottest_group=hottest,
        hottest_group_slope_c_per_min=r(hottest_slope),
        ambient_adjusted_rise_c=r(max_t - latest.ambient_temp_c) if max_t is not None else None,
        idle=idle,
        idle_duration_s=round(idle_duration, 1),
        idle_slope_c_per_min=r(slope) if idle else None,
        group_temps_c=group_temps,
        group_slopes_c_per_min=group_slopes,
        voltage_residuals_v=residuals,
        gap_packets=gaps,
        current_a=latest.current_a,
        ambient_temp_c=latest.ambient_temp_c,
        soc_pct=latest.soc_pct,
        charging=latest.charging,
        data_quality=quality,  # type: ignore[arg-type]
        quality_flags=flags,
    )
