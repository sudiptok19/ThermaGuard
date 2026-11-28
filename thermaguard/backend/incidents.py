"""Incident lifecycle derived from risk decisions (the backend never re-scores anything).

- Opens when a vehicle enters Watch/Critical, or drops into Sensor fault from an evaluated state
  (start-up Unknown never opens one). One open incident per vehicle and episode.
- Every transition appends an audit event: opened, escalated, de_escalated, recovering,
  sensor_fault, closed, acknowledged. Closed only when the state machine returns to Normal.
- Acknowledgement records who/when/note; it never changes the risk state.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from thermaguard.backend.auth import Principal, new_id
from thermaguard.backend.db import IncidentEventRow, IncidentRow
from thermaguard.contracts import Incident, IncidentEvent, RiskDecision, utcnow

SEVERITY = {"NORMAL": 0, "RECOVERING": 1, "SENSOR_FAULT": 2, "WATCH": 3, "CRITICAL": 4}
ALERT_STATES = ("WATCH", "CRITICAL")


@dataclass
class Change:
    kind: str  # incident_opened | incident_updated | ack
    incident: Incident
    event: IncidentEvent | None


class IncidentService:
    def __init__(self) -> None:
        self.open: dict[str, Incident] = {}  # vehicle_id -> open incident (cache)

    def load_open(self, db: Session) -> None:
        rows = db.scalars(select(IncidentRow).where(IncidentRow.closed_at.is_(None))).all()
        self.open = {r.vehicle_id: Incident.model_validate_json(r.payload) for r in rows}

    def _event(self, inc: Incident, kind: str, d: RiskDecision | None, **kw) -> IncidentEvent:  # noqa: ANN003
        return IncidentEvent(
            event_id=new_id("EVT"),
            incident_id=inc.incident_id,
            vehicle_id=inc.vehicle_id,
            kind=kind,  # type: ignore[arg-type]
            at=d.created_at if d else utcnow(),
            state=inc.state,
            score=inc.score,
            **kw,
        )

    def _save(self, db: Session, inc: Incident, ev: IncidentEvent | None) -> None:
        row = db.get(IncidentRow, inc.incident_id)
        if row is None:
            db.add(
                IncidentRow(
                    incident_id=inc.incident_id,
                    vehicle_id=inc.vehicle_id,
                    opened_at=inc.opened_at,
                    closed_at=inc.closed_at,
                    payload=inc.model_dump_json(),
                )
            )
            db.flush()
        else:
            row.closed_at, row.payload = inc.closed_at, inc.model_dump_json()
        if ev is not None:
            db.add(
                IncidentEventRow(
                    event_id=ev.event_id, incident_id=ev.incident_id, at=ev.at, payload=ev.model_dump_json()
                )
            )

    def on_decision(self, db: Session, d: RiskDecision) -> Change | None:
        if not d.state_changed or d.previous_state is None:
            return None
        cur, prev = d.risk_state, d.previous_state
        inc = self.open.get(d.vehicle_id)

        if inc is None:
            opens = cur in ALERT_STATES or (cur == "SENSOR_FAULT" and prev in ("NORMAL", "RECOVERING"))
            if not opens:
                return None
            inc = Incident(
                incident_id=new_id("INC"),
                vehicle_id=d.vehicle_id,
                opened_at=d.created_at,
                last_updated_at=d.created_at,
                state=cur,
                peak_state=cur,
                score=d.risk_score,
                peak_score=d.risk_score,
                confidence=d.confidence,
                data_quality=d.data_quality,
                evidence=d.evidence,
                localization_basis=d.localization.basis,
                localization_group_id=d.localization.group_id,
                recommended_action=d.recommended_action,
                source_event_sequence=d.source_sequence,
                synthetic=d.synthetic,
            )
            ev = self._event(inc, "opened", d)
            self.open[d.vehicle_id] = inc
            self._save(db, inc, ev)
            return Change("incident_opened", inc, ev)

        upd: dict = {
            "state": cur,
            "score": d.risk_score,
            "last_updated_at": d.created_at,
            "confidence": d.confidence,
            "data_quality": d.data_quality,
            "recommended_action": d.recommended_action,
        }
        if SEVERITY[cur] > SEVERITY[inc.peak_state]:
            upd["peak_state"] = cur
        if d.risk_score >= inc.peak_score and d.evidence:
            upd |= {
                "peak_score": d.risk_score,
                "evidence": d.evidence,
                "localization_basis": d.localization.basis,
                "localization_group_id": d.localization.group_id,
            }
        if cur == "NORMAL":
            upd["closed_at"] = d.created_at
        inc = inc.model_copy(update=upd)

        if cur == "NORMAL":
            kind = "closed"
        elif cur == "RECOVERING":
            kind = "recovering"
        elif cur == "SENSOR_FAULT":
            kind = "sensor_fault"
        elif SEVERITY[cur] > SEVERITY[prev]:
            kind = "escalated"
        else:
            kind = "de_escalated"
        ev = self._event(inc, kind, d)
        if inc.closed_at is not None:
            self.open.pop(d.vehicle_id, None)
        else:
            self.open[d.vehicle_id] = inc
        self._save(db, inc, ev)
        return Change("incident_updated", inc, ev)

    def rider_event(
        self,
        db: Session,
        vehicle_id: str,
        kind: str,
        at,  # noqa: ANN001 - aware datetime
        note: str | None = None,
        actor: str | None = None,
        actor_user_id: str | None = None,
    ) -> Change | None:
        """Record what happened with the rider warning on the vehicle's open incident."""
        inc = self.open.get(vehicle_id)
        if inc is None:
            return None
        upd: dict = {"last_updated_at": max(inc.last_updated_at, at)}
        if kind == "rider_warned":
            upd |= {"rider_status": "warned", "rider_warned_at": at, "rider_acknowledged_at": None}
        elif kind == "rider_acknowledged":
            upd |= {"rider_status": "acknowledged", "rider_acknowledged_at": at}
        elif kind == "rider_unresponsive":
            if inc.rider_status == "acknowledged":
                return None
            upd |= {"rider_status": "unresponsive"}
        inc = inc.model_copy(update=upd)
        ev = IncidentEvent(
            event_id=new_id("EVT"),
            incident_id=inc.incident_id,
            vehicle_id=vehicle_id,
            kind=kind,  # type: ignore[arg-type]
            at=at,
            state=inc.state,
            score=inc.score,
            actor=actor,
            actor_user_id=actor_user_id,
            note=note,
        )
        self.open[vehicle_id] = inc
        self._save(db, inc, ev)
        return Change("incident_updated", inc, ev)

    def acknowledge(self, db: Session, incident_id: str, p: Principal, note: str | None) -> Change | None:
        row = db.get(IncidentRow, incident_id)
        if row is None:
            return None
        inc = Incident.model_validate_json(row.payload)
        if inc.closed_at is not None:
            return None
        now = utcnow()
        inc = inc.model_copy(update={"acknowledged_by": p.display_name, "acknowledged_at": now})
        ev = IncidentEvent(
            event_id=new_id("EVT"),
            incident_id=inc.incident_id,
            vehicle_id=inc.vehicle_id,
            kind="acknowledged",
            at=now,
            state=inc.state,
            score=inc.score,
            actor=p.display_name,
            actor_user_id=p.user_id,
            note=(note or "").strip()[:500] or None,
        )
        if self.open.get(inc.vehicle_id, None) is not None:
            self.open[inc.vehicle_id] = inc
        self._save(db, inc, ev)
        db.commit()
        return Change("ack", inc, ev)
