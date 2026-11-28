"""Restore engine state after a restart from the tail of vortex_risk_decisions.

Reads the last N messages of each partition (no consumer group, read-only) and keeps the newest
decision per vehicle. Bounded by `timeout_s` so a slow broker can't block start-up forever.
"""

from __future__ import annotations

import asyncio
import contextlib
import time

from aiokafka import AIOKafkaConsumer, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient
from pydantic import ValidationError

from thermaguard.contracts import RiskDecision
from thermaguard.settings import KafkaSettings


async def partitions(kafka: KafkaSettings, topic: str) -> list[int]:
    """Partition ids of a topic (the consumer only caches metadata for subscribed topics)."""
    admin = AIOKafkaAdminClient(client_id="vortex_risk_processor_restore", **kafka.client_kwargs())
    await admin.start()
    try:
        meta = await admin.describe_topics([topic])
    finally:
        await admin.close()
    return sorted(p["partition"] for t in meta if t["topic"] == topic for p in t["partitions"])


async def latest_decisions(
    kafka: KafkaSettings, topic: str, per_partition: int = 2000, timeout_s: float = 20.0
) -> dict[str, RiskDecision]:
    consumer = AIOKafkaConsumer(
        client_id="vortex_risk_processor_restore", enable_auto_commit=False, **kafka.client_kwargs()
    )
    await consumer.start()
    latest: dict[str, RiskDecision] = {}
    try:
        tps = [TopicPartition(topic, p) for p in await partitions(kafka, topic)]
        if not tps:
            return latest
        consumer.assign(tps)
        begins = await consumer.beginning_offsets(tps)
        ends = await consumer.end_offsets(tps)
        todo = {tp for tp in tps if ends[tp] > begins[tp]}
        for tp in tps:
            consumer.seek(tp, max(begins[tp], ends[tp] - per_partition))
        deadline = time.monotonic() + timeout_s
        while todo and time.monotonic() < deadline:
            batch = await consumer.getmany(timeout_ms=1000)
            for records in batch.values():
                for r in records:
                    with contextlib.suppress(ValidationError, ValueError):
                        d = RiskDecision.model_validate_json(r.value)
                        old = latest.get(d.vehicle_id)
                        if old is None or d.created_at >= old.created_at:
                            latest[d.vehicle_id] = d
            for tp in list(todo):
                if await consumer.position(tp) >= ends[tp]:
                    todo.discard(tp)
    finally:
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await consumer.stop()
    return latest
