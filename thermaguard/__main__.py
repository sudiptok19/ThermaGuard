"""Container entry point: `python -m thermaguard` starts the service named by SERVICE.

SERVICE=processor (default)  risk engine      vortex_telemetry_raw   -> vortex_risk_decisions
SERVICE=notifier             rider notifier   vortex_risk_decisions  -> vortex_rider_alerts
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

SERVICES = ("processor", "notifier")


def main() -> None:
    name = (os.environ.get("SERVICE") or "processor").strip().lower()
    if name not in SERVICES:
        sys.exit(f"SERVICE must be one of {', '.join(SERVICES)} (got {name!r})")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if name == "notifier":
        from thermaguard.notifier.__main__ import main as run
    else:
        from thermaguard.processor.__main__ import main as run
    asyncio.run(run())


if __name__ == "__main__":
    main()
