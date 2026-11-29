"""First-run demo data: two organisations, users and the vehicle registry.

Generated passwords are written ONLY to data/demo_credentials.md (git-ignored, mode 600) and
never printed or logged. Demo accounts are ready to use; admins can reset them on the Users page.
"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from thermaguard.backend.auth import generate_password, hash_password, new_id
from thermaguard.backend.db import Org, RiderProfile, User, Vehicle, VehicleAssignment
from thermaguard.contracts import utcnow
from thermaguard.settings import ROOT

ORGS = [
    (
        "org_vortex",
        "Vortex Mobility (demo)",
        ["EV-001", "EV-002", "EV-003", "EV-004", "EV-005"],
        [
            ("admin@vortex.example", "Asha Rao (Fleet admin)", "admin"),
            ("operator@vortex.example", "Ravi Kumar (Operator)", "operator"),
            ("viewer@vortex.example", "Meera Iyer (Viewer)", "viewer"),
        ],
    ),
    (
        "org_northwind",
        "Northwind Logistics (demo)",
        ["EV-006", "EV-007"],
        [("admin@northwind.example", "Leo Fernandes (Fleet admin)", "admin")],
    ),
]
# DEMO_CREDENTIALS_FILE lets a second, throwaway stack keep its logins apart from the main demo.
CREDENTIALS_FILE = Path(os.environ.get("DEMO_CREDENTIALS_FILE") or ROOT / "data" / "demo_credentials.md")


def demo_password() -> str:
    """DEMO_PASSWORD (set as a secret on a cloud host) gives every seeded demo account the same
    known password; otherwise each gets a random one, written to the git-ignored credentials file."""
    fixed = os.environ.get("DEMO_PASSWORD", "").strip()
    return fixed if len(fixed) >= 10 else generate_password()


def seed_if_empty(db: Session) -> bool:
    if db.scalar(select(Org).limit(1)) is not None:
        return False
    now = utcnow()
    lines = [
        "# Demo credentials (local only; git-ignored; regenerate by deleting data/thermaguard.db)",
        "",
        "| Organisation | E-mail | Role | Password |",
        "|---|---|---|---|",
    ]
    for org_id, name, vehicles, users in ORGS:
        db.add(Org(org_id=org_id, name=name, created_at=now))
        db.flush()
        for vid in vehicles:
            db.add(Vehicle(vehicle_id=vid, org_id=org_id))
        for email, display, role in users:
            pw = demo_password()
            db.add(
                User(
                    user_id=new_id("USR"),
                    org_id=org_id,
                    email=email,
                    display_name=display,
                    role=role,
                    password_hash=hash_password(pw),
                    created_at=now,
                )
            )
            lines.append(f"| {name} | {email} | {role} | `{pw}` |")
    db.commit()
    CREDENTIALS_FILE.parent.mkdir(exist_ok=True)
    CREDENTIALS_FILE.write_text("\n".join(lines) + "\n")
    CREDENTIALS_FILE.chmod(0o600)
    return True


# Demo riders get NO phone number: invented numbers could belong to real people. Add your own
# number on the Riders page to receive the WhatsApp alerts during a demo.
DEMO_RIDERS = [
    ("rider.ev001@vortex.example", "Arjun Nair (Rider)", ["EV-001"]),
    ("rider.ev002@vortex.example", "Kiran Das (Rider)", ["EV-002"]),
    ("rider.ev003@vortex.example", "Sana Sheikh (Rider)", ["EV-003"]),
]


def seed_demo_riders(db: Session) -> bool:
    """Add demo riders to the Vortex demo organisation once (also for databases seeded earlier)."""
    if db.get(Org, "org_vortex") is None or db.scalar(select(RiderProfile).limit(1)) is not None:
        return False
    now = utcnow()
    lines = ["", "| Organisation | E-mail | Role | Password |", "|---|---|---|---|"]
    for email, display, vehicles in DEMO_RIDERS:
        if db.scalar(select(User).where(User.email == email)) is not None:
            continue
        pw = demo_password()
        u = User(
            user_id=new_id("USR"),
            org_id="org_vortex",
            email=email,
            display_name=display,
            role="rider",
            password_hash=hash_password(pw),
            created_at=now,
        )
        db.add(u)
        db.flush()
        db.add(RiderProfile(user_id=u.user_id, org_id="org_vortex", phone=None, created_at=now))
        for vid in vehicles:
            if db.get(Vehicle, vid) is not None and db.get(VehicleAssignment, vid) is None:
                db.add(
                    VehicleAssignment(
                        vehicle_id=vid, rider_user_id=u.user_id, org_id="org_vortex", assigned_at=now
                    )
                )
        lines.append(f"| Vortex Mobility (demo) | {email} | rider ({', '.join(vehicles)}) | `{pw}` |")
    db.commit()
    CREDENTIALS_FILE.parent.mkdir(exist_ok=True)
    with CREDENTIALS_FILE.open("a") as f:
        f.write("\n".join(lines) + "\n")
    CREDENTIALS_FILE.chmod(0o600)
    return True
