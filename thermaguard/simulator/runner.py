"""Publishes SYNTHETIC telemetry for a small fleet once per second, plus a control API.

The control API (scenarios, pause/resume) binds to 127.0.0.1 only; the backend proxies it
for admins. It never touches the risk logic: it only changes what the fake battery does.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from thermaguard.bus import Bus
from thermaguard.contracts import utcnow
from thermaguard.simulator.model import SCENARIOS, VehicleSim, intensity_label
from thermaguard.simulator.movement import Mover

log = logging.getLogger("thermaguard.simulator")


class ScenarioRequest(BaseModel):
    scenario: str
    intensity: float = Field(default=1.0, ge=0.25, le=3.0)


def vehicle_view(v: VehicleSim) -> dict:
    sc = SCENARIOS[v.scenario]
    return {
        "vehicle_id": v.vehicle_id,
        "scenario": v.scenario,
        "scenario_label": sc.label,
        "scenario_elapsed_s": round(v.scenario_elapsed_s, 1),
        "paused": v.paused,
        "intensity": v.intensity,
        "intensity_label": intensity_label(v.intensity),
    }


def control_app(fleet: dict[str, VehicleSim]) -> FastAPI:
    app = FastAPI(title="ThermaGuard simulator control (SIMULATION ONLY)")

    def get(vid: str) -> VehicleSim:
        if vid not in fleet:
            raise HTTPException(404, "unknown vehicle")
        return fleet[vid]

    @app.get("/scenarios")
    def scenarios() -> list[dict]:
        return [
            {"key": s.key, "label": s.label, "description": s.description, "expected": s.expected}
            for s in SCENARIOS.values()
        ]

    @app.get("/vehicles")
    def vehicles() -> list[dict]:
        return [vehicle_view(v) for v in fleet.values()]

    @app.post("/vehicles/{vid}/scenario")
    def set_scenario(vid: str, body: ScenarioRequest) -> dict:
        v = get(vid)
        if body.scenario not in SCENARIOS:
            raise HTTPException(422, "unknown scenario")
        v.set_scenario(body.scenario, body.intensity)
        log.info("scenario %s -> %s %s", vid, body.scenario, intensity_label(body.intensity))
        return vehicle_view(v)

    @app.post("/vehicles/{vid}/pause")
    def pause(vid: str) -> dict:
        v = get(vid)
        v.paused = True
        return vehicle_view(v)

    @app.post("/vehicles/{vid}/resume")
    def resume(vid: str) -> dict:
        v = get(vid)
        v.paused = False
        return vehicle_view(v)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "vehicles": len(fleet)}

    return app


async def publish_loop(
    bus: Bus,
    topic: str,
    fleet: dict[str, VehicleSim],
    interval_s: float = 1.0,
    positions_topic: str | None = None,
    movers: dict[str, Mover] | None = None,
) -> None:
    """Telemetry every second; vehicle positions every 2 s on their own topic (if given)."""
    loop = asyncio.get_running_loop()
    next_tick = loop.time()
    sent = failed = tick = 0
    while True:
        now = utcnow()
        tick += 1
        if positions_topic and movers:
            for vid, m in movers.items():
                pos = m.step(fleet[vid], now, interval_s)
                if pos is not None and tick % 2 == 0:
                    # positions are best-effort; telemetry matters more
                    with contextlib.suppress(Exception):
                        await bus.publish(positions_topic, vid, pos.model_dump_json().encode())
        for v in fleet.values():
            pkt = v.step(now, interval_s)
            if pkt is not None:
                try:
                    await bus.publish(topic, v.vehicle_id, pkt.model_dump_json().encode())
                    sent += 1
                except Exception as e:  # a broker hiccup must not stop the data source
                    failed += 1
                    if failed == 1 or failed % 100 == 0:
                        log.warning("publish failed (%d so far): %s; continuing", failed, type(e).__name__)
        if sent and sent % 300 < len(fleet):
            log.info("published %d packets", sent)
        next_tick += interval_s
        await asyncio.sleep(max(0.0, next_tick - loop.time()))
