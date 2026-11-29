"""uv run python -m thermaguard.simulator [--vehicles 5] [--control-port 8100]"""

from __future__ import annotations

import argparse
import asyncio
import logging

import uvicorn

from thermaguard.bus import make_bus
from thermaguard.settings import load_settings
from thermaguard.simulator.model import make_fleet
from thermaguard.simulator.movement import make_movers
from thermaguard.simulator.runner import control_app, publish_loop


async def main(args: argparse.Namespace) -> None:
    settings = load_settings()
    bus = make_bus(settings, "vortex_simulator")
    await bus.start()
    fleet = make_fleet(args.vehicles, args.seed)
    logging.info(
        "simulator: %d vehicles -> %s (%s mode) · SYNTHETIC data",
        len(fleet),
        settings.topics.telemetry,
        settings.stream_mode,
    )
    server = uvicorn.Server(
        uvicorn.Config(control_app(fleet), host="127.0.0.1", port=args.control_port, log_level="warning")
    )
    try:
        await asyncio.gather(
            publish_loop(
                bus,
                settings.topics.telemetry,
                fleet,
                positions_topic=settings.topics.positions,
                movers=make_movers(fleet),
            ),
            server.serve(),
        )
    finally:
        await bus.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehicles", type=int, default=5)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--control-port", type=int, default=8100)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(main(ap.parse_args()))
