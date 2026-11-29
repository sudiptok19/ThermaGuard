"""Live state, WebSocket fan-out and the decision consumer.

The backend consumes `vortex_risk_decisions`, `vortex_system_health` and
`vortex_rider_alerts` (consumer group `vortex_backend`), keeps the latest state per vehicle in
memory, persists decisions, incidents and rider warnings, and pushes updates
to signed-in dashboards of the vehicle's organisation only.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections import deque
from datetime import timedelta

from fastapi import WebSocket
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from thermaguard.backend.briefing import BriefingService
from thermaguard.backend.db import DecisionRow, Vehicle
from thermaguard.backend.incidents import Change, IncidentService
from thermaguard.backend.messaging import MessagingService
from thermaguard.backend.pipeline import PipelineStats
from thermaguard.backend.push import REMINDER_AFTER_S, PushService
from thermaguard.backend.rider import RiderService, RiderUpdate
from thermaguard.bus import Bus
from thermaguard.contracts import (
    AckMsg,
    HealthMsg,
    HistoryPoint,
    IncidentMsg,
    RiderAlert,
    RiderAlertMsg,
    RiderAlertView,
    RiskDecision,
    SystemHealth,
    VehiclePosition,
    VehicleStateMsg,
    utcnow,
)
from thermaguard.settings import Topics

log = logging.getLogger("thermaguard.backend")
HISTORY_POINTS = 1200  # ~20 min at 1 Hz
RETENTION = timedelta(hours=6)


def history_point(d: RiskDecision) -> HistoryPoint | None:
    f = d.features
    if f is None:
        return None
    return HistoryPoint(
        t=f.computed_at,
        max_cell_temp_c=f.max_cell_temp_c,
        min_cell_temp_c=f.min_cell_temp_c,
        group_temps_c=f.group_temps_c,
        group_voltages_v=None,
        voltage_residuals_v=f.voltage_residuals_v,
        current_a=f.current_a,
        soc_pct=f.soc_pct,
        ambient_temp_c=f.ambient_temp_c,
        charging=f.charging,
        temp_slope_c_per_min=f.temp_slope_c_per_min,
        temp_spread_c=f.temp_spread_c,
        risk_score=d.risk_score,
        risk_state=d.risk_state,
    )


class Client:
    """One dashboard connection: alerts are queued in order (never coalesced); vehicle updates
    are latest-wins per vehicle, so a slow client skips chart frames, not alerts."""

    MAX_PRIORITY = 500

    def __init__(self, ws: WebSocket, org_id: str) -> None:
        self.ws, self.org_id = ws, org_id
        self.priority: deque[str] = deque()
        self.latest: dict[str, str] = {}
        self.wake = asyncio.Event()
        self.overflowed = False

    def push(self, text: str, vehicle_id: str | None = None) -> None:
        if vehicle_id is not None:
            self.latest[vehicle_id] = text
        elif len(self.priority) >= self.MAX_PRIORITY:
            self.overflowed = True  # better to disconnect than silently lose alerts
        else:
            self.priority.append(text)
        self.wake.set()

    async def pump(self) -> None:
        while not self.overflowed:
            await self.wake.wait()
            self.wake.clear()
            while self.priority:
                await self.ws.send_text(self.priority.popleft())
            batch, self.latest = self.latest, {}
            for text in batch.values():
                await self.ws.send_text(text)
        await self.ws.close(code=1013)


def backend_group(topics: Topics) -> str:
    """BACKEND_CONSUMER_GROUP lets a second backend (e.g. a cloud deploy) read every message
    instead of splitting the partitions with the laptop's backend. Must keep the ACL prefix."""
    g = os.environ.get("BACKEND_CONSUMER_GROUP", "").strip()
    if g and g.startswith(topics.prefix):
        return g
    return topics.group("backend")


class Hub:
    def __init__(self) -> None:
        self.clients: set[Client] = set()

    def broadcast(self, org_id: str | None, text: str, vehicle_id: str | None = None) -> None:
        for c in list(self.clients):
            if org_id is None or c.org_id == org_id:
                c.push(text, vehicle_id)


class Live:
    def __init__(self, sm: sessionmaker, topics: Topics, push: PushService | None = None) -> None:
        self.sm, self.topics = sm, topics
        self.push = push or PushService(sm)
        self.messaging = MessagingService(sm)
        self.pipeline = PipelineStats(topics)
        self.positions: dict[str, VehiclePosition] = {}
        self.briefing = BriefingService()
        self.hub = Hub()
        self.incidents = IncidentService()
        self.rider = RiderService(self.incidents)
        self.decisions: dict[str, RiskDecision] = {}
        self.history: dict[str, deque[HistoryPoint]] = {}
        self.health: SystemHealth | None = None
        self.org_of: dict[str, str] = {}
        self._pending: list[DecisionRow] = []

    # ------------------------------------------------------------------ setup

    def load(self) -> None:
        with self.sm() as db:
            self.reload_registry(db)
            self.incidents.load_open(db)
            self.rider.load(db)
            # warm caches from the last stored decision per vehicle
            since = utcnow() - timedelta(minutes=20)
            rows = db.scalars(
                select(DecisionRow).where(DecisionRow.created_at >= since).order_by(DecisionRow.id)
            ).all()
            for r in rows:
                self._remember(RiskDecision.model_validate_json(r.payload))

    def reload_registry(self, db) -> None:  # noqa: ANN001
        self.org_of = {v.vehicle_id: v.org_id for v in db.scalars(select(Vehicle))}

    def clients_of(self, org_id: str) -> int:
        return sum(1 for c in self.hub.clients if c.org_id == org_id)

    def vehicles_of(self, org_id: str) -> list[str]:
        return sorted(v for v, o in self.org_of.items() if o == org_id)

    # ------------------------------------------------------------------ ingest

    def _remember(self, d: RiskDecision) -> None:
        self.decisions[d.vehicle_id] = d
        pt = history_point(d)
        if pt is not None:
            h = self.history.setdefault(d.vehicle_id, deque(maxlen=HISTORY_POINTS))
            if not h or pt.t > h[-1].t:
                h.append(pt)

    def ingest_decision(self, d: RiskDecision) -> None:
        self.pipeline.decisions.add()
        org = self.org_of.get(d.vehicle_id)
        if org is None:
            return  # unregistered vehicle: shown to nobody
        self._remember(d)
        self._pending.append(
            DecisionRow(
                vehicle_id=d.vehicle_id,
                created_at=d.created_at,
                risk_state=d.risk_state,
                risk_score=d.risk_score,
                max_cell_temp_c=d.features.max_cell_temp_c if d.features else None,
                payload=d.model_dump_json(),
            )
        )
        change = None
        linked: list[RiderUpdate] = []
        if d.state_changed:
            with self.sm() as db:
                change = self.incidents.on_decision(db, d)
                if change is not None and change.kind == "incident_opened":
                    linked = self.rider.link_incident(db, d.vehicle_id)
                db.commit()
        now = utcnow()
        self.hub.broadcast(
            org, VehicleStateMsg(decision=d, sent_at=now).model_dump_json(), vehicle_id=d.vehicle_id
        )
        if change is not None:
            self.publish_change(org, change)
        self.publish_rider(linked)

    def ingest_position(self, p: VehiclePosition) -> None:
        if self.org_of.get(p.vehicle_id) is None:
            return  # unregistered vehicle: shown to nobody
        prev = self.positions.get(p.vehicle_id)
        if prev is None or p.timestamp >= prev.timestamp:
            self.positions[p.vehicle_id] = p

    def ingest_rider_alert(self, a: RiderAlert) -> None:
        self.pipeline.rider_alerts.add()
        if self.org_of.get(a.vehicle_id) is None:
            return  # unregistered vehicle: shown to nobody
        with self.sm() as db:
            updates = self.rider.ingest(db, a)
            db.commit()
        self.publish_rider(updates)

    def publish_rider(self, updates: list[RiderUpdate]) -> None:
        now = utcnow()
        for u in updates:
            org = self.org_of.get(u.view.alert.vehicle_id)
            if org is None:
                continue
            self.hub.broadcast(org, RiderAlertMsg(rider_alert=u.view, sent_at=now).model_dump_json())
            if u.push is not None:
                self.push.alert(u.view, reminder=u.push == "reminder")
            if u.incident_change is not None:
                self.publish_change(org, u.incident_change)
            if u.push is not None and u.view.alert.level == "critical":
                self.message_rider(org, u.view, reminder=u.push == "reminder")

    def message_rider(self, org: str, view: RiderAlertView, reminder: bool) -> None:
        """WhatsApp the assigned rider (Critical only) and note it on the incident timeline."""
        msg = self.messaging.critical_alert(view, org, reminder)
        if msg is None:
            return
        how = {"sms": "SMS", "whatsapp": "WhatsApp"}.get(msg.channel, "Message")
        if msg.status != "queued":
            how = "Message (simulated, not sent)"
        note = f"{how}{' reminder' if reminder else ''} to the assigned rider ({msg.to_masked})."
        if msg.error:
            note += f" {msg.error}"
        with self.sm() as db:
            change = self.incidents.rider_event(
                db, view.alert.vehicle_id, "rider_messaged", utcnow(), note=note
            )
            db.commit()
        if change is not None:
            self.publish_change(org, change)

    def check_rider_timeouts(self) -> None:
        with self.sm() as db:
            self.publish_rider(self.rider.check_reminders(db, REMINDER_AFTER_S))
            self.publish_rider(self.rider.check_unresponsive(db))

    def publish_change(self, org: str, c: Change) -> None:
        now = utcnow()
        if c.kind == "ack":
            assert c.event is not None
            text = AckMsg(incident=c.incident, event=c.event, sent_at=now).model_dump_json()
        else:
            text = IncidentMsg(type=c.kind, incident=c.incident, event=c.event, sent_at=now).model_dump_json()
        self.hub.broadcast(org, text)

    def ingest_health(self, h: SystemHealth) -> None:
        self.health = h
        self.hub.broadcast(None, HealthMsg(health=h, sent_at=utcnow()).model_dump_json())

    def flush(self) -> None:
        if not self._pending:
            return
        rows, self._pending = self._pending, []
        with self.sm() as db:
            db.add_all(rows)
            db.execute(delete(DecisionRow).where(DecisionRow.created_at < utcnow() - RETENTION))
            db.commit()

    # ------------------------------------------------------------------ websocket

    def snapshot(self, org_id: str) -> list[str]:
        now = utcnow()
        out = [
            VehicleStateMsg(decision=self.decisions[v], sent_at=now).model_dump_json()
            for v in self.vehicles_of(org_id)
            if v in self.decisions
        ]
        for vid, inc in self.incidents.open.items():
            if self.org_of.get(vid) == org_id:
                out.append(
                    IncidentMsg(
                        type="incident_updated", incident=inc, event=None, sent_at=now
                    ).model_dump_json()
                )
        for vid, view in self.rider.current.items():
            if self.org_of.get(vid) == org_id:
                out.append(RiderAlertMsg(rider_alert=view, sent_at=now).model_dump_json())
        if self.health:
            out.append(HealthMsg(health=self.health, sent_at=now).model_dump_json())
        return out

    async def serve(self, ws: WebSocket, org_id: str) -> None:
        client = Client(ws, org_id)
        for text in self.snapshot(org_id):
            client.push(text)
        self.hub.clients.add(client)
        pump = asyncio.create_task(client.pump())
        try:
            while True:
                await ws.receive_text()  # we only listen for disconnects
        except Exception:  # noqa: BLE001 - any receive error means the client is gone
            pass
        finally:
            self.hub.clients.discard(client)
            pump.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await pump

    # ------------------------------------------------------------------ consumer

    async def consume(self, bus: Bus) -> None:
        async def flusher() -> None:
            while True:
                await asyncio.sleep(1)
                try:
                    self.flush()
                    self.check_rider_timeouts()
                except Exception:
                    log.exception("failed to persist decisions / check rider acknowledgements")

        task = asyncio.create_task(flusher())
        try:
            async for msg in bus.subscribe(
                [self.topics.decisions, self.topics.health, self.topics.rider_alerts, self.topics.positions],
                backend_group(self.topics),
            ):
                try:
                    if msg.topic == self.topics.decisions:
                        self.ingest_decision(RiskDecision.model_validate_json(msg.value))
                    elif msg.topic == self.topics.positions:
                        self.ingest_position(VehiclePosition.model_validate_json(msg.value))
                    elif msg.topic == self.topics.rider_alerts:
                        self.ingest_rider_alert(RiderAlert.model_validate_json(msg.value))
                    elif b'"probe"' not in msg.value[:40]:
                        self.ingest_health(SystemHealth.model_validate_json(msg.value))
                except Exception:
                    log.exception("bad message on %s", msg.topic)
        finally:
            task.cancel()
            self.flush()
