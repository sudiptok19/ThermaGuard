"""Kolkata geography for the SIMULATED fleet map.

Charging stations are ILLUSTRATIVE: placed near well-known Kolkata areas for the demo, not a list
of real stations or operators. Routes are simple loops between landmarks (straight segments),
so simulated vehicles move plausibly around the city; they do not follow real streets exactly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

CITY = {"name": "Kolkata", "center": (22.5626, 88.3830), "zoom": 12}


@dataclass(frozen=True)
class Station:
    station_id: str
    name: str
    area: str
    lat: float
    lon: float
    chargers: int
    illustrative: bool = True


STATIONS: list[Station] = [
    Station("CS-01", "Charging hub · Salt Lake Sector V", "Salt Lake", 22.5735, 88.4331, 8),
    Station("CS-02", "Charging point · Park Street", "Park Street", 22.5534, 88.3527, 4),
    Station("CS-03", "Charging hub · New Town Eco Park", "New Town", 22.6012, 88.4673, 10),
    Station("CS-04", "Charging point · Howrah Station", "Howrah", 22.5830, 88.3431, 6),
    Station("CS-05", "Charging point · Gariahat", "Gariahat", 22.5183, 88.3664, 4),
    Station("CS-06", "Charging point · Dum Dum", "Dum Dum", 22.6229, 88.4213, 4),
    Station("CS-07", "Charging point · Esplanade", "Esplanade", 22.5649, 88.3516, 6),
    Station("CS-08", "Charging point · Behala", "Behala", 22.4988, 88.3124, 4),
]

# Loops between landmarks (lat, lon). The last point connects back to the first.
ROUTES: dict[str, list[tuple[float, float]]] = {
    "central": [  # Esplanade - Park Street - Ballygunge - Gariahat - Rashbehari - Hazra
        (22.5649, 88.3516),
        (22.5534, 88.3527),
        (22.5380, 88.3640),
        (22.5266, 88.3657),
        (22.5183, 88.3664),
        (22.5190, 88.3480),
        (22.5265, 88.3460),
        (22.5440, 88.3470),
    ],
    "east": [  # Sector V - New Town - Eco Park - Baguiati - Ultadanga - Salt Lake CK
        (22.5735, 88.4331),
        (22.5850, 88.4600),
        (22.6012, 88.4673),
        (22.6150, 88.4280),
        (22.5930, 88.3920),
        (22.5850, 88.4080),
        (22.5760, 88.4180),
    ],
    "north": [  # Howrah - Howrah Bridge - Burrabazar - Shyambazar - Dum Dum - Belgachia
        (22.5830, 88.3431),
        (22.5851, 88.3468),
        (22.5790, 88.3560),
        (22.6020, 88.3720),
        (22.6229, 88.4213),
        (22.6080, 88.3880),
        (22.5950, 88.3700),
    ],
    "south": [  # Behala - Tollygunge - Jadavpur - Gariahat - Alipore
        (22.4988, 88.3124),
        (22.4980, 88.3460),
        (22.4990, 88.3710),
        (22.5183, 88.3664),
        (22.5320, 88.3320),
        (22.5100, 88.3200),
    ],
}


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def bearing_deg(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    y = math.sin(lon2 - lon1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def route_length_km(route: list[tuple[float, float]]) -> float:
    return sum(distance_km(route[i], route[(i + 1) % len(route)]) for i in range(len(route)))


def point_along(route: list[tuple[float, float]], km: float) -> tuple[tuple[float, float], float]:
    """Position and heading `km` along a closed loop (wraps around)."""
    total = route_length_km(route)
    km %= total
    for i in range(len(route)):
        a, b = route[i], route[(i + 1) % len(route)]
        seg = distance_km(a, b)
        if km <= seg or i == len(route) - 1:
            f = 0.0 if seg == 0 else min(1.0, km / seg)
            return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), bearing_deg(a, b)
        km -= seg
    return route[0], 0.0  # unreachable


def nearest_station(p: tuple[float, float]) -> tuple[Station, float]:
    s = min(STATIONS, key=lambda s: distance_km(p, (s.lat, s.lon)))
    return s, distance_km(p, (s.lat, s.lon))
