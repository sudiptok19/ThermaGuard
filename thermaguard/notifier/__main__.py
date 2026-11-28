"""uv run python -m thermaguard.notifier   (or SERVICE=notifier in the container)

Reads vortex_risk_decisions, publishes rider warnings to vortex_rider_alerts (SIMULATED rider
app). Same environment variables as the risk processor; REQUIRE_KAFKA / HEALTH_PORT work the same.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys

from thermaguard.bus import make_bus
from thermaguard.healthz import serve_health
from thermaguard.notifier.service import NotifierService
from thermaguard.settings import load_settings

log = logging.getLogger("thermaguard.notifier")


async def main() -> None:
    settings = load_settings()
    if os.environ.get("REQUIRE_KAFKA") == "1" and settings.stream_mode != "condense":
        sys.exit(
            "REQUIRE_KAFKA=1 but no Kafka settings: set KAFKA_BOOTSTRAP_SERVERS, "
            "KAFKA_USERNAME, KAFKA_PASSWORD in the environment"
        )
    bus = make_bus(settings, "vortex_rider_notifier")
    await bus.start()
    svc = NotifierService(bus, settings.topics)
    health = None
    if port := os.environ.get("HEALTH_PORT"):
        health = await serve_health(lambda: json.dumps(svc.health()).encode(), int(port))
    log.info(
        "rider notifier: %s -> %s (%s mode) · SIMULATED rider app, advisory only",
        settings.topics.decisions,
        settings.topics.rider_alerts,
        settings.stream_mode,
    )
    try:
        await svc.run()
    finally:
        if health is not None:
            health.close()
        await bus.stop()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(main())
