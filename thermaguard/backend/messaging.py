"""Rider messages over WhatsApp (Twilio), Critical warnings only.

Configured from `.env` (never committed):
    TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN   -> send for real through Twilio's Messages API
    TWILIO_WHATSAPP_FROM                    -> sender; default is Twilio's WhatsApp sandbox number
Without credentials every message is recorded as "simulated" in the outbox and nothing leaves
this machine. With the sandbox, only phones that joined it (by sending its join code) receive.

Privacy: phone numbers are personal data. They are read from the rider profile at send time,
masked in the outbox, the audit trail and logs, and never returned by any rider-facing API.
Safety: the text tells the rider to pull over WHEN SAFE and never asks for a reply while riding.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass, field

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thermaguard.backend.auth import new_id
from thermaguard.backend.db import OutboundMessage, RiderProfile, User, VehicleAssignment
from thermaguard.contracts import RiderAlertView, utcnow

log = logging.getLogger("thermaguard.messaging")

E164 = re.compile(r"^\+[1-9]\d{7,14}$")
TWILIO_SANDBOX_FROM = "whatsapp:+14155238886"


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "no number"
    return f"{phone[:3]} •••••• {phone[-4:]}" if len(phone) > 7 else "••••"


def scrub(text: str) -> str:
    """Hide phone-number-like digit runs (provider errors can echo the number back)."""
    return re.sub(r"\+?\d[\d ]{6,}\d", "[number hidden]", text)[:300]


@dataclass(frozen=True)
class TwilioSettings:
    account_sid: str
    auth_token: str = field(repr=False)
    whatsapp_from: str = TWILIO_SANDBOX_FROM


def twilio_from_env() -> TwilioSettings | None:
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    if not (sid and token):
        return None
    sender = os.environ.get("TWILIO_WHATSAPP_FROM", "").strip() or TWILIO_SANDBOX_FROM
    if not sender.startswith("whatsapp:"):
        sender = f"whatsapp:{sender}"
    return TwilioSettings(sid, token, sender)


def critical_text(view: RiderAlertView, rider_name: str, reminder: bool) -> str:
    a = view.alert
    first = rider_name.split(" ")[0].split("(")[0].strip() or "Rider"
    lines = [
        f"{'REMINDER: ' if reminder else ''}⚠️ ThermaGuard alert for {a.vehicle_id}",
        f"Hi {first}, {a.title.lower()}.",
        a.message,
        "",
        *[f"• {s}" for s in a.steps],
        "",
        "Only once you have stopped: confirm in the ThermaGuard rider app.",
        "(Demo: synthetic data, advisory only.)",
    ]
    return "\n".join(lines)[:1500]


# (to E.164, body) -> (status "sent"/"failed", provider ref, error)
Sender = Callable[[str, str], tuple[str, str | None, str | None]]


class MessagingService:
    def __init__(
        self,
        sm: sessionmaker,
        twilio: TwilioSettings | None = None,
        sender: Sender | None = None,
        executor: Executor | None = None,
    ) -> None:
        self.sm = sm
        self.twilio = twilio if twilio is not None else twilio_from_env()
        self.sender = sender or self._twilio_send
        self.executor = executor or ThreadPoolExecutor(max_workers=2, thread_name_prefix="whatsapp")

    @property
    def channel(self) -> str:
        return "whatsapp" if self.twilio is not None or self.sender != self._twilio_send else "simulated"

    def status(self) -> dict:
        return {
            "channel": self.channel,
            "provider": "Twilio WhatsApp" if self.twilio else None,
            "sandbox": bool(self.twilio and self.twilio.whatsapp_from == TWILIO_SANDBOX_FROM),
            "sends": "Critical warnings and one reminder",
        }

    # ------------------------------------------------------------------ provider

    def _twilio_send(self, to: str, body: str) -> tuple[str, str | None, str | None]:
        tw = self.twilio
        if tw is None:
            return "simulated", None, None
        url = f"https://api.twilio.com/2010-04-01/Accounts/{tw.account_sid}/Messages.json"
        try:
            r = httpx.post(
                url,
                data={"From": tw.whatsapp_from, "To": f"whatsapp:{to}", "Body": body},
                auth=(tw.account_sid, tw.auth_token),
                timeout=15,
            )
        except httpx.HTTPError as e:
            return "failed", None, type(e).__name__
        if r.status_code in (200, 201):
            return "sent", str(r.json().get("sid", ""))[:64] or None, None
        try:
            detail = r.json()
            err = f"{r.status_code} code {detail.get('code')}: {detail.get('message', '')}"
        except ValueError:
            err = f"HTTP {r.status_code}"
        return "failed", None, scrub(err)

    # ------------------------------------------------------------------ queueing

    def rider_for(self, db: Session, vehicle_id: str) -> tuple[User, RiderProfile] | None:
        a = db.get(VehicleAssignment, vehicle_id)
        if a is None:
            return None
        u, prof = db.get(User, a.rider_user_id), db.get(RiderProfile, a.rider_user_id)
        if u is None or prof is None or not u.is_active:
            return None
        return u, prof

    def queue(
        self,
        db: Session,
        *,
        org_id: str,
        rider: User,
        phone: str | None,
        body: str,
        vehicle_id: str | None,
        alert_id: str | None,
    ) -> OutboundMessage:
        msg = OutboundMessage(
            message_id=new_id("MSG"),
            org_id=org_id,
            vehicle_id=vehicle_id,
            rider_user_id=rider.user_id,
            alert_id=alert_id,
            channel=self.channel,
            to_masked=mask_phone(phone),
            body=body,
            status="queued" if (phone and self.channel == "whatsapp") else "simulated",
            created_at=utcnow(),
        )
        if not phone:
            msg.error = "No phone number on file for this rider."
        db.add(msg)
        db.commit()
        if msg.status == "queued":
            self.executor.submit(self._deliver, msg.message_id, phone, body)
        return msg

    def _deliver(self, message_id: str, phone: str, body: str) -> None:
        try:
            status, ref, err = self.sender(phone, body)
        except Exception as e:  # noqa: BLE001 - record any provider failure, never crash
            status, ref, err = "failed", None, type(e).__name__
        with self.sm() as db:
            m = db.get(OutboundMessage, message_id)
            if m is not None:
                m.status, m.provider_ref, m.error = status, ref, err
                db.commit()
        log.info("rider message %s: %s%s", message_id, status, f" ({err})" if err else "")

    def critical_alert(self, view: RiderAlertView, org_id: str, reminder: bool) -> OutboundMessage | None:
        """Message the assigned rider about a Critical warning. None if no rider is assigned."""
        if view.alert.level != "critical":
            return None
        with self.sm() as db:
            found = self.rider_for(db, view.alert.vehicle_id)
            if found is None:
                return None
            user, prof = found
            return self.queue(
                db,
                org_id=org_id,
                rider=user,
                phone=prof.phone,
                body=critical_text(view, user.display_name, reminder),
                vehicle_id=view.alert.vehicle_id,
                alert_id=view.alert.alert_id,
            )

    def recent(self, db: Session, org_id: str, limit: int = 50) -> list[OutboundMessage]:
        q = (
            select(OutboundMessage)
            .where(OutboundMessage.org_id == org_id)
            .order_by(OutboundMessage.created_at.desc())
            .limit(limit)
        )
        return list(db.scalars(q).all())
