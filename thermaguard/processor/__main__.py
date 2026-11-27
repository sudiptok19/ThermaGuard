"""uv run python -m thermaguard.processor"""

from __future__ import annotations

import asyncio
import logging

from thermaguard.bus import make_bus
from thermaguard.processor.service import Processor, load_thresholds
from thermaguard.settings import load_settings


async def main() -> None:
    settings = load_settings()
    bus = make_bus(settings, "vortex_risk_processor")
    await bus.start()
    logging.info(
        "risk processor: %s -> %s (%s mode) · ILLUSTRATIVE thresholds",
        settings.topics.telemetry,
        settings.topics.decisions,
        settings.stream_mode,
    )
    try:
        await Processor(bus, settings.topics, load_thresholds()).run()
    finally:
        await bus.stop()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(main())
