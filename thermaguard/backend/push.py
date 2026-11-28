"""Web Push delivery of rider warnings (SIMULATED rider app).

A rider's phone registers once from the rider app; afterwards the browser vendor's push service
shows our warning as a system notification on top of whatever app is open (e.g. navigation),
even when the ThermaGuard page is closed. No third-party account is needed: we sign each push
with our own VAPID key (generated locally, kept in the git-ignored data/ folder).

Safety: the notification tells the rider to pull over WHEN SAFE; it never asks for input while
riding. Opening it shows the rider app, where the rider acknowledges after stopping.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Callable
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02
from py_vapid.utils import b64urlencode
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thermaguard.backend.db import PushSubscriptionRow
from thermaguard.contracts import RiderAlertView, utcnow
from thermaguard.settings import ROOT

log = logging.getLogger("thermaguard.push")

# Only real browser push services, so the backend can never be made to POST to arbitrary hosts.
PUSH_HOST_SUFFIXES = (
    "fcm.googleapis.com",  # Chrome, Edge (Android + desktop), Samsung Internet
    "push.services.mozilla.com",  # Firefox
    "push.apple.com",  # Safari / iOS home-screen web apps
    "notify.windows.com",  # legacy Edge
)
# Identifies the sender to push services (VAPID "sub" claim). Deliberately generic.
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:alerts@thermaguard.example")
REMINDER_AFTER_S = int(os.environ.get("RIDER_PUSH_REMINDER_S", "30"))  # ILLUSTRATIVE

TTL_S = {"critical": 600, "advisory": 1800, "monitoring_unavailable": 1800, "cleared": 3600}


def subscription_id(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


def allowed_endpoint(endpoint: str) -> bool:
    u = urlparse(endpoint)
    host = (u.hostname or "").lower()
    return (
        u.scheme == "https"
        and len(endpoint) <= 1000
        and any(host == s or host.endswith("." + s) for s in PUSH_HOST_SUFFIXES)
    )


def notification_payload(view: RiderAlertView, reminder: bool = False) -> dict:
    a = view.alert
    # Critical: the first, most important actions only
    body = " ".join(a.steps[:2]) if a.level == "critical" else a.message
    return {
        "title": ("Reminder: " if reminder else "") + a.title,
        "body": body[:240],
        "tag": a.alert_id,  # a reminder replaces the same notification instead of stacking
        "level": a.level,
        "vehicle_id": a.vehicle_id,
        "url": f"/rider/{a.vehicle_id}",
        "require_interaction": a.level == "critical",
        "renotify": a.level == "critical",
        "simulated": True,
    }


@dataclass
class PushResult:
    sent: int = 0
    removed: int = 0
    failed: int = 0


# (subscription_info, json payload, ttl seconds, urgency) -> HTTP status from the push service
Sender = Callable[[dict, str, int, str], int]


def load_vapid(path: Path) -> Vapid02:
    if path.exists():
        return Vapid02.from_file(str(path))
    v = Vapid02()
    v.generate_keys()
    path.parent.mkdir(parents=True, exist_ok=True)
    v.save_key(str(path))
    path.chmod(0o600)
    log.info("generated a new Web Push (VAPID) key in %s", path)
    return v


class PushService:
    def __init__(
        self,
        sm: sessionmaker,
        key_file: Path | None = None,
        sender: Sender | None = None,
        executor: Executor | None = None,
    ) -> None:
        self.sm = sm
        self.key_file = key_file or Path(
            os.environ.get("VAPID_KEY_FILE") or ROOT / "data" / "vapid_private.pem"
        )
        self._vapid: Vapid02 | None = None
        self.sender = sender or self._webpush
        self.executor = executor or ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")
        self.sent_by_org: dict[str, int] = {}  # notifications accepted by push services (Pipeline page)

    # ------------------------------------------------------------------ keys

    @property
    def vapid(self) -> Vapid02:
        if self._vapid is None:
            self._vapid = load_vapid(self.key_file)
        return self._vapid

    def public_key(self) -> str:
        raw = self.vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return b64urlencode(raw)

    # ------------------------------------------------------------------ registrations

    def subscribe(
        self,
        db: Session,
        *,
        vehicle_id: str,
        org_id: str,
        user_id: str,
        endpoint: str,
        p256dh: str,
        auth: str,
    ) -> str:
        sid = subscription_id(endpoint)
        row = db.get(PushSubscriptionRow, sid)
        if row is None:
            row = PushSubscriptionRow(subscription_id=sid, created_at=utcnow(), endpoint=endpoint)
            db.add(row)
        row.vehicle_id, row.org_id, row.user_id = vehicle_id, org_id, user_id
        row.p256dh, row.auth = p256dh, auth
        db.commit()
        return sid

    def unsubscribe(self, db: Session, endpoint: str, user_id: str) -> bool:
        row = db.get(PushSubscriptionRow, subscription_id(endpoint))
        if row is None or row.user_id != user_id:
            return False
        db.delete(row)
        db.commit()
        return True

    def count(self, db: Session, vehicle_id: str) -> int:
        q = select(PushSubscriptionRow.subscription_id).where(PushSubscriptionRow.vehicle_id == vehicle_id)
        return len(db.scalars(q).all())

    # ------------------------------------------------------------------ delivery

    def _webpush(self, info: dict, data: str, ttl: int, urgency: str) -> int:
        from pywebpush import WebPushException, webpush

        try:
            resp = webpush(
                info,
                data=data,
                vapid_private_key=self.vapid,
                vapid_claims={"sub": VAPID_SUBJECT},
                ttl=ttl,
                headers={"Urgency": urgency},
                timeout=10,
            )
            return resp.status_code
        except WebPushException as e:
            return e.response.status_code if e.response is not None else 0

    def send_now(self, vehicle_id: str, payload: dict, level: str) -> PushResult:
        """Deliver to every phone registered for the vehicle (runs on the worker thread)."""
        res = PushResult()
        with self.sm() as db:
            rows = db.scalars(
                select(PushSubscriptionRow).where(PushSubscriptionRow.vehicle_id == vehicle_id)
            ).all()
            if not rows:
                return res
            data = json.dumps(payload)
            urgency = "high" if level == "critical" else "normal"
            for row in rows:
                info = {"endpoint": row.endpoint, "keys": {"p256dh": row.p256dh, "auth": row.auth}}
                try:
                    status = self.sender(info, data, TTL_S.get(level, 1800), urgency)
                except Exception as e:  # noqa: BLE001 - one bad phone must not stop the others
                    log.warning("push to a %s phone failed: %s", vehicle_id, type(e).__name__)
                    status = 0
                if 200 <= status < 300:
                    row.last_sent_at = utcnow()
                    res.sent += 1
                    self.sent_by_org[row.org_id] = self.sent_by_org.get(row.org_id, 0) + 1
                elif status in (404, 410):  # the browser unsubscribed or the registration expired
                    db.delete(row)
                    res.removed += 1
                else:
                    res.failed += 1
            db.commit()
        log.info(
            "rider push %s %s: %d sent, %d removed, %d failed",
            vehicle_id,
            payload.get("level"),
            res.sent,
            res.removed,
            res.failed,
        )
        return res

    def send(self, vehicle_id: str, payload: dict, level: str) -> None:
        """Queue a delivery; never blocks the live feed."""
        self.executor.submit(self.send_now, vehicle_id, payload, level)

    def alert(self, view: RiderAlertView, reminder: bool = False) -> None:
        self.send(view.alert.vehicle_id, notification_payload(view, reminder), view.alert.level)
