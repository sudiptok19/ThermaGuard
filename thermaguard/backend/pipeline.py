"""Live view of the stream pipeline for the dashboard's Pipeline page.

What the backend can see for itself (decisions and rider alerts it consumes), plus who is
connected to each Condense consumer group. Group members are read with Kafka's admin API every
10 s; a member on a private 10.x address is running inside the Condense cluster network. Other
addresses (e.g. a laptop's public IP) are never sent to the browser, only "outside Condense".
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from thermaguard.contracts import utcnow
from thermaguard.settings import KafkaSettings, Topics

log = logging.getLogger("thermaguard.pipeline")
PROBE_EVERY_S = 10


class Rate:
    """Events per second over a sliding window (monotonic clock)."""

    def __init__(self, window_s: float = 10.0) -> None:
        self.window_s = window_s
        self.times: deque[float] = deque()
        self.total = 0
        self.last_at: datetime | None = None

    def add(self) -> None:
        now = time.monotonic()
        self.times.append(now)
        self.total += 1
        self.last_at = utcnow()
        self._trim(now)

    def _trim(self, now: float) -> None:
        while self.times and self.times[0] < now - self.window_s:
            self.times.popleft()

    def per_s(self) -> float:
        self._trim(time.monotonic())
        return round(len(self.times) / self.window_s, 2)


def where(host: str) -> str:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "unknown"
    return "condense" if ip in ipaddress.ip_network("10.0.0.0/8") else "outside"


@dataclass
class GroupInfo:
    group: str
    state: str
    members: int
    inside_condense: int
    outside: int
    hosts: list[str] = field(default_factory=list)  # only private Condense addresses

    def public(self) -> dict:
        return {
            "group": self.group,
            "state": self.state,
            "members": self.members,
            "inside_condense": self.inside_condense,
            "outside": self.outside,
            "hosts": self.hosts,
        }


class PipelineStats:
    def __init__(self, topics: Topics) -> None:
        self.topics = topics
        self.decisions = Rate()
        self.rider_alerts = Rate()
        self.groups: dict[str, GroupInfo] = {}
        self.groups_checked_at: datetime | None = None
        self.probe_error: str | None = None
        self.in_process = False  # local mode: engine + notifier run inside the backend

    def snapshot_groups(self) -> dict:
        if self.in_process:
            local = {"state": "in-process", "members": 1, "inside_condense": 0, "outside": 0, "hosts": []}
            return {
                "risk_engine": {"group": self.topics.group("risk_engine"), **local},
                "rider_notifier": {"group": self.topics.group("rider_notifier"), **local},
            }
        return {k: g.public() for k, g in self.groups.items()}

    async def probe_once(self, kafka: KafkaSettings) -> None:
        from aiokafka.admin import AIOKafkaAdminClient

        names = {
            "risk_engine": self.topics.group("risk_engine"),
            "rider_notifier": self.topics.group("rider_notifier"),
        }
        admin = AIOKafkaAdminClient(
            client_id="vortex_backend_probe", request_timeout_ms=8000, **kafka.client_kwargs()
        )
        await admin.start()
        try:
            resp = await admin.describe_consumer_groups(list(names.values()))
            by_id = {}
            for r in resp:
                for g in r.groups:
                    by_id[g[1]] = g
            out: dict[str, GroupInfo] = {}
            for key, gid in names.items():
                g = by_id.get(gid)
                hosts = [m[2].lstrip("/") for m in g[5]] if g else []
                places = [where(h) for h in hosts]
                out[key] = GroupInfo(
                    group=gid,
                    state=str(g[2]) if g else "Unknown",
                    members=len(hosts),
                    inside_condense=places.count("condense"),
                    outside=len(hosts) - places.count("condense"),
                    hosts=[h for h, p in zip(hosts, places, strict=True) if p == "condense"],
                )
            self.groups, self.groups_checked_at, self.probe_error = out, utcnow(), None
        finally:
            await admin.close()

    async def run_probe(self, kafka: KafkaSettings) -> None:
        while True:
            try:
                await self.probe_once(kafka)
            except Exception as e:  # noqa: BLE001 - the page shows "unknown" instead of failing
                self.probe_error = type(e).__name__
                log.warning("consumer-group probe failed: %s", self.probe_error)
            await asyncio.sleep(PROBE_EVERY_S)
