"""SYNTHETIC two-wheeler battery model. Illustrative physics, not a validated cell model.

Each pack has 4 cell groups (G1..G4). Per group, temperature follows a lumped heat balance:

    C * dT/dt = I²·R  +  fault heat  -  h·(T - ambient)  +  k·(mean - T)

Voltage = open-circuit voltage(SoC) - I·R + a fault offset. Scenarios change current, ambient
and fault terms over time; `intensity` scales the fault (×1 nominal, >×1 exaggerated for demos).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime

from thermaguard.contracts import TelemetryPacket

GROUPS = 4
CELLS_IN_SERIES = 13  # ~48 V pack
HEAT_CAPACITY_J_PER_K = 600.0
COOLING_W_PER_K = 1.5
COUPLING_W_PER_K = 0.8
GROUP_RESISTANCE_OHM = 0.02
PACK_CAPACITY_AH = 40.0


@dataclass(frozen=True)
class Scenario:
    key: str
    label: str
    description: str
    expected: str
    is_fault: bool = False


SCENARIOS: dict[str, Scenario] = {
    s.key: s
    for s in [
        Scenario("healthy_ride", "Healthy ride", "City riding, moderate current, normal ambient.", "Normal"),
        Scenario("parked_healthy", "Parked", "Parked, no load; pack settles to ambient.", "Normal"),
        Scenario(
            "charging_healthy", "Healthy charging", "Charging at a steady current; mild warming.", "Normal"
        ),
        Scenario(
            "hot_ambient",
            "Hot day ride",
            "Riding at 42 °C ambient; warm but uniform pack.",
            "Normal (warm but uniform: absolute temperature alone is not a fault)",
        ),
        Scenario(
            "cell_imbalance",
            "Cell-group imbalance",
            "Group G4 develops extra internal heating and a voltage sag while riding.",
            "Watch, then Critical, localized to G4",
            True,
        ),
        Scenario(
            "post_charge_heating",
            "Post-charge heating",
            "Parked after charging, group G3 keeps warming with no load.",
            "Watch (idle heating), possibly Critical, localized to G3",
            True,
        ),
        Scenario(
            "sensor_dropout",
            "Sensor dropout",
            "Temperature sensors degrade and then stop reporting.",
            "Sensor fault / Unknown (never Normal)",
            True,
        ),
        Scenario(
            "recovery",
            "Recovery",
            "The fault source is removed; the pack cools back towards ambient.",
            "Recovering, then Normal after a stable period",
        ),
    ]
}


def scenario_ambient(key: str) -> float:
    return 42.0 if key == "hot_ambient" else 30.0


def intensity_label(x: float) -> str:
    if x > 1:
        return f"×{x:g} · exaggerated demo setting"
    if x < 1:
        return f"×{x:g} · subtle"
    return "×1 · nominal"


def ocv(soc_pct: float) -> float:
    """Open-circuit voltage per cell (illustrative Li-ion curve)."""
    s = max(0.0, min(1.0, soc_pct / 100))
    return 3.0 + 1.2 * s - 0.25 * math.exp(-12 * s) + 0.03 * math.sin(3 * s)


@dataclass
class VehicleSim:
    vehicle_id: str
    pack_id: str
    seed: int
    scenario: str = "healthy_ride"
    intensity: float = 1.0
    scenario_elapsed_s: float = 0.0
    paused: bool = False
    ambient_c: float = 30.0
    soc_pct: float = 70.0
    sequence: int = 0
    temps_c: list[float] = field(default_factory=lambda: [31.0] * GROUPS)
    fault_heat_w: list[float] = field(default_factory=lambda: [0.0] * GROUPS)
    fault_voltage_v: list[float] = field(default_factory=lambda: [0.0] * GROUPS)
    rng: random.Random = field(init=False)

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self.temps_c = [self.ambient_c + 1 + self.rng.uniform(-0.3, 0.3) for _ in range(GROUPS)]

    def set_scenario(self, key: str, intensity: float = 1.0) -> None:
        if key not in SCENARIOS:
            raise KeyError(key)
        if not 0.25 <= intensity <= 3:
            raise ValueError("intensity must be between 0.25 and 3")
        self.scenario, self.intensity, self.scenario_elapsed_s = key, intensity, 0.0

    # -- one simulation step -------------------------------------------------------------

    def _drive(self, t: float) -> tuple[float, bool, str]:
        """(current A, charging, operating mode) for the current scenario. Discharge > 0."""
        sc = self.scenario
        if sc in ("parked_healthy", "post_charge_heating"):
            return 0.3, False, "parked"
        if sc == "charging_healthy":
            return -18.0, True, "charging"
        ride = 18 + 8 * math.sin(t / 23) + 4 * math.sin(t / 7)
        return max(2.0, ride), False, "riding"

    def _faults(self, t: float) -> None:
        heat, volt = [0.0] * GROUPS, [0.0] * GROUPS
        ramp = min(1.0, t / 90)  # faults build over ~1.5 min
        if self.scenario == "cell_imbalance":
            heat[3] = 30.0 * self.intensity * ramp
            volt[3] = -0.16 * self.intensity * ramp
        elif self.scenario == "post_charge_heating":
            # a persistent fault that keeps growing (8 W rising towards 40 W)
            heat[2] = min(40.0, 8.0 + 0.08 * t) * self.intensity * ramp
            volt[2] = -0.06 * self.intensity * ramp
        elif self.scenario == "recovery":
            # residual fault decays away
            heat = [h * math.exp(-1 / 20) for h in self.fault_heat_w]
            volt = [v * math.exp(-1 / 20) for v in self.fault_voltage_v]
        self.fault_heat_w, self.fault_voltage_v = heat, volt

    def step(self, now: datetime, dt: float = 1.0) -> TelemetryPacket | None:
        """Advance `dt` seconds and return a packet, or None while paused (no data → stale)."""
        if self.paused:
            return None
        self.scenario_elapsed_s += dt
        t = self.scenario_elapsed_s
        self.ambient_c = scenario_ambient(self.scenario)
        current, charging, mode = self._drive(t)
        self._faults(t)

        mean = sum(self.temps_c) / GROUPS
        for g in range(GROUPS):
            heat_in = current**2 * GROUP_RESISTANCE_OHM + self.fault_heat_w[g]
            loss = COOLING_W_PER_K * (self.temps_c[g] - self.ambient_c)
            share = COUPLING_W_PER_K * (mean - self.temps_c[g])
            self.temps_c[g] += dt * (heat_in - loss + share) / HEAT_CAPACITY_J_PER_K
        self.soc_pct = max(5.0, min(100.0, self.soc_pct - current * dt / 3600 / PACK_CAPACITY_AH * 100))
        self.sequence += 1

        temps: list[float | None] = [round(x + self.rng.gauss(0, 0.08), 2) for x in self.temps_c]
        volts: list[float | None] = [
            round(
                ocv(self.soc_pct)
                - current * GROUP_RESISTANCE_OHM / 4
                + self.fault_voltage_v[g]
                + self.rng.gauss(0, 0.003),
                4,
            )
            for g in range(GROUPS)
        ]
        status = "ok"
        if self.scenario == "sensor_dropout":
            p_missing = min(1.0, t / 40)  # sensors fail progressively, fully gone after ~40 s
            temps = [None if self.rng.random() < p_missing else x for x in temps]
            status = "fault" if p_missing >= 1 else "degraded"

        valid_t = [x for x in temps if x is not None]
        valid_v = [x for x in volts if x is not None]
        return TelemetryPacket(
            vehicle_id=self.vehicle_id,
            pack_id=self.pack_id,
            timestamp=now,
            sequence=self.sequence,
            max_cell_temp_c=max(valid_t) if valid_t else None,
            min_cell_temp_c=min(valid_t) if valid_t else None,
            cell_voltage_delta_v=round(max(valid_v) - min(valid_v), 4) if valid_v else None,
            current_a=round(current, 2),
            soc_pct=round(self.soc_pct, 2),
            ambient_temp_c=round(self.ambient_c, 1),
            cell_temps_c=temps,
            cell_voltages_v=volts,
            pack_voltage_v=round(sum(valid_v) / len(valid_v) * CELLS_IN_SERIES, 2) if valid_v else 0.0,
            charging=charging,
            operating_mode=mode,  # type: ignore[arg-type]
            sensor_status=status,  # type: ignore[arg-type]
            synthetic=True,
        )


DEFAULT_FLEET: list[tuple[str, str]] = [
    ("EV-001", "healthy_ride"),
    ("EV-002", "healthy_ride"),
    ("EV-003", "parked_healthy"),
    ("EV-004", "hot_ambient"),
    ("EV-005", "charging_healthy"),
]


def make_fleet(n: int = 5, seed: int = 2026) -> dict[str, VehicleSim]:
    fleet: dict[str, VehicleSim] = {}
    for i in range(n):
        vid, sc = DEFAULT_FLEET[i] if i < len(DEFAULT_FLEET) else (f"EV-{i + 1:03d}", "healthy_ride")
        v = VehicleSim(vid, f"PK-{vid[3:]}", seed + i)
        v.set_scenario(sc)
        v.ambient_c = scenario_ambient(sc)  # start settled, not warming up from 31 °C
        v.temps_c = [v.ambient_c + 1 + v.rng.uniform(-0.3, 0.3) for _ in v.temps_c]
        fleet[vid] = v
    return fleet
