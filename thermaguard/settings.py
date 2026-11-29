"""Runtime settings from environment variables (`.env` is loaded if present).

Secrets (KAFKA_USERNAME / KAFKA_PASSWORD) stay inside `KafkaSettings`; its repr hides them, so
they never end up in logs or error messages.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ACL_PREFIX = "vortex_"  # Condense ACL: our identity may only use topics / groups with this prefix


@dataclass(frozen=True)
class Topics:
    prefix: str = ACL_PREFIX

    def __post_init__(self) -> None:
        if not self.prefix.startswith(ACL_PREFIX):
            raise ValueError(f"topic prefix must start with {ACL_PREFIX!r} (Condense ACL)")

    @property
    def telemetry(self) -> str:
        return f"{self.prefix}telemetry_raw"

    @property
    def rejected(self) -> str:
        return f"{self.prefix}telemetry_rejected"

    @property
    def decisions(self) -> str:
        return f"{self.prefix}risk_decisions"

    @property
    def health(self) -> str:
        return f"{self.prefix}system_health"

    @property
    def rider_alerts(self) -> str:
        return f"{self.prefix}rider_alerts"

    @property
    def positions(self) -> str:
        return f"{self.prefix}vehicle_positions"

    def all(self) -> list[str]:
        return [self.telemetry, self.rejected, self.decisions, self.health, self.rider_alerts, self.positions]

    def group(self, name: str) -> str:
        return f"{self.prefix}{name}"


@dataclass(frozen=True)
class KafkaSettings:
    bootstrap_servers: str
    security_protocol: str
    sasl_mechanism: str
    username: str = field(repr=False)
    password: str = field(repr=False)

    def client_kwargs(self) -> dict[str, str]:
        """Keyword arguments for aiokafka producers, consumers and admin clients."""
        kw: dict[str, str] = {
            "bootstrap_servers": self.bootstrap_servers,
            "security_protocol": self.security_protocol,
        }
        if self.security_protocol.startswith("SASL"):
            kw |= {
                "sasl_mechanism": self.sasl_mechanism,
                "sasl_plain_username": self.username,
                "sasl_plain_password": self.password,
            }
        return kw


@dataclass(frozen=True)
class Settings:
    stream_mode: Literal["condense", "local"]
    topics: Topics
    kafka: KafkaSettings | None


def load_settings(env_file: Path | None = ROOT / ".env") -> Settings:
    if env_file is not None and env_file.exists():
        load_dotenv(env_file, override=False)
    prefix = os.environ.get("KAFKA_TOPIC_PREFIX") or ACL_PREFIX
    topics = Topics(prefix)
    # KAFKA_BOOTSTRAP_SERVER_URL is the name Condense's own applications use (condense-io/
    # condense-data-simulator); accept it so the same image runs inside Condense unchanged.
    servers = (
        os.environ.get("KAFKA_BOOTSTRAP_SERVERS") or os.environ.get("KAFKA_BOOTSTRAP_SERVER_URL") or ""
    ).strip()
    mode = os.environ.get("STREAM_MODE", "condense" if servers else "local").strip().lower()
    if mode not in ("condense", "local"):
        raise ValueError("STREAM_MODE must be 'condense' or 'local'")
    kafka = None
    if mode == "condense":
        missing = [k for k in ("KAFKA_USERNAME", "KAFKA_PASSWORD") if not os.environ.get(k)] + (
            [] if servers else ["KAFKA_BOOTSTRAP_SERVERS (or KAFKA_BOOTSTRAP_SERVER_URL)"]
        )
        if missing:
            raise ValueError(f"STREAM_MODE=condense needs {', '.join(missing)} in .env")
        kafka = KafkaSettings(
            bootstrap_servers=servers,
            security_protocol=os.environ.get("KAFKA_SECURITY_PROTOCOL", "SASL_PLAINTEXT"),
            sasl_mechanism=os.environ.get("KAFKA_SASL_MECHANISM", "SCRAM-SHA-512"),
            username=os.environ["KAFKA_USERNAME"],
            password=os.environ["KAFKA_PASSWORD"],
        )
    return Settings(stream_mode=mode, topics=topics, kafka=kafka)  # type: ignore[arg-type]
