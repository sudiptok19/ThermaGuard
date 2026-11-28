"""Rider notifier service: vortex_risk_decisions -> policy -> vortex_rider_alerts.

Runs as its own Condense Application (same image as the risk engine, SERVICE=notifier) in its
own consumer group, so it sees every decision without taking any from the backend.
"""

from __future__ import annotations

import logging
import time

from thermaguard.bus import Bus
from thermaguard.contracts import RiderAlert, RiskDecision
from thermaguard.notifier.policy import RiderNotifier
from thermaguard.settings import Topics

log = logging.getLogger("thermaguard.notifier")


class NotifierService:
    def __init__(self, bus: Bus, topics: Topics) -> None:
        self.bus, self.topics = bus, topics
        self.policy = RiderNotifier()
        self.decisions_seen = 0
        self.alerts_sent = 0
        self.started = time.monotonic()

    async def handle(self, raw: bytes) -> RiderAlert | None:
        d = RiskDecision.model_validate_json(raw)
        self.decisions_seen += 1
        alert = self.policy.on_decision(d)
        if alert is not None:
            await self.bus.publish(
                self.topics.rider_alerts, alert.vehicle_id, alert.model_dump_json().encode()
            )
            self.alerts_sent += 1
            log.info("%s rider alert: %s (%s)", alert.vehicle_id, alert.level, alert.risk_state)
        return alert

    def health(self) -> dict:
        return {
            "service": "rider_notifier",
            "decisions_seen": self.decisions_seen,
            "alerts_sent": self.alerts_sent,
            "uptime_s": round(time.monotonic() - self.started),
            "simulated_rider_app": True,
        }

    async def run(self) -> None:
        async for msg in self.bus.subscribe([self.topics.decisions], self.topics.group("rider_notifier")):
            try:
                await self.handle(msg.value)
            except Exception:  # one bad message must not stop the service
                log.exception("failed to handle a decision from %s", msg.key)
