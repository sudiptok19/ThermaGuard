"""HTTP API used by the dashboard (contract: frontend/README.md).

Every route depends on an auth requirement and is scoped to the caller's organisation; another
organisation's resource answers 404. Public: login, liveness and capabilities only.
"""

from __future__ import annotations

import os
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from thermaguard.backend import auth
from thermaguard.backend.auth import (
    COOKIE,
    Principal,
    get_db,
    require_admin,
    require_member,
    require_operator,
    require_signed_in,
    require_viewer,
)
from thermaguard.backend.briefing import COOLDOWN_S as BRIEFING_COOLDOWN_S
from thermaguard.backend.briefing import BriefingUnavailable, incident_facts
from thermaguard.backend.db import (
    ApiKey,
    IncidentBriefingRow,
    IncidentEventRow,
    IncidentRow,
    Org,
    OutboundMessage,
    RiderProfile,
    SessionRow,
    User,
    Vehicle,
    VehicleAssignment,
)
from thermaguard.backend.live import Live
from thermaguard.backend.messaging import E164, mask_phone
from thermaguard.backend.push import allowed_endpoint
from thermaguard.backend.report import build_incident_pdf
from thermaguard.contracts import (
    STATE_PRIORITY,
    HistoryPoint,
    Incident,
    IncidentDetail,
    IncidentEvent,
    Localization,
    MyVehicle,
    RiderAlertView,
    RiderInbox,
    StaffRole,
    SystemHealth,
    VehicleDetail,
    VehicleSummary,
    utcnow,
)
from thermaguard.geo import CITY, STATIONS

router = APIRouter(prefix="/api")
DB = Annotated[Session, Depends(get_db)]


def live(request: Request) -> Live:
    return request.app.state.live


def me_payload(p: Principal) -> dict[str, Any]:
    return {
        "user_id": p.user_id,
        "email": p.email,
        "display_name": p.display_name,
        "role": p.role,
        "org_id": p.org_id,
        "org_name": p.org_name,
        "must_change_password": p.must_change_password,
        "csrf_token": p.csrf_token,
    }


# ---------------------------------------------------------------- public


@router.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@router.get("/capabilities")
def capabilities(request: Request) -> dict:
    mode = request.app.state.stream_mode
    return {
        "auth": True,
        "user_admin": True,
        "api_keys": True,
        "simulation": request.app.state.sim is not None,
        "incidents": True,
        "history": True,
        "config": True,
        "stream_mode": mode,
        "demo_login": demo_login_enabled(),
        "demo_admin": demo_admin_login(),
    }


# ---------------------------------------------------------------- auth


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


def demo_login_enabled() -> bool:
    return os.environ.get("PUBLIC_DEMO_LOGIN") == "1"


def demo_admin_login() -> dict | None:
    """The team chose to show the demo admin login on the public sign-in page for the jury
    (PUBLIC_DEMO_SHOW_ADMIN=1). The password is the deployment's DEMO_PASSWORD, never in the
    repository; it is only shown when that password is actually in use (10+ characters)."""
    if os.environ.get("PUBLIC_DEMO_SHOW_ADMIN") != "1":
        return None
    pw = os.environ.get("DEMO_PASSWORD", "").strip()
    if len(pw) < 10:
        return None
    return {"email": os.environ.get("DEMO_ADMIN_EMAIL", "admin@vortex.example"), "password": pw}


def _start_session(
    request: Request, response: Response, db: Session, user: User, token: str, csrf: str
) -> dict:
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        max_age=int(auth.SESSION_MAX.total_seconds()),
        path="/",
    )
    org = db.get(Org, user.org_id)
    p = Principal(
        "session",
        user.org_id,
        org.name if org else "",
        user.role,
        user.user_id,
        user.display_name,
        user.email,
        csrf,
        user.must_change_password,
    )
    return me_payload(p)


@router.post("/auth/demo-login")
def demo_login(request: Request, response: Response, db: DB) -> dict:
    """Public read-only demo (jury): signs in as the demo organisation's VIEWER without a
    password. Only when the server sets PUBLIC_DEMO_LOGIN=1; viewers cannot change anything."""
    if not demo_login_enabled():
        raise HTTPException(404, "Not found.")
    email = os.environ.get("DEMO_VIEWER_EMAIL", "viewer@vortex.example")
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or user.role != "viewer":
        raise HTTPException(404, "Demo account not available.")
    token, csrf = auth.create_session(db, user)
    db.commit()
    return _start_session(request, response, db, user, token, csrf)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: DB) -> dict:
    user, token, csrf = auth.login(db, body.email, body.password)
    return _start_session(request, response, db, user, token, csrf)


@router.get("/auth/me")
def me(p: Annotated[Principal, Depends(require_signed_in)]) -> dict:
    if p.kind != "session":
        raise HTTPException(400, "Not a user session.")
    return me_payload(p)


@router.post("/auth/logout", status_code=204)
def logout(
    request: Request, response: Response, db: DB, p: Annotated[Principal, Depends(require_signed_in)]
) -> None:
    token = request.cookies.get(COOKIE)
    if token and (row := db.get(SessionRow, auth.digest(token))):
        db.delete(row)
        db.commit()
    response.delete_cookie(COOKIE, path="/")


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@router.post("/auth/change-password", status_code=204)
def change_password(
    body: ChangePasswordIn, db: DB, p: Annotated[Principal, Depends(require_signed_in)]
) -> None:
    user = db.get(User, p.user_id)
    if user is None or not auth.verify_password(user.password_hash, body.current_password):
        raise HTTPException(400, "Current password is incorrect.")
    if problem := auth.password_problem(body.new_password):
        raise HTTPException(422, problem)
    if body.new_password == body.current_password:
        raise HTTPException(422, "Choose a different password.")
    user.password_hash = auth.hash_password(body.new_password)
    user.must_change_password = False
    db.commit()


# ---------------------------------------------------------------- fleet


def own_vehicle(lv: Live, p: Principal, vehicle_id: str) -> None:
    if lv.org_of.get(vehicle_id) != p.org_id:
        raise HTTPException(404, "Vehicle not found.")


def can_access_vehicle(lv: Live, db: Session, p: Principal, vehicle_id: str) -> None:
    """Staff (viewer and up) see their organisation's vehicles; a rider only the vehicles assigned
    to them. Anything else answers 404, so a rider cannot even learn which vehicles exist."""
    if lv.org_of.get(vehicle_id) != p.org_id:
        raise HTTPException(404, "Vehicle not found.")
    if p.role == "rider":
        a = db.get(VehicleAssignment, vehicle_id)
        if a is None or a.rider_user_id != p.user_id:
            raise HTTPException(404, "Vehicle not found.")


def summary(lv: Live, vid: str) -> VehicleSummary:
    now = utcnow()
    d = lv.decisions.get(vid)
    inc = lv.incidents.open.get(vid)
    if d is None:  # registered but never seen: Unknown, never Normal
        return VehicleSummary(
            vehicle_id=vid,
            risk_state="SENSOR_FAULT",
            risk_score=0,
            confidence="low",
            data_quality="poor",
            recommended_action="INSPECT_SENSORS_VISIBILITY_LOST",
            localization=Localization(group_id=None, basis="no telemetry received yet"),
            explanation="Sensor fault / Unknown: no telemetry received yet. Not classified as safe.",
            max_cell_temp_c=None,
            temp_spread_c=None,
            temp_slope_c_per_min=None,
            soc_pct=None,
            current_a=None,
            charging=None,
            ambient_temp_c=None,
            last_packet_at=None,
            last_packet_age_s=None,
            open_incident_id=None,
            incident_acknowledged=False,
            synthetic=True,
            updated_at=now,
        )
    f = d.features
    return VehicleSummary(
        vehicle_id=vid,
        risk_state=d.risk_state,
        risk_score=d.risk_score,
        confidence=d.confidence,
        data_quality=d.data_quality,
        recommended_action=d.recommended_action,
        localization=d.localization,
        explanation=d.explanation,
        max_cell_temp_c=f.max_cell_temp_c if f else None,
        temp_spread_c=f.temp_spread_c if f else None,
        temp_slope_c_per_min=f.temp_slope_c_per_min if f else None,
        soc_pct=f.soc_pct if f else None,
        current_a=f.current_a if f else None,
        charging=f.charging if f else None,
        ambient_temp_c=f.ambient_temp_c if f else None,
        last_packet_at=d.event_timestamp,
        last_packet_age_s=round((now - d.event_timestamp).total_seconds(), 1) if d.event_timestamp else None,
        open_incident_id=inc.incident_id if inc else None,
        incident_acknowledged=bool(inc and inc.acknowledged_at),
        synthetic=d.synthetic,
        updated_at=d.created_at,
    )


@router.get("/fleet")
def fleet(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> list[VehicleSummary]:
    lv = live(request)
    rows = [summary(lv, v) for v in lv.vehicles_of(p.org_id)]
    return sorted(rows, key=lambda s: (STATE_PRIORITY[s.risk_state], -s.risk_score, s.vehicle_id))


@router.get("/vehicles")
def vehicles(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> list[str]:
    return live(request).vehicles_of(p.org_id)


@router.get("/vehicles/{vehicle_id}")
def vehicle(
    vehicle_id: str, request: Request, p: Annotated[Principal, Depends(require_viewer)]
) -> VehicleDetail:
    lv = live(request)
    own_vehicle(lv, p, vehicle_id)
    return VehicleDetail(
        summary=summary(lv, vehicle_id),
        decision=lv.decisions.get(vehicle_id),
        latest_packet=None,  # raw telemetry stays in the pipeline; decisions carry the features
        open_incident=lv.incidents.open.get(vehicle_id),
    )


@router.get("/vehicles/{vehicle_id}/history")
def history(
    vehicle_id: str,
    request: Request,
    p: Annotated[Principal, Depends(require_viewer)],
    seconds: Annotated[int, Query(ge=10, le=1200)] = 300,
) -> list[HistoryPoint]:
    lv = live(request)
    own_vehicle(lv, p, vehicle_id)
    pts = list(lv.history.get(vehicle_id, ()))
    if not pts:
        return []
    cutoff = pts[-1].t.timestamp() - seconds
    return [pt for pt in pts if pt.t.timestamp() >= cutoff]


@router.get("/map")
def fleet_map(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> dict:
    """Live fleet positions (SIMULATED, Kolkata) with risk state, plus illustrative charging stations."""
    lv = live(request)
    now = utcnow()
    vehicles = []
    for vid in lv.vehicles_of(p.org_id):
        pos = lv.positions.get(vid)
        if pos is None:
            continue
        s = summary(lv, vid)
        age = (now - pos.timestamp).total_seconds()
        vehicles.append(
            {
                "vehicle_id": vid,
                "lat": pos.latitude,
                "lon": pos.longitude,
                "speed_kmh": pos.speed_kmh,
                "heading_deg": pos.heading_deg,
                "mode": pos.mode,
                "place": pos.place,
                "age_s": round(age, 1),
                "stale": age > 15,
                "risk_state": s.risk_state,
                "risk_score": s.risk_score,
                "group_id": s.localization.group_id,
                "max_cell_temp_c": s.max_cell_temp_c,
                "open_incident_id": s.open_incident_id,
            }
        )
    return {
        "city": {"name": CITY["name"], "center": CITY["center"], "zoom": CITY["zoom"]},
        "vehicles": vehicles,
        "stations": [
            {
                "station_id": st.station_id,
                "name": st.name,
                "area": st.area,
                "lat": st.lat,
                "lon": st.lon,
                "chargers": st.chargers,
                "illustrative": st.illustrative,
            }
            for st in STATIONS
        ],
        "note": "Simulated vehicle positions; charging stations are illustrative, not real stations.",
    }


@router.get("/config")
def config(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> dict:
    return request.app.state.thresholds.public()


@router.get("/health")
def health(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> SystemHealth | None:
    return live(request).health


@router.get("/pipeline")
def pipeline(request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]) -> dict:
    """Live view of the stream pipeline (Pipeline page). Counts are scoped to the caller's
    organisation where they concern its vehicles; stream health is pipeline-wide."""
    lv = live(request)
    ps = lv.pipeline
    t = lv.topics
    sent = db.scalars(
        select(OutboundMessage.channel).where(
            OutboundMessage.org_id == p.org_id, OutboundMessage.status == "sent"
        )
    ).all()
    return {
        "stream_mode": request.app.state.stream_mode,
        "topics": {
            "telemetry": t.telemetry,
            "rejected": t.rejected,
            "decisions": t.decisions,
            "health": t.health,
            "rider_alerts": t.rider_alerts,
        },
        "health": lv.health.model_dump(mode="json") if lv.health else None,
        "vehicles": len(lv.vehicles_of(p.org_id)),
        "decisions": {"per_s": ps.decisions.per_s(), "total": ps.decisions.total},
        "rider_alerts": {
            "per_s": ps.rider_alerts.per_s(),
            "total": ps.rider_alerts.total,
            "last_at": ps.rider_alerts.last_at,
        },
        "consumers": ps.snapshot_groups(),
        "consumers_checked_at": ps.groups_checked_at,
        "probe_error": ps.probe_error,
        "backend": {
            "dashboards_connected": lv.clients_of(p.org_id),
            "open_incidents": sum(1 for v, _ in lv.incidents.open.items() if lv.org_of.get(v) == p.org_id),
        },
        "outputs": {
            "push_sent": lv.push.sent_by_org.get(p.org_id, 0),
            "texts_sent": len(sent),
            "text_channel": lv.messaging.channel,
        },
        "at": utcnow(),
    }


# ---------------------------------------------------------------- incidents


def incident_for(db: Session, lv: Live, p: Principal, incident_id: str) -> IncidentRow:
    row = db.get(IncidentRow, incident_id)
    if row is None or lv.org_of.get(row.vehicle_id) != p.org_id:
        raise HTTPException(404, "Incident not found.")
    return row


@router.get("/incidents")
def incidents(
    request: Request,
    db: DB,
    p: Annotated[Principal, Depends(require_viewer)],
    vehicle_id: str | None = None,
    open: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[Incident]:
    lv = live(request)
    mine = lv.vehicles_of(p.org_id)
    if vehicle_id is not None:
        if vehicle_id not in mine:
            return []
        mine = [vehicle_id]
    if not mine:
        return []
    q = select(IncidentRow).where(IncidentRow.vehicle_id.in_(mine))
    if open is True:
        q = q.where(IncidentRow.closed_at.is_(None))
    elif open is False:
        q = q.where(IncidentRow.closed_at.is_not(None))
    rows = db.scalars(q.order_by(IncidentRow.opened_at.desc()).limit(limit)).all()
    return [Incident.model_validate_json(r.payload) for r in rows]


@router.get("/incidents/{incident_id}")
def incident(
    incident_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> IncidentDetail:
    row = incident_for(db, live(request), p, incident_id)
    evs = db.scalars(
        select(IncidentEventRow)
        .where(IncidentEventRow.incident_id == incident_id)
        .order_by(IncidentEventRow.at)
    ).all()
    return IncidentDetail(
        incident=Incident.model_validate_json(row.payload),
        events=[IncidentEvent.model_validate_json(e.payload) for e in evs],
    )


class AckIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/incidents/{incident_id}/ack")
def acknowledge(
    incident_id: str,
    body: AckIn,
    request: Request,
    db: DB,
    p: Annotated[Principal, Depends(require_operator)],
) -> Incident:
    lv = live(request)
    row = incident_for(db, lv, p, incident_id)
    change = lv.incidents.acknowledge(db, incident_id, p, body.note)
    if change is None:
        raise HTTPException(409, "Incident is already closed.")
    lv.publish_change(lv.org_of[row.vehicle_id], change)
    return change.incident


# ---------------------------------------------------------------- AI incident briefing (advisory)


def briefing_out(b: IncidentBriefingRow | None, note: str | None = None) -> dict | None:
    if b is None:
        return None
    source = (
        "auto" if b.model.startswith("auto-summary") else ("local_ai" if "(local" in b.model else "claude")
    )
    return {
        "text": b.text,
        "model": b.model,
        "source": source,
        "ai_generated": source != "auto",
        "created_at": b.created_at,
        "created_by": b.created_by,
        "note": note,
    }


def latest_briefing(db: Session, incident_id: str) -> IncidentBriefingRow | None:
    q = (
        select(IncidentBriefingRow)
        .where(IncidentBriefingRow.incident_id == incident_id)
        .order_by(IncidentBriefingRow.created_at.desc())
        .limit(1)
    )
    return db.scalar(q)


@router.get("/incidents/{incident_id}/briefing")
def incident_briefing(
    incident_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> dict:
    lv = live(request)
    incident_for(db, lv, p, incident_id)
    return {
        "configured": True,
        "sources": lv.briefing.sources(),
        "briefing": briefing_out(latest_briefing(db, incident_id)),
    }


@router.post("/incidents/{incident_id}/briefing", status_code=201)
def generate_incident_briefing(
    incident_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_operator)]
) -> dict:
    """Ask Claude for a plain-language briefing of the incident's evidence (synthetic data only;
    no names, numbers or notes are sent). Never changes the incident or its risk state."""
    lv = live(request)
    row = incident_for(db, lv, p, incident_id)
    prev = latest_briefing(db, incident_id)
    if prev is not None and (utcnow() - prev.created_at).total_seconds() < BRIEFING_COOLDOWN_S:
        raise HTTPException(429, "A briefing was just generated. Wait a few seconds before asking again.")
    inc = Incident.model_validate_json(row.payload)
    evs = db.scalars(
        select(IncidentEventRow)
        .where(IncidentEventRow.incident_id == incident_id)
        .order_by(IncidentEventRow.at)
    ).all()
    facts = incident_facts(
        inc, [IncidentEvent.model_validate_json(e.payload) for e in evs], lv.decisions.get(inc.vehicle_id)
    )
    try:
        b = lv.briefing.generate(facts)
    except BriefingUnavailable as e:
        raise HTTPException(503, str(e)) from None
    out = IncidentBriefingRow(
        briefing_id=auth.new_id("BRF"),
        incident_id=incident_id,
        created_at=utcnow(),
        created_by=p.display_name,
        model=b.model,
        text=b.text,
        input_tokens=b.input_tokens,
        output_tokens=b.output_tokens,
    )
    db.add(out)
    db.commit()
    return {"configured": True, "sources": lv.briefing.sources(), "briefing": briefing_out(out, b.note)}


@router.get("/incidents/{incident_id}/report.pdf")
def incident_report_pdf(
    incident_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> Response:
    """Download the incident as a PDF report (summary, evidence, timeline, latest briefing)."""
    lv = live(request)
    row = incident_for(db, lv, p, incident_id)
    inc = Incident.model_validate_json(row.payload)
    evs = db.scalars(
        select(IncidentEventRow)
        .where(IncidentEventRow.incident_id == incident_id)
        .order_by(IncidentEventRow.at)
    ).all()
    pdf = build_incident_pdf(
        inc,
        [IncidentEvent.model_validate_json(e.payload) for e in evs],
        lv.decisions.get(inc.vehicle_id),
        briefing_out(latest_briefing(db, incident_id)),
        org_name=p.org_name,
        generated_by=p.display_name,
        now=utcnow(),
    )
    name = f"ThermaGuard_{inc.vehicle_id}_{incident_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------- rider app (SIMULATED)


@router.get("/rider/{vehicle_id}")
def rider_inbox(
    vehicle_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_member)]
) -> RiderInbox:
    lv = live(request)
    can_access_vehicle(lv, db, p, vehicle_id)
    return RiderInbox(
        vehicle_id=vehicle_id,
        current=lv.rider.current.get(vehicle_id),
        recent=lv.rider.recent(db, vehicle_id),
        ack_timeout_s=lv.rider.ack_timeout_s,
    )


@router.post("/rider/alerts/{alert_id}/ack")
def rider_acknowledge(
    alert_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_member)]
) -> RiderAlertView:
    """The rider confirms they have stopped and moved away. Any signed-in member of the
    vehicle's organisation can act as the rider in this SIMULATED app; API keys cannot."""
    if p.kind == "api_key":
        raise HTTPException(403, "API keys are read-only.")
    lv = live(request)
    view = lv.rider.get(db, alert_id)
    if view is None:
        raise HTTPException(404, "Rider alert not found.")
    try:
        can_access_vehicle(lv, db, p, view.alert.vehicle_id)
    except HTTPException:
        raise HTTPException(404, "Rider alert not found.") from None
    update = lv.rider.acknowledge(db, alert_id, p)
    if update is None:
        raise HTTPException(409, "This alert does not need (or already has) an acknowledgement.")
    lv.publish_rider([update])
    return update.view


# ---------------------------------------------------------------- rider phone alerts (Web Push)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: PushKeys


class PushSubscribeIn(BaseModel):
    vehicle_id: str = Field(min_length=1, max_length=64)
    subscription: PushSubscriptionIn


class PushUnsubscribeIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


def no_api_keys(p: Principal) -> None:
    if p.kind == "api_key":
        raise HTTPException(403, "API keys are read-only.")


@router.get("/push/config")
def push_config(
    request: Request, db: DB, p: Annotated[Principal, Depends(require_member)], vehicle_id: str | None = None
) -> dict:
    """The public VAPID key the browser needs to register (public by design)."""
    lv = live(request)
    out: dict[str, Any] = {"enabled": True, "public_key": lv.push.public_key()}
    if vehicle_id is not None:
        can_access_vehicle(lv, db, p, vehicle_id)
        out["registered_phones"] = lv.push.count(db, vehicle_id)
    return out


@router.post("/push/subscriptions", status_code=201)
def push_subscribe(
    body: PushSubscribeIn, request: Request, db: DB, p: Annotated[Principal, Depends(require_member)]
) -> dict:
    """Register this browser for the vehicle's rider warnings (SIMULATED rider app)."""
    no_api_keys(p)
    lv = live(request)
    can_access_vehicle(lv, db, p, body.vehicle_id)
    if not allowed_endpoint(body.subscription.endpoint):
        raise HTTPException(422, "Not a recognised browser push service.")
    sid = lv.push.subscribe(
        db,
        vehicle_id=body.vehicle_id,
        org_id=p.org_id,
        user_id=p.user_id,
        endpoint=body.subscription.endpoint,
        p256dh=body.subscription.keys.p256dh,
        auth=body.subscription.keys.auth,
    )
    lv.push.send(
        body.vehicle_id,
        {
            "title": f"ThermaGuard alerts are on for {body.vehicle_id}",
            "body": "Battery warnings will appear here, even while you navigate in another app.",
            "tag": f"welcome-{body.vehicle_id}",
            "level": "info",
            "vehicle_id": body.vehicle_id,
            "url": f"/rider/{body.vehicle_id}",
            "require_interaction": False,
            "renotify": False,
            "simulated": True,
        },
        "info",
    )
    return {"subscription_id": sid[:12], "vehicle_id": body.vehicle_id}


@router.delete("/push/subscriptions", status_code=204)
def push_unsubscribe(
    body: PushUnsubscribeIn, request: Request, db: DB, p: Annotated[Principal, Depends(require_member)]
) -> Response:
    no_api_keys(p)
    if not live(request).push.unsubscribe(db, body.endpoint, p.user_id):
        raise HTTPException(404, "Subscription not found.")
    return Response(status_code=204)


# ---------------------------------------------------------------- riders: own vehicles


@router.get("/my/vehicles")
def my_vehicles(
    request: Request, db: DB, p: Annotated[Principal, Depends(require_member)]
) -> list[MyVehicle]:
    """A rider's assigned vehicles (for staff: all of the organisation's vehicles)."""
    lv = live(request)
    if p.role == "rider":
        q = select(VehicleAssignment.vehicle_id).where(VehicleAssignment.rider_user_id == p.user_id)
        vids = sorted(v for v in db.scalars(q).all() if lv.org_of.get(v) == p.org_id)
    else:
        vids = lv.vehicles_of(p.org_id)
    return [
        MyVehicle(summary=summary(lv, v), decision=lv.decisions.get(v), rider_alert=lv.rider.current.get(v))
        for v in vids
    ]


# ---------------------------------------------------------------- riders: management (staff)


class RiderIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    vehicle_ids: list[str] = Field(default_factory=list, max_length=20)


class RiderPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    vehicle_ids: list[str] | None = Field(default=None, max_length=20)
    is_active: bool | None = None


def clean_phone(raw: str | None) -> str | None:
    if raw is None:
        return None
    phone = "".join(ch for ch in raw.strip() if ch.isdigit() or ch == "+")
    if not phone:
        return None
    if not E164.match(phone):
        raise HTTPException(422, "Use the international format, e.g. +91 followed by the 10-digit number.")
    return phone


def assign(db: Session, lv: Live, p: Principal, rider: User, vehicle_ids: list[str]) -> None:
    for vid in vehicle_ids:
        if lv.org_of.get(vid) != p.org_id or db.get(Vehicle, vid) is None:
            raise HTTPException(404, f"Vehicle {vid} not found.")
    keep = set(vehicle_ids)
    for a in db.scalars(select(VehicleAssignment).where(VehicleAssignment.rider_user_id == rider.user_id)):
        if a.vehicle_id not in keep:
            db.delete(a)
    now = utcnow()
    for vid in keep:
        a = db.get(VehicleAssignment, vid)
        if a is None:
            db.add(
                VehicleAssignment(
                    vehicle_id=vid, rider_user_id=rider.user_id, org_id=p.org_id, assigned_at=now
                )
            )
        else:  # one rider per vehicle: reassigning moves it
            a.rider_user_id, a.assigned_at = rider.user_id, now


def rider_out(db: Session, u: User) -> dict:
    prof = db.get(RiderProfile, u.user_id)
    q = select(VehicleAssignment.vehicle_id).where(VehicleAssignment.rider_user_id == u.user_id)
    phone = prof.phone if prof else None
    return user_out(u) | {
        "phone": phone,  # staff-only endpoint
        "phone_masked": mask_phone(phone),
        "vehicle_ids": sorted(db.scalars(q).all()),
    }


def own_rider(db: Session, p: Principal, user_id: str) -> User:
    u = db.get(User, user_id)
    if u is None or u.org_id != p.org_id or u.role != "rider":
        raise HTTPException(404, "Rider not found.")
    return u


@router.get("/riders")
def riders(db: DB, p: Annotated[Principal, Depends(require_operator)]) -> list[dict]:
    q = select(User).where(User.org_id == p.org_id, User.role == "rider").order_by(User.display_name)
    return [rider_out(db, u) for u in db.scalars(q).all()]


@router.post("/riders", status_code=201)
def create_rider(
    body: RiderIn, request: Request, db: DB, p: Annotated[Principal, Depends(require_admin)]
) -> dict:
    email = str(body.email).strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "A user with this e-mail already exists.")
    phone = clean_phone(body.phone)
    pw = auth.generate_password()
    now = utcnow()
    u = User(
        user_id=auth.new_id("USR"),
        org_id=p.org_id,
        email=email,
        display_name=body.display_name.strip(),
        role="rider",
        password_hash=auth.hash_password(pw),
        must_change_password=True,
        created_at=now,
    )
    db.add(u)
    db.flush()
    db.add(RiderProfile(user_id=u.user_id, org_id=p.org_id, phone=phone, created_at=now))
    assign(db, live(request), p, u, body.vehicle_ids)
    db.commit()
    return rider_out(db, u) | {"initial_password": pw}  # shown once, never stored in plaintext


@router.patch("/riders/{user_id}")
def update_rider(
    user_id: str, body: RiderPatch, request: Request, db: DB, p: Annotated[Principal, Depends(require_admin)]
) -> dict:
    u = own_rider(db, p, user_id)
    if body.display_name is not None:
        u.display_name = body.display_name.strip()
    if "phone" in body.model_fields_set:
        prof = db.get(RiderProfile, u.user_id)
        if prof is None:
            prof = RiderProfile(user_id=u.user_id, org_id=p.org_id, created_at=utcnow())
            db.add(prof)
        prof.phone = clean_phone(body.phone)
    if body.vehicle_ids is not None:
        assign(db, live(request), p, u, body.vehicle_ids)
    if body.is_active is not None:
        u.is_active = body.is_active
        if not body.is_active:
            for sess in db.scalars(select(SessionRow).where(SessionRow.user_id == u.user_id)):
                db.delete(sess)
    db.commit()
    return rider_out(db, u)


@router.post("/riders/{user_id}/test-message", status_code=202)
def rider_test_message(
    user_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_admin)]
) -> dict:
    """Send a short test WhatsApp so the rider's number can be checked before a demo."""
    u = own_rider(db, p, user_id)
    prof = db.get(RiderProfile, u.user_id)
    msg = live(request).messaging.queue(
        db,
        org_id=p.org_id,
        rider=u,
        phone=prof.phone if prof else None,
        body=(
            f"Hi {u.display_name.split(' ')[0]}, this is a ThermaGuard test. "
            "Battery alerts for your vehicle will arrive here."
        ),
        vehicle_id=None,
        alert_id=None,
    )
    return message_out(msg)


def message_out(m) -> dict:  # noqa: ANN001
    return {
        "message_id": m.message_id,
        "vehicle_id": m.vehicle_id,
        "rider_user_id": m.rider_user_id,
        "channel": m.channel,
        "to_masked": m.to_masked,
        "body": m.body,
        "status": m.status,
        "error": m.error,
        "created_at": m.created_at,
    }


@router.get("/messages")
def messages(
    request: Request,
    db: DB,
    p: Annotated[Principal, Depends(require_operator)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    lv = live(request)
    return {
        "status": lv.messaging.status(),
        "messages": [message_out(m) for m in lv.messaging.recent(db, p.org_id, limit)],
    }


# ---------------------------------------------------------------- simulation (admin, SIMULATION ONLY)


def sim(request: Request):  # noqa: ANN201
    s = request.app.state.sim
    if s is None:
        raise HTTPException(404, "Simulation control is not available.")
    return s


async def sim_call(request: Request, method: str, path: str, json: dict | None = None) -> Any:
    try:
        return await sim(request).call(method, path, json)
    except httpx.HTTPError as e:
        raise HTTPException(502, "Simulator is unreachable.") from e


@router.get("/scenarios")
async def scenarios(request: Request, p: Annotated[Principal, Depends(require_admin)]) -> Any:
    return await sim_call(request, "GET", "/scenarios")


@router.get("/scenarios/vehicles")
async def sim_vehicles(request: Request, p: Annotated[Principal, Depends(require_admin)]) -> Any:
    mine = set(live(request).vehicles_of(p.org_id))
    return [v for v in await sim_call(request, "GET", "/vehicles") if v["vehicle_id"] in mine]


class ScenarioIn(BaseModel):
    scenario: str = Field(max_length=64)
    intensity: float = Field(default=1.0, ge=0.25, le=3.0)


@router.post("/scenarios/{vehicle_id}")
async def set_scenario(
    vehicle_id: str, body: ScenarioIn, request: Request, p: Annotated[Principal, Depends(require_admin)]
) -> Any:
    own_vehicle(live(request), p, vehicle_id)
    return await sim_call(request, "POST", f"/vehicles/{vehicle_id}/scenario", body.model_dump())


@router.post("/scenarios/{vehicle_id}/pause")
async def pause(vehicle_id: str, request: Request, p: Annotated[Principal, Depends(require_admin)]) -> Any:
    own_vehicle(live(request), p, vehicle_id)
    return await sim_call(request, "POST", f"/vehicles/{vehicle_id}/pause")


@router.post("/scenarios/{vehicle_id}/resume")
async def resume(vehicle_id: str, request: Request, p: Annotated[Principal, Depends(require_admin)]) -> Any:
    own_vehicle(live(request), p, vehicle_id)
    return await sim_call(request, "POST", f"/vehicles/{vehicle_id}/resume")


# ---------------------------------------------------------------- users (admin)


def user_out(u: User) -> dict:
    return {
        "user_id": u.user_id,
        "email": u.email,
        "display_name": u.display_name,
        "role": u.role,
        "is_active": u.is_active,
        "must_change_password": u.must_change_password,
        "created_at": u.created_at,
        "last_login_at": u.last_login_at,
    }


def own_user(db: Session, p: Principal, user_id: str) -> User:
    u = db.get(User, user_id)
    if u is None or u.org_id != p.org_id:
        raise HTTPException(404, "User not found.")
    return u


@router.get("/users")
def users(db: DB, p: Annotated[Principal, Depends(require_admin)]) -> list[dict]:
    q = select(User).where(User.org_id == p.org_id, User.role != "rider").order_by(User.created_at)
    return [user_out(u) for u in db.scalars(q).all()]


class UserIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    role: StaffRole  # riders are created on the Riders page (they need a profile)


@router.post("/users", status_code=201)
def create_user(body: UserIn, db: DB, p: Annotated[Principal, Depends(require_admin)]) -> dict:
    email = str(body.email).strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "A user with this e-mail already exists.")
    pw = auth.generate_password()
    u = User(
        user_id=auth.new_id("USR"),
        org_id=p.org_id,
        email=email,
        display_name=body.display_name.strip(),
        role=body.role,
        password_hash=auth.hash_password(pw),
        must_change_password=True,
        created_at=utcnow(),
    )
    db.add(u)
    db.commit()
    return user_out(u) | {"initial_password": pw}  # shown once, never stored in plaintext


class UserPatch(BaseModel):
    role: StaffRole | None = None
    is_active: bool | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=120)


@router.patch("/users/{user_id}")
def update_user(
    user_id: str, body: UserPatch, db: DB, p: Annotated[Principal, Depends(require_admin)]
) -> dict:
    u = own_user(db, p, user_id)
    if u.role == "rider" and body.role is not None:
        raise HTTPException(409, "Riders are managed on the Riders page.")
    if u.user_id == p.user_id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(409, "You can't remove your own admin access.")
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
        if not body.is_active:  # sign them out everywhere
            for s in db.scalars(select(SessionRow).where(SessionRow.user_id == u.user_id)):
                db.delete(s)
    if body.display_name is not None:
        u.display_name = body.display_name.strip()
    db.commit()
    return user_out(u)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: str, db: DB, p: Annotated[Principal, Depends(require_admin)]) -> dict:
    u = own_user(db, p, user_id)
    pw = auth.generate_password()
    u.password_hash, u.must_change_password = auth.hash_password(pw), True
    for s in db.scalars(select(SessionRow).where(SessionRow.user_id == u.user_id)):
        db.delete(s)
    db.commit()
    return {"temporary_password": pw}


# ---------------------------------------------------------------- API keys (admin)


def key_out(k: ApiKey) -> dict:
    return {
        "key_id": k.key_id,
        "name": k.name,
        "prefix": k.prefix,
        "scopes": k.scopes,
        "created_at": k.created_at,
        "last_used_at": k.last_used_at,
        "revoked_at": k.revoked_at,
    }


@router.get("/api-keys")
def api_keys(db: DB, p: Annotated[Principal, Depends(require_admin)]) -> list[dict]:
    rows = db.scalars(select(ApiKey).where(ApiKey.org_id == p.org_id).order_by(ApiKey.created_at)).all()
    return [key_out(k) for k in rows]


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.post("/api-keys", status_code=201)
def create_api_key(body: KeyIn, db: DB, p: Annotated[Principal, Depends(require_admin)]) -> dict:
    import secrets

    raw = "tgk_" + secrets.token_urlsafe(32)
    k = ApiKey(
        key_id=auth.new_id("KEY"),
        org_id=p.org_id,
        name=body.name.strip(),
        prefix=raw[:10],
        key_hash=auth.digest(raw),
        scopes=["read"],
        created_by=p.user_id,
        created_at=utcnow(),
    )
    db.add(k)
    db.commit()
    return key_out(k) | {"api_key": raw}  # shown once


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_api_key(key_id: str, db: DB, p: Annotated[Principal, Depends(require_admin)]) -> None:
    k = db.get(ApiKey, key_id)
    if k is None or k.org_id != p.org_id:
        raise HTTPException(404, "API key not found.")
    if k.revoked_at is None:
        k.revoked_at = utcnow()
        db.commit()
