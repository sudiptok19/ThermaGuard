"""Check the Condense Kafka connection using `.env`. Prints only non-secret results.

uv run python -m scripts.kafka_check              # login + topic check
uv run python -m scripts.kafka_check --roundtrip  # also write + read one probe message
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient

from thermaguard.settings import load_settings


def ok(msg: str) -> None:
    print(f"  ✔ {msg}")


def fail(msg: str) -> None:
    print(f"  ✘ {msg}")


async def main(roundtrip: bool) -> int:
    try:
        s = load_settings()
    except ValueError as e:
        fail(str(e))
        return 2
    if s.kafka is None:
        fail("STREAM_MODE is local (no KAFKA_BOOTSTRAP_SERVERS in .env); nothing to check")
        return 2
    k = s.kafka
    print(f"Condense Kafka check: {k.bootstrap_servers} · {k.security_protocol} · {k.sasl_mechanism}")

    admin = AIOKafkaAdminClient(client_id="vortex_check", request_timeout_ms=15000, **k.client_kwargs())
    try:
        await admin.start()
        ok("connected and authenticated")
        visible = set(await admin.list_topics())
    except Exception as e:  # noqa: BLE001 - report any connection/auth failure plainly
        fail(f"connect/login failed: {type(e).__name__}: {e}")
        return 1
    finally:
        await admin.close()

    missing = [t for t in s.topics.all() if t not in visible]
    for t in s.topics.all():
        (ok if t in visible else fail)(
            f"topic {t}" + ("" if t in visible else " is missing: create it in Condense")
        )
    others = sorted(t for t in visible if not t.startswith("__") and t not in s.topics.all())
    if others:
        print(f"  · other visible topics: {', '.join(others)}")
    if missing:
        return 1

    if roundtrip:
        topic = s.topics.health
        probe = json.dumps({"type": "probe", "at_ms": int(time.time() * 1000)}).encode()
        producer = AIOKafkaProducer(client_id="vortex_check", acks="all", **k.client_kwargs())
        await producer.start()
        try:
            meta = await producer.send_and_wait(topic, value=probe, key=b"probe")
        finally:
            await producer.stop()
        consumer = AIOKafkaConsumer(client_id="vortex_check", **k.client_kwargs())
        await consumer.start()
        try:
            tp = TopicPartition(topic, meta.partition)
            consumer.assign([tp])
            consumer.seek(tp, meta.offset)
            rec = await asyncio.wait_for(consumer.getone(), timeout=15)
        finally:
            await consumer.stop()
        if rec.value == probe:
            ok(f"round trip via {topic} (partition {meta.partition}, offset {meta.offset})")
        else:
            fail("round trip read back a different message")
            return 1
    print("Condense Kafka check: PASS")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--roundtrip", action="store_true")
    sys.exit(asyncio.run(main(ap.parse_args().roundtrip)))
