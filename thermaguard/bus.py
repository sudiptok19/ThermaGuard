"""Message bus with two interchangeable implementations.

- `KafkaBus`: Condense's Kafka cluster (SASL/SCRAM), via aiokafka.
- `MemoryBus`: in-process fallback with the same interface, for tests and for demos when the
  cluster is unreachable. Each consumer group gets every message once; members of one group
  share them (like Kafka, minus partitions).

Messages are UTF-8 JSON bytes keyed by vehicle id, so one vehicle's readings stay in order.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from thermaguard.settings import KafkaSettings, Settings


@dataclass(frozen=True)
class Message:
    topic: str
    key: str | None
    value: bytes
    timestamp_ms: int | None = None  # broker/append time, used for stream lag


class Bus(Protocol):
    mode: str

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def publish(self, topic: str, key: str | None, value: bytes) -> None: ...
    def subscribe(
        self, topics: list[str], group: str, *, from_beginning: bool = False
    ) -> AsyncIterator[Message]: ...


class MemoryBus:
    mode = "local"

    def __init__(self, maxsize: int = 10_000) -> None:
        self._maxsize = maxsize
        # topic -> group -> queue
        self._queues: dict[str, dict[str, asyncio.Queue[Message]]] = defaultdict(dict)

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def publish(self, topic: str, key: str | None, value: bytes) -> None:
        loop = asyncio.get_running_loop()
        msg = Message(topic, key, value, int(loop.time() * 1000))
        for q in self._queues[topic].values():
            if q.full():  # drop the oldest rather than block producers
                q.get_nowait()
            q.put_nowait(msg)

    def _queue(self, topic: str, group: str) -> asyncio.Queue[Message]:
        return self._queues[topic].setdefault(group, asyncio.Queue(self._maxsize))

    async def subscribe(
        self, topics: list[str], group: str, *, from_beginning: bool = False
    ) -> AsyncIterator[Message]:
        queues = [self._queue(t, group) for t in topics]
        if len(queues) == 1:
            while True:
                yield await queues[0].get()
        merged: asyncio.Queue[Message] = asyncio.Queue()

        async def pump(q: asyncio.Queue[Message]) -> None:
            while True:
                await merged.put(await q.get())

        tasks = [asyncio.create_task(pump(q)) for q in queues]
        try:
            while True:
                yield await merged.get()
        finally:
            for t in tasks:
                t.cancel()


class KafkaBus:
    mode = "condense"

    def __init__(self, kafka: KafkaSettings, client_id: str) -> None:
        self._kafka = kafka
        self._client_id = client_id
        self._producer = None

    async def start(self) -> None:
        from aiokafka import AIOKafkaProducer

        self._producer = AIOKafkaProducer(
            client_id=self._client_id,
            acks="all",
            enable_idempotence=True,
            linger_ms=20,
            compression_type="gzip",
            **self._kafka.client_kwargs(),
        )
        await self._producer.start()

    async def stop(self) -> None:
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None

    async def publish(self, topic: str, key: str | None, value: bytes) -> None:
        if self._producer is None:
            raise RuntimeError("KafkaBus.start() was not called")
        await self._producer.send(topic, value=value, key=key.encode() if key else None)

    async def subscribe(
        self, topics: list[str], group: str, *, from_beginning: bool = False
    ) -> AsyncIterator[Message]:
        from aiokafka import AIOKafkaConsumer

        consumer = AIOKafkaConsumer(
            *topics,
            group_id=group,
            client_id=self._client_id,
            auto_offset_reset="earliest" if from_beginning else "latest",
            enable_auto_commit=True,
            **self._kafka.client_kwargs(),
        )
        await consumer.start()
        try:
            async for rec in consumer:
                yield Message(
                    rec.topic,
                    rec.key.decode() if rec.key else None,
                    rec.value,
                    rec.timestamp,
                )
        finally:
            await consumer.stop()


def make_bus(settings: Settings, client_id: str) -> Bus:
    if settings.stream_mode == "condense":
        assert settings.kafka is not None
        return KafkaBus(settings.kafka, client_id)
    return MemoryBus()
