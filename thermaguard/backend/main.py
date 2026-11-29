"""FastAPI app: `uv run uvicorn thermaguard.backend.main:app --port 8000`.

Condense mode: consumes decisions/health from Kafka; the simulator and processor run as their own
processes. Local mode (no Kafka settings): simulator + processor + rider notifier run inside this
process on the in-memory bus, so the whole demo works offline.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import FileResponse

from thermaguard.backend.api import router
from thermaguard.backend.auth import websocket_principal
from thermaguard.backend.db import make_engine, make_sessionmaker
from thermaguard.backend.live import Live
from thermaguard.backend.seed import seed_demo_riders, seed_if_empty
from thermaguard.bus import Bus, MemoryBus, make_bus
from thermaguard.notifier.service import NotifierService
from thermaguard.processor.service import Processor, load_thresholds
from thermaguard.settings import Settings, load_settings
from thermaguard.simulator.model import make_fleet
from thermaguard.simulator.movement import make_movers
from thermaguard.simulator.runner import control_app, publish_loop

log = logging.getLogger("thermaguard.backend")


class HttpSim:
    """Simulator control API of a separate simulator process (localhost only)."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    async def call(self, method: str, path: str, json: dict | None = None) -> Any:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=5) as c:
            r = await c.request(method, path, json=json)
            r.raise_for_status()
            return r.json()


class InProcessSim:
    """Local mode: the same control API, called in-process."""

    def __init__(self, fleet) -> None:  # noqa: ANN001
        self.app = control_app(fleet)

    async def call(self, method: str, path: str, json: dict | None = None) -> Any:
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://sim") as c:
            r = await c.request(method, path, json=json)
            r.raise_for_status()
            return r.json()


def create_app(
    settings: Settings | None = None,
    database_url: str | None = None,
    bus: Bus | None = None,
    run_pipeline: bool | None = None,
) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        eng = make_engine(database_url)
        sm = make_sessionmaker(eng)
        with sm() as db:
            if os.environ.get("SEED_DEMO", "1") != "0":
                if seed_if_empty(db):
                    log.info("seeded demo organisations; credentials in data/demo_credentials.md")
                if seed_demo_riders(db):
                    log.info("added demo riders; credentials appended to data/demo_credentials.md")
        live = Live(sm, settings.topics)
        live.load()
        app.state.sessionmaker, app.state.live = sm, live
        app.state.thresholds = load_thresholds()
        app.state.stream_mode = settings.stream_mode
        b = bus or make_bus(settings, "vortex_backend")
        await b.start()
        tasks = [asyncio.create_task(live.consume(b))]
        if settings.kafka is not None:
            tasks.append(asyncio.create_task(live.pipeline.run_probe(settings.kafka)))
        local = run_pipeline if run_pipeline is not None else isinstance(b, MemoryBus)
        if local:
            fleet = make_fleet(int(os.environ.get("SIM_VEHICLES", "7")))
            app.state.sim = InProcessSim(fleet)
            live.pipeline.in_process = True
            await asyncio.sleep(0)  # let the consumer subscribe before data flows
            proc = Processor(b, settings.topics, app.state.thresholds)
            tasks += [
                asyncio.create_task(proc.run()),
                asyncio.create_task(NotifierService(b, settings.topics).run()),
                asyncio.create_task(
                    publish_loop(
                        b,
                        settings.topics.telemetry,
                        fleet,
                        positions_topic=settings.topics.positions,
                        movers=make_movers(fleet),
                    )
                ),
            ]
            log.info("local mode: simulator + processor + rider notifier running in-process (SYNTHETIC data)")
        elif os.environ.get("EMBED_SIMULATOR") == "1":
            # cloud deploy: the synthetic fleet runs inside this process and publishes to Condense
            # Kafka; the risk engine and rider notifier stay in Condense.
            fleet = make_fleet(int(os.environ.get("SIM_VEHICLES", "7")))
            app.state.sim = InProcessSim(fleet)
            tasks.append(
                asyncio.create_task(
                    publish_loop(
                        b,
                        settings.topics.telemetry,
                        fleet,
                        positions_topic=settings.topics.positions,
                        movers=make_movers(fleet),
                    )
                )
            )
            log.info(
                "condense mode with embedded simulator (SYNTHETIC data) -> %s", settings.topics.telemetry
            )
        else:
            app.state.sim = HttpSim(os.environ.get("SIM_CONTROL_URL", "http://127.0.0.1:8100"))
            log.info("condense mode: consuming %s", settings.topics.decisions)
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            for t in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await t
            await b.stop()
            eng.dispose()

    app = FastAPI(title="ThermaGuard API (advisory prototype, synthetic data)", lifespan=lifespan)
    app.include_router(router)

    @app.websocket("/ws/fleet")
    async def fleet_socket(ws: WebSocket) -> None:
        origin = ws.headers.get("origin")
        if origin and urlparse(origin).netloc != ws.headers.get("host"):
            await ws.close(code=1008)  # cross-site WebSocket attempt
            return
        p = websocket_principal(ws)
        await ws.accept()
        if p is None:
            await ws.close(code=4401)  # dashboard signs out on this code
            return
        if p.role == "rider":
            await ws.close(code=4403)  # the fleet feed is staff-only; riders poll their own vehicles
            return
        await ws.app.state.live.serve(ws, p.org_id)

    mount_frontend(app)
    return app


def mount_frontend(app: FastAPI) -> None:
    """Serve the built dashboard (FRONTEND_DIST) from the same origin as the API, so the session
    cookie and WebSocket need no CORS. Unknown non-API paths return index.html (client routes)."""
    dist = os.environ.get("FRONTEND_DIST")
    if not dist or not Path(dist, "index.html").exists():
        return
    root = Path(dist).resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith(("api/", "ws/")):
            raise HTTPException(404, "Not found.")
        target = (root / path).resolve()
        if path and target.is_file() and root in target.parents:
            return FileResponse(target)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
app = create_app()
