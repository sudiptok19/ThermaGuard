"""Risk processor service: vortex_telemetry_raw -> engine -> vortex_risk_decisions.

Invalid packets go to vortex_telemetry_rejected with reasons (never silently dropped), and
pipeline health (rates, lag, alert latency) goes to vortex_system_health every 2 s.
"""

from __future__ import annotations

import asyncio
import json
import logging
import statistics
import time
from collections import deque
from pathlib import Path

import yaml
from pydantic import ValidationError

from thermaguard.bus import Bus, Message
from thermaguard.contracts import RejectedPacket, RiskDecision, SystemHealth, TelemetryPacket, utcnow
from thermaguard.engine.config import Thresholds
from thermaguard.engine.engine import RiskEngine
from thermaguard.engine.features import implausible_reasons
from thermaguard.settings import ROOT, Topics

log = logging.getLogger("thermaguard.processor")


def load_thresholds(path: Path = ROOT / "config" / "thresholds.yaml") -> Thresholds:
    return Thresholds.from_dict(yaml.safe_load(path.read_text()))


class Processor:
    def __init__(self, bus: Bus, topics: Topics, thresholds: Thresholds) -> None:
        self.bus, self.topics = bus, topics
        self.engine = RiskEngine(thresholds)
        self.accepted = self.rejected = self.duplicates = self.late = 0
        self._recent: deque[float] = deque()  # arrival times (monotonic) of accepted packets
        self._lag_ms: deque[float] = deque(maxlen=200)
        self._alert_latency_ms: deque[float] = deque(maxlen=200)

    async def handle(self, msg: Message) -> RiskDecision | None:
        now = utcnow()
        try:
            pkt = TelemetryPacket.model_validate_json(msg.value)
        except ValidationError as e:
            reasons = [f"{'.'.join(map(str, err['loc'])) or 'packet'}: {err['msg']}" for err in e.errors()]
            await self._reject(msg, reasons)
            return None
        if bad := implausible_reasons(pkt):
            await self._reject(msg, bad, pkt.vehicle_id)
            return None
        out = self.engine.process(pkt, now)
        if out.status == "duplicate":
            self.duplicates += 1
            return None
        if out.status == "late":
            self.late += 1
            return None
        self.accepted += 1
        self._recent.append(time.monotonic())
        if msg.timestamp_ms and self.bus.mode == "condense":
            self._lag_ms.append(max(0.0, now.timestamp() * 1000 - msg.timestamp_ms))
        d = out.decision
        assert d is not None
        if d.state_changed and d.risk_state in ("WATCH", "CRITICAL"):
            # event time -> decision ready: how fast an alert reaches the pipeline output
            self._alert_latency_ms.append((now - pkt.timestamp).total_seconds() * 1000)
            log.info("%s %s -> %s (score %d)", d.vehicle_id, d.previous_state, d.risk_state, d.risk_score)
        await self._publish(d)
        return d

    async def _publish(self, d: RiskDecision) -> None:
        await self.bus.publish(self.topics.decisions, d.vehicle_id, d.model_dump_json().encode())

    async def _reject(self, msg: Message, reasons: list[str], vehicle_id: str | None = None) -> None:
        self.rejected += 1
        if vehicle_id is None:
            try:
                vehicle_id = str(json.loads(msg.value).get("vehicle_id")) or None
            except (ValueError, AttributeError):
                vehicle_id = msg.key
        rej = RejectedPacket(
            received_at=utcnow(),
            vehicle_id=vehicle_id,
            reasons=reasons,
            raw=msg.value[:8192].decode("utf-8", "replace"),
        )
        await self.bus.publish(self.topics.rejected, vehicle_id, rej.model_dump_json().encode())

    async def check_stale(self) -> None:
        for d in self.engine.check_stale(utcnow()):
            log.info("%s visibility lost -> %s", d.vehicle_id, d.risk_state)
            await self._publish(d)

    def health(self) -> SystemHealth:
        cutoff = time.monotonic() - 10
        while self._recent and self._recent[0] < cutoff:
            self._recent.popleft()

        def pct(xs: deque[float], q: int) -> float | None:
            if not xs:
                return None
            if len(xs) == 1:
                return round(xs[0], 1)
            return round(statistics.quantiles(xs, n=100)[q - 1], 1)

        return SystemHealth(
            stream_mode="condense" if self.bus.mode == "condense" else "local",
            events_per_s=round(len(self._recent) / 10, 2),
            accepted_total=self.accepted,
            rejected_total=self.rejected,
            duplicate_total=self.duplicates,
            late_total=self.late,
            stale_vehicles=sorted(v for v, s in self.engine.vehicles.items() if s.stale),
            stream_lag_ms=round(statistics.median(self._lag_ms), 1) if self._lag_ms else None,
            alert_latency_p50_ms=pct(self._alert_latency_ms, 50),
            alert_latency_p95_ms=pct(self._alert_latency_ms, 95),
            at=utcnow(),
        )

    async def run(self) -> None:
        async def housekeeping() -> None:
            while True:
                await asyncio.sleep(2)
                try:
                    await self.check_stale()
                    h = self.health()
                    await self.bus.publish(self.topics.health, "processor", h.model_dump_json().encode())
                except Exception as e:  # keep housekeeping alive through broker hiccups
                    log.warning("housekeeping publish failed: %s; retrying in 2 s", type(e).__name__)

        hk = asyncio.create_task(housekeeping())
        try:
            async for msg in self.bus.subscribe([self.topics.telemetry], self.topics.group("risk_engine")):
                try:
                    await self.handle(msg)
                except Exception:  # one bad message must not stop the pipeline
                    log.exception("failed to process a message from %s", msg.key)
        finally:
            hk.cancel()
