"""uv run python -m thermaguard.processor

In a container (Condense Application): set the KAFKA_* variables in the platform's environment
settings; REQUIRE_KAFKA=1 refuses to fall back to the in-memory bus, and HEALTH_PORT serves a
small JSON status at /healthz.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys

from thermaguard.bus import make_bus
from thermaguard.processor.service import Processor, load_thresholds
from thermaguard.settings import load_settings

log = logging.getLogger("thermaguard.processor")


async def serve_health(proc: Processor, port: int) -> asyncio.Server:
    """Minimal HTTP status endpoint (no extra dependencies)."""

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(Exception):
            await reader.readline()
            body = proc.health().model_dump_json().encode()
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
                + body
            )
            await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "0.0.0.0", port)


async def main() -> None:
    settings = load_settings()
    if os.environ.get("REQUIRE_KAFKA") == "1" and settings.stream_mode != "condense":
        sys.exit(
            "REQUIRE_KAFKA=1 but no Kafka settings: set KAFKA_BOOTSTRAP_SERVERS, "
            "KAFKA_USERNAME, KAFKA_PASSWORD in the environment"
        )
    bus = make_bus(settings, "vortex_risk_processor")
    await bus.start()
    proc = Processor(bus, settings.topics, load_thresholds())
    if settings.kafka is not None:
        from thermaguard.processor.restore import latest_decisions

        restored = await latest_decisions(settings.kafka, settings.topics.decisions)
        for d in restored.values():
            proc.engine.restore(d)
        alerts = sorted(f"{v}={d.risk_state}" for v, d in restored.items() if d.risk_state != "NORMAL")
        log.info("restored last state of %d vehicles (%s)", len(restored), ", ".join(alerts) or "no alerts")
    health = None
    if port := os.environ.get("HEALTH_PORT"):
        health = await serve_health(proc, int(port))
    log.info(
        "risk processor: %s -> %s (%s mode) · ILLUSTRATIVE thresholds",
        settings.topics.telemetry,
        settings.topics.decisions,
        settings.stream_mode,
    )
    try:
        await proc.run()
    finally:
        if health is not None:
            health.close()
        await bus.stop()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(main())
