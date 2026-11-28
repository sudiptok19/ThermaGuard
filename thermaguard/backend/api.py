"""HTTP API used by the dashboard (contract: frontend/README.md).

Every route depends on an auth requirement and is scoped to the caller's organisation; another
organisation's resource answers 404. Public: login, liveness and capabilities only.
"""

from __future__ import annotations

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
    require_operator,
    require_signed_in,
    require_viewer,
)
from thermaguard.backend.db import ApiKey, IncidentEventRow, IncidentRow, Org, SessionRow, User
from thermaguard.backend.live import Live
from thermaguard.backend.push import allowed_endpoint
from thermaguard.contracts import (
    STATE_PRIORITY,
    HistoryPoint,
    Incident,
    IncidentDetail,
    IncidentEvent,
    Localization,
    RiderAlertView,
    RiderInbox,
    Role,
    SystemHealth,
    VehicleDetail,
    VehicleSummary,
    utcnow,
)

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
    }


# ---------------------------------------------------------------- auth


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: DB) -> dict:
    user, token, csrf = auth.login(db, body.email, body.password)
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


@router.get("/config")
def config(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> dict:
    return request.app.state.thresholds.public()


@router.get("/health")
def health(request: Request, p: Annotated[Principal, Depends(require_viewer)]) -> SystemHealth | None:
    return live(request).health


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


# ---------------------------------------------------------------- rider app (SIMULATED)


@router.get("/rider/{vehicle_id}")
def rider_inbox(
    vehicle_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> RiderInbox:
    lv = live(request)
    own_vehicle(lv, p, vehicle_id)
    return RiderInbox(
        vehicle_id=vehicle_id,
        current=lv.rider.current.get(vehicle_id),
        recent=lv.rider.recent(db, vehicle_id),
        ack_timeout_s=lv.rider.ack_timeout_s,
    )


@router.post("/rider/alerts/{alert_id}/ack")
def rider_acknowledge(
    alert_id: str, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> RiderAlertView:
    """The rider confirms they have stopped and moved away. Any signed-in member of the
    vehicle's organisation can act as the rider in this SIMULATED app; API keys cannot."""
    if p.kind == "api_key":
        raise HTTPException(403, "API keys are read-only.")
    lv = live(request)
    view = lv.rider.get(db, alert_id)
    if view is None or lv.org_of.get(view.alert.vehicle_id) != p.org_id:
        raise HTTPException(404, "Rider alert not found.")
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
    request: Request, p: Annotated[Principal, Depends(require_viewer)], vehicle_id: str | None = None
) -> dict:
    """The public VAPID key the browser needs to register (public by design)."""
    lv = live(request)
    out: dict[str, Any] = {"enabled": True, "public_key": lv.push.public_key()}
    if vehicle_id is not None:
        own_vehicle(lv, p, vehicle_id)
        with request.app.state.sessionmaker() as db:
            out["registered_phones"] = lv.push.count(db, vehicle_id)
    return out


@router.post("/push/subscriptions", status_code=201)
def push_subscribe(
    body: PushSubscribeIn, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> dict:
    """Register this browser for the vehicle's rider warnings (SIMULATED rider app)."""
    no_api_keys(p)
    lv = live(request)
    own_vehicle(lv, p, body.vehicle_id)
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
    body: PushUnsubscribeIn, request: Request, db: DB, p: Annotated[Principal, Depends(require_viewer)]
) -> Response:
    no_api_keys(p)
    if not live(request).push.unsubscribe(db, body.endpoint, p.user_id):
        raise HTTPException(404, "Subscription not found.")
    return Response(status_code=204)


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
    rows = db.scalars(select(User).where(User.org_id == p.org_id).order_by(User.created_at)).all()
    return [user_out(u) for u in rows]


class UserIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    role: Role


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
    role: Role | None = None
    is_active: bool | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=120)


@router.patch("/users/{user_id}")
def update_user(
    user_id: str, body: UserPatch, db: DB, p: Annotated[Principal, Depends(require_admin)]
) -> dict:
    u = own_user(db, p, user_id)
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
