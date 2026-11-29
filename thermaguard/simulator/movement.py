"""Where each SIMULATED vehicle is in Kolkata (positions only; no effect on the battery model).

Riding vehicles drive their loop at a varying city speed (about 15-32 km/h). Parked vehicles stay
where they stopped. A vehicle switched to charging moves to the nearest (illustrative) charging
station and stays there; when it rides again it rejoins its loop where it left it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

from thermaguard.contracts import VehiclePosition
from thermaguard.geo import ROUTES, nearest_station, point_along, route_length_km
from thermaguard.simulator.model import VehicleSim

ROUTE_ORDER = ["central", "east", "north", "south"]


@dataclass
class Mover:
    vehicle_id: str
    route: str
    km: float
    t: float = 0.0
    station: str | None = None
    last: tuple[float, float] = field(default=(0.0, 0.0))
    heading: float = 0.0

    def __post_init__(self) -> None:
        self.last, self.heading = point_along(ROUTES[self.route], self.km)

    def step(self, v: VehicleSim, now: datetime, dt: float) -> VehiclePosition | None:
        if v.paused:
            return None  # no data -> the map shows the last position as stale
        self.t += dt
        mode = (
            "charging"
            if v.scenario == "charging_healthy"
            else ("parked" if v.scenario in ("parked_healthy", "post_charge_heating") else "riding")
        )
        speed = 0.0
        place = None
        if mode == "riding":
            self.station = None
            speed = 24 + 8 * math.sin(self.t / 37) + 3 * math.sin(self.t / 11)
            self.km += speed * dt / 3600
            self.last, self.heading = point_along(ROUTES[self.route], self.km)
        elif mode == "charging":
            st, _ = nearest_station(self.last) if self.station is None else (None, 0)
            if st is not None:
                self.station = st.station_id
                self.last = (st.lat, st.lon)
            place = f"charging at {self.station}"
        else:
            place = "parked"
        return VehiclePosition(
            vehicle_id=self.vehicle_id,
            timestamp=now,
            latitude=round(self.last[0], 6),
            longitude=round(self.last[1], 6),
            speed_kmh=round(speed, 1),
            heading_deg=round(self.heading, 0),
            mode=mode,
            place=place,
            route=self.route,
        )


def make_movers(fleet: dict[str, VehicleSim]) -> dict[str, Mover]:
    out: dict[str, Mover] = {}
    for i, vid in enumerate(fleet):
        route = ROUTE_ORDER[i % len(ROUTE_ORDER)]
        start = (i * 2.7) % route_length_km(ROUTES[route])
        out[vid] = Mover(vid, route, start)
    return out
