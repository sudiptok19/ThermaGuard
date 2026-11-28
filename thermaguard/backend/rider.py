"""Rider warnings in the backend (SIMULATED rider app).

The rider notifier (a Condense service) decides WHAT to tell the rider; the backend delivers it
to the rider app, records the rider's acknowledgement, and escalates to the fleet operator when
a Critical warning is not acknowledged in time ("rider unresponsive"). Every step is written to
the incident's audit trail. Nothing here commands the vehicle or overrides the BMS.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from thermaguard.backend.auth import Principal
from thermaguard.backend.db import RiderAlertRow
from thermaguard.backend.incidents import Change, IncidentService
from thermaguard.contracts import RiderAlert, RiderAlertView, utcnow

# ILLUSTRATIVE: how long a rider has to acknowledge a Critical warning before the operator is told.
ACK_TIMEOUT_S = int(os.environ.get("RIDER_ACK_TIMEOUT_S", "60"))


@dataclass
class RiderUpdate:
    view: RiderAlertView
    incident_change: Change | None = None
    push: str | None = None  # "new" or "reminder": also deliver to the rider's phone (Web Push)


class RiderService:
    def __init__(self, incidents: IncidentService, ack_timeout_s: int = ACK_TIMEOUT_S) -> None:
        self.incidents = incidents
        self.ack_timeout_s = ack_timeout_s
        self.current: dict[str, RiderAlertView] = {}  # vehicle_id -> latest alert
        self._unlinked: dict[str, str] = {}  # vehicle_id -> critical alert_id waiting for an incident

    def load(self, db: Session) -> None:
        since = utcnow() - timedelta(hours=6)
        rows = db.scalars(
            select(RiderAlertRow).where(RiderAlertRow.created_at >= since).order_by(RiderAlertRow.created_at)
        ).all()
        for r in rows:
            v = RiderAlertView.model_validate_json(r.payload)
            if v.superseded_at is None:
                self.current[v.alert.vehicle_id] = v

    def _save(self, db: Session, v: RiderAlertView) -> None:
        row = db.get(RiderAlertRow, v.alert.alert_id)
        if row is None:
            db.add(
                RiderAlertRow(
                    alert_id=v.alert.alert_id,
                    vehicle_id=v.alert.vehicle_id,
                    created_at=v.alert.created_at,
                    payload=v.model_dump_json(),
                )
            )
            db.flush()
        else:
            row.payload = v.model_dump_json()

    def recent(self, db: Session, vehicle_id: str, limit: int = 10) -> list[RiderAlertView]:
        rows = db.scalars(
            select(RiderAlertRow)
            .where(RiderAlertRow.vehicle_id == vehicle_id)
            .order_by(RiderAlertRow.created_at.desc())
            .limit(limit)
        ).all()
        return [RiderAlertView.model_validate_json(r.payload) for r in rows]

    def get(self, db: Session, alert_id: str) -> RiderAlertView | None:
        row = db.get(RiderAlertRow, alert_id)
        return None if row is None else RiderAlertView.model_validate_json(row.payload)

    # ------------------------------------------------------------------ delivery

    def ingest(self, db: Session, alert: RiderAlert) -> list[RiderUpdate]:
        if db.get(RiderAlertRow, alert.alert_id) is not None:
            return []  # redelivered message: already handled
        now = utcnow()
        out: list[RiderUpdate] = []
        prev = self.current.get(alert.vehicle_id)
        if prev is not None and prev.superseded_at is None:
            prev = prev.model_copy(update={"superseded_at": now})
            self._save(db, prev)
            out.append(RiderUpdate(prev))
        inc = self.incidents.open.get(alert.vehicle_id)
        view = RiderAlertView(alert=alert, delivered_at=now, incident_id=inc.incident_id if inc else None)
        self.current[alert.vehicle_id] = view
        self._save(db, view)
        change = None
        if alert.level == "critical":
            if inc is None:
                self._unlinked[alert.vehicle_id] = alert.alert_id
            else:
                change = self.incidents.rider_event(
                    db, alert.vehicle_id, "rider_warned", now, note=f"Rider warned: {alert.title}"
                )
        out.append(RiderUpdate(view, change, push="new"))
        return out

    def link_incident(self, db: Session, vehicle_id: str) -> list[RiderUpdate]:
        """A Critical warning arrived before its incident opened: attach it now."""
        alert_id = self._unlinked.pop(vehicle_id, None)
        view = self.current.get(vehicle_id)
        inc = self.incidents.open.get(vehicle_id)
        if alert_id is None or view is None or view.alert.alert_id != alert_id or inc is None:
            return []
        view = view.model_copy(update={"incident_id": inc.incident_id})
        self.current[vehicle_id] = view
        self._save(db, view)
        change = self.incidents.rider_event(
            db, vehicle_id, "rider_warned", view.delivered_at, note=f"Rider warned: {view.alert.title}"
        )
        if view.acknowledged_at is not None:
            change = self.incidents.rider_event(db, vehicle_id, "rider_acknowledged", view.acknowledged_at)
        return [RiderUpdate(view, change)]

    # ------------------------------------------------------------------ rider actions

    def acknowledge(self, db: Session, alert_id: str, p: Principal) -> RiderUpdate | None:
        view = self.get(db, alert_id)
        if view is None or not view.alert.requires_ack or view.acknowledged_at is not None:
            return None
        now = utcnow()
        actor = f"Rider (simulated app, signed in as {p.display_name})"
        view = view.model_copy(update={"acknowledged_at": now, "acknowledged_by": actor})
        cur = self.current.get(view.alert.vehicle_id)
        if cur is not None and cur.alert.alert_id == alert_id:
            self.current[view.alert.vehicle_id] = view
        self._save(db, view)
        change = None
        inc = self.incidents.open.get(view.alert.vehicle_id)
        if view.superseded_at is None and inc is not None and inc.incident_id == view.incident_id:
            change = self.incidents.rider_event(
                db,
                view.alert.vehicle_id,
                "rider_acknowledged",
                now,
                note="Rider confirmed they have stopped and moved away (simulated).",
                actor=actor,
                actor_user_id=p.user_id,
            )
        db.commit()
        return RiderUpdate(view, change)

    def check_reminders(self, db: Session, after_s: int, now: datetime | None = None) -> list[RiderUpdate]:
        """Push an unacknowledged Critical warning once more after `after_s` seconds."""
        now = now or utcnow()
        out: list[RiderUpdate] = []
        for vid, view in list(self.current.items()):
            if (
                view.alert.requires_ack
                and view.acknowledged_at is None
                and view.reminded_at is None
                and view.superseded_at is None
                and (now - view.delivered_at).total_seconds() >= after_s
            ):
                view = view.model_copy(update={"reminded_at": now})
                self.current[vid] = view
                self._save(db, view)
                out.append(RiderUpdate(view, push="reminder"))
        if out:
            db.commit()
        return out

    def check_unresponsive(self, db: Session, now: datetime | None = None) -> list[RiderUpdate]:
        now = now or utcnow()
        out: list[RiderUpdate] = []
        for vid, view in list(self.current.items()):
            if (
                view.alert.requires_ack
                and view.acknowledged_at is None
                and view.unresponsive_at is None
                and view.superseded_at is None
                and (now - view.delivered_at).total_seconds() >= self.ack_timeout_s
            ):
                view = view.model_copy(update={"unresponsive_at": now})
                self.current[vid] = view
                self._save(db, view)
                change = self.incidents.rider_event(
                    db,
                    vid,
                    "rider_unresponsive",
                    now,
                    note=f"Rider has not acknowledged the Critical warning after {self.ack_timeout_s} s. "
                    "Escalate: contact the rider (simulated).",
                )
                out.append(RiderUpdate(view, change))
        if out:
            db.commit()
        return out
