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
from aiokafka.admin import AIOKafkaAdminClient, NewTopic

from thermaguard.settings import load_settings


def ok(msg: str) -> None:
    print(f"  ✔ {msg}")


def fail(msg: str) -> None:
    print(f"  ✘ {msg}")


async def engine_members(k, group: str) -> list[str]:
    """Hosts of the consumers in the risk engine's group (empty = engine not connected)."""
    admin = AIOKafkaAdminClient(client_id="vortex_check", **k.client_kwargs())
    await admin.start()
    try:
        g = (await admin.describe_consumer_groups([group]))[0].groups[0]
        return [m[2].lstrip("/") for m in g[5]]
    finally:
        await admin.close()


async def main(roundtrip: bool, create: bool = False, engine: bool = False, notifier: bool = False) -> int:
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
        if create:
            todo = [t for t in s.topics.all() if t not in visible]
            if todo:
                # 3 partitions (ordering is per vehicle key); replication = brokers, at most 3
                brokers = len((await admin.describe_cluster())["brokers"])
                rf = max(1, min(3, brokers))
                resp = await admin.create_topics([NewTopic(t, 3, rf) for t in todo])
                for name, code, *rest in resp.topic_errors:  # errors come back per topic, not raised
                    if code == 0:
                        ok(f"created {name} (3 partitions, replication {rf} of {brokers} brokers)")
                    else:
                        fail(f"could not create {name}: error {code} {rest[0] if rest else ''}".rstrip())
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
    if engine:
        hosts = await engine_members(k, s.topics.group("risk_engine"))
        if hosts:
            ok(f"risk engine connected ({len(hosts)} consumer(s): {', '.join(hosts)})")
        else:
            fail("risk engine not connected: deploy it in Condense Pipelines, or use --local-engine")
            return 3
    if notifier:
        hosts = await engine_members(k, s.topics.group("rider_notifier"))
        if hosts:
            ok(f"rider notifier connected ({len(hosts)} consumer(s): {', '.join(hosts)})")
        else:
            fail("rider notifier not connected: deploy it in Condense (SERVICE=notifier)")
            return 3
    print("Condense Kafka check: PASS")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--roundtrip", action="store_true")
    ap.add_argument("--create-topics", action="store_true", help="create missing vortex_ topics")
    ap.add_argument("--engine", action="store_true", help="check the risk engine's consumer group")
    ap.add_argument("--notifier", action="store_true", help="check the rider notifier's consumer group")
    a = ap.parse_args()
    sys.exit(asyncio.run(main(a.roundtrip, a.create_topics, a.engine, a.notifier)))
