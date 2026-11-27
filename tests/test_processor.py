import asyncio
import json
from datetime import timedelta

from thermaguard.bus import MemoryBus, Message
from thermaguard.contracts import RejectedPacket, RiskDecision, utcnow
from thermaguard.processor.service import Processor, load_thresholds
from thermaguard.settings import Topics
from thermaguard.simulator.model import VehicleSim

TOPICS = Topics()


async def collect(bus: MemoryBus, topic: str):
    sub = bus.subscribe([topic], "test")
    task = asyncio.ensure_future(anext(sub))
    await asyncio.sleep(0)
    return task


def msg(value: bytes, key: str = "EV-T") -> Message:
    return Message(TOPICS.telemetry, key, value)


async def test_valid_packet_becomes_a_published_decision():
    bus = MemoryBus()
    proc = Processor(bus, TOPICS, load_thresholds())
    out = await collect(bus, TOPICS.decisions)
    pkt = VehicleSim("EV-T", "PK-T", 1).step(utcnow())
    d = await proc.handle(msg(pkt.model_dump_json().encode()))
    got = RiskDecision.model_validate_json((await out).value)
    assert d is not None and got.vehicle_id == "EV-T" and got.risk_state == "SENSOR_FAULT"
    assert proc.accepted == 1


async def test_malformed_and_implausible_packets_go_to_rejected_with_reasons():
    bus = MemoryBus()
    proc = Processor(bus, TOPICS, load_thresholds())
    rejected = await collect(bus, TOPICS.rejected)
    await proc.handle(msg(b'{"vehicle_id": "EV-X", "sequence": -1}'))
    r = RejectedPacket.model_validate_json((await rejected).value)
    assert r.vehicle_id == "EV-X" and any("sequence" in x for x in r.reasons)

    rejected = await collect(bus, TOPICS.rejected)
    pkt = VehicleSim("EV-T", "PK-T", 1).step(utcnow()).model_copy(update={"max_cell_temp_c": 900.0})
    await proc.handle(msg(pkt.model_dump_json().encode()))
    r = RejectedPacket.model_validate_json((await rejected).value)
    assert r.reasons == ["temperature_out_of_range"]

    rejected = await collect(bus, TOPICS.rejected)
    await proc.handle(msg(b"not json at all", key="EV-Y"))
    assert RejectedPacket.model_validate_json((await rejected).value).vehicle_id == "EV-Y"
    assert proc.rejected == 3 and proc.accepted == 0


async def test_duplicates_counted_and_health_reported():
    bus = MemoryBus()
    proc = Processor(bus, TOPICS, load_thresholds())
    sim = VehicleSim("EV-T", "PK-T", 1)
    t0 = utcnow()
    for i in range(30):
        raw = sim.step(t0 + timedelta(seconds=i)).model_dump_json().encode()
        await proc.handle(msg(raw))
    await proc.handle(msg(raw))  # replayed
    h = proc.health()
    assert h.accepted_total == 30 and h.duplicate_total == 1 and h.rejected_total == 0
    assert h.stream_mode == "local" and h.events_per_s > 0
    assert json.loads(h.model_dump_json())["at"].endswith("Z")
