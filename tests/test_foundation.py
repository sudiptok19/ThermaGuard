import asyncio
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from thermaguard.bus import MemoryBus
from thermaguard.contracts import TelemetryPacket
from thermaguard.settings import KafkaSettings, Topics, load_settings


def packet(**over):
    base = dict(
        vehicle_id="EV-001",
        pack_id="PK-001",
        timestamp="2026-11-28T10:00:00+05:30",
        sequence=1,
        max_cell_temp_c=34.0,
        min_cell_temp_c=32.0,
        cell_voltage_delta_v=0.02,
        current_a=12.0,
        soc_pct=70,
        ambient_temp_c=30,
        cell_temps_c=[33, 34, 32, None],
        cell_voltages_v=[3.70, 3.71, 3.69, 3.70],
        pack_voltage_v=51.8,
        charging=False,
        operating_mode="riding",
        sensor_status="ok",
    )
    return TelemetryPacket.model_validate(base | over)


def test_timestamps_normalise_to_utc_and_serialise_with_z():
    p = packet()
    assert p.timestamp == datetime(2026, 11, 28, 4, 30, tzinfo=UTC)
    assert p.model_dump(mode="json")["timestamp"] == "2026-11-28T04:30:00.000Z"
    assert p.synthetic is True


def test_missing_values_stay_null():
    p = packet(max_cell_temp_c=None, min_cell_temp_c=None)
    assert p.max_cell_temp_c is None
    assert p.cell_temps_c[3] is None


@pytest.mark.parametrize(
    "over",
    [
        {"timestamp": "2026-11-28T10:00:00"},  # naive time
        {"min_cell_temp_c": 40.0},  # min > max
        {"soc_pct": 120},
        {"cell_voltages_v": [3.7]},  # group arrays disagree
        {"max_cell_temp": 30},  # typo'd / unknown field
        {"vehicle_id": ""},
    ],
)
def test_bad_packets_are_rejected(over):
    with pytest.raises(ValidationError):
        packet(**over)


def test_topics_follow_the_acl_prefix():
    t = Topics()
    assert t.all() == [
        "vortex_telemetry_raw",
        "vortex_telemetry_rejected",
        "vortex_risk_decisions",
        "vortex_system_health",
        "vortex_rider_alerts",
        "vortex_vehicle_positions",
    ]
    assert t.group("risk_engine") == "vortex_risk_engine"
    with pytest.raises(ValueError):
        Topics("other_")


def test_secrets_never_appear_in_repr():
    k = KafkaSettings("h:9093", "SASL_PLAINTEXT", "SCRAM-SHA-512", "user-x", "pw-secret-123")
    assert "pw-secret-123" not in repr(k) and "user-x" not in repr(k)
    assert k.client_kwargs()["sasl_mechanism"] == "SCRAM-SHA-512"


def test_local_mode_without_kafka_settings(monkeypatch):
    for v in ("KAFKA_BOOTSTRAP_SERVERS", "STREAM_MODE", "KAFKA_USERNAME", "KAFKA_PASSWORD"):
        monkeypatch.delenv(v, raising=False)
    s = load_settings(env_file=None)
    assert s.stream_mode == "local" and s.kafka is None


def test_condense_mode_requires_credentials(monkeypatch):
    monkeypatch.setenv("STREAM_MODE", "condense")
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "h:9093")
    monkeypatch.delenv("KAFKA_USERNAME", raising=False)
    monkeypatch.delenv("KAFKA_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="KAFKA_USERNAME"):
        load_settings(env_file=None)


async def test_memory_bus_delivers_once_per_group():
    bus = MemoryBus()
    a = bus.subscribe(["t"], "g1")
    b = bus.subscribe(["t"], "g2")
    first_a = asyncio.ensure_future(anext(a))
    first_b = asyncio.ensure_future(anext(b))
    await asyncio.sleep(0)
    await bus.publish("t", "EV-1", b"x")
    assert (await first_a).value == b"x"
    assert (await first_b).key == "EV-1"


def test_condense_style_bootstrap_variable_is_accepted(monkeypatch):
    monkeypatch.delenv("KAFKA_BOOTSTRAP_SERVERS", raising=False)
    monkeypatch.delenv("STREAM_MODE", raising=False)
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVER_URL", "broker.internal:9092")
    monkeypatch.setenv("KAFKA_USERNAME", "u")
    monkeypatch.setenv("KAFKA_PASSWORD", "p")
    s = load_settings(env_file=None)
    assert s.stream_mode == "condense" and s.kafka.bootstrap_servers == "broker.internal:9092"
