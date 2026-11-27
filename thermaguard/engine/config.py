"""ILLUSTRATIVE engine thresholds (see config/thresholds.yaml). Pure data, no file I/O here."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Rule:
    points: int
    persist_s: float = 0.0
    threshold: float = 0.0
    extra: float = 0.0  # rule-specific second parameter (e.g. idle current, growing bonus)


@dataclass(frozen=True)
class Thresholds:
    raw: dict[str, Any]
    window_s: float
    min_valid_points: int
    stale_after_s: float
    expected_interval_s: float
    slope: Rule
    spread: Rule
    voltage: Rule
    idle: Rule
    absolute: Rule
    bms: Rule
    watch: int
    critical: int
    clear: int
    enter_persist_s: float
    exit_persist_s: float
    recovering_hold_s: float

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Thresholds:
        r, b, h = d["rules"], d["score_bands"], d["hysteresis"]
        fr, sp, vo = r["fast_temperature_rise"], r["high_thermal_spread"], r["voltage_outlier"]
        idl, ab = r["idle_heating"], r["high_absolute_temperature"]
        t = cls(
            raw=d,
            window_s=float(d["window_s"]),
            min_valid_points=int(d["min_valid_points"]),
            stale_after_s=float(d["stale_after_s"]),
            expected_interval_s=float(d["expected_interval_s"]),
            slope=Rule(fr["points"], fr["persist_s"], fr["slope_c_per_min"]),
            spread=Rule(sp["points"], sp["persist_s"], sp["spread_c"], sp["growing_bonus_points"]),
            voltage=Rule(vo["points"], vo["persist_s"], vo["deviation_v"]),
            idle=Rule(idl["points"], idl["persist_s"], idl["slope_c_per_min"], idl["idle_current_a"]),
            absolute=Rule(ab["points"], 0, ab["warning_band_c"]),
            bms=Rule(r["bms_fault"]["points"]),
            watch=int(b["watch"]),
            critical=int(b["critical"]),
            clear=int(b["clear"]),
            enter_persist_s=float(h["enter_persist_s"]),
            exit_persist_s=float(h["exit_persist_s"]),
            recovering_hold_s=float(h["recovering_hold_s"]),
        )
        if not (t.clear < t.watch < t.critical <= 100):
            raise ValueError("score bands must satisfy clear < watch < critical <= 100")
        if t.absolute.points >= t.watch:
            raise ValueError("absolute temperature alone must not reach Watch")
        return t

    def public(self) -> dict[str, Any]:
        """The shape the dashboard reads from GET /api/config (reference lines)."""
        r = self.raw["rules"]
        return {
            "illustrative": True,
            "rules": {
                "fast_temperature_rise": {"slope_c_per_min": r["fast_temperature_rise"]["slope_c_per_min"]},
                "high_thermal_spread": {"spread_c": r["high_thermal_spread"]["spread_c"]},
                "voltage_outlier": {"deviation_v": r["voltage_outlier"]["deviation_v"]},
                "idle_heating": {"slope_c_per_min": r["idle_heating"]["slope_c_per_min"]},
                "high_absolute_temperature": {
                    "warning_band_c": r["high_absolute_temperature"]["warning_band_c"]
                },
            },
            "score_bands": dict(self.raw["score_bands"]),
        }
