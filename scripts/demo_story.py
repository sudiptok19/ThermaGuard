"""Scripted demo storyline for the pitch video (SIMULATION ONLY, synthetic data).

    uv run python -m scripts.demo_story                    # full story (~6 min), narrated
    uv run python -m scripts.demo_story --reset            # just put the fleet back to healthy
    uv run python -m scripts.demo_story --recover-after 300

Signs in as the local demo admin (data/demo_credentials.md), resets the fleet, then injects:
  t+0   EV-002 cell-group imbalance   → Watch → Critical, localized to G4
  t+30  EV-003 post-charge heating    → idle heating → Watch → Critical, localized to G3
  t+60  EV-005 sensor dropout         → Sensor fault / Unknown (never Normal)
and prints every state change, incident and rider-warning step as it happens (open
/rider/EV-002 to acknowledge as the rider; otherwise it escalates after 60 s). Optional recovery.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
BASELINE = {
    "EV-001": "healthy_ride",
    "EV-002": "healthy_ride",
    "EV-003": "parked_healthy",
    "EV-004": "hot_ambient",
    "EV-005": "charging_healthy",
}
STORY = [  # (seconds after start, vehicle, scenario, what to say)
    (0, "EV-002", "cell_imbalance", "cell-group imbalance starts on EV-002 (riding)"),
    (30, "EV-003", "post_charge_heating", "EV-003 is parked after charging and starts warming"),
    (60, "EV-005", "sensor_dropout", "EV-005's temperature sensors start dropping out"),
]
LABEL = {
    "NORMAL": "Normal",
    "WATCH": "Watch",
    "CRITICAL": "Critical",
    "SENSOR_FAULT": "Sensor fault / Unknown",
    "RECOVERING": "Recovering",
}

RIDER = {
    "warned": "warned on the rider app (simulated); waiting for acknowledgement",
    "acknowledged": "acknowledged: stopped and moved away",
    "unresponsive": "UNRESPONSIVE after the timeout: operator alerted",
}


def admin_password(email: str) -> str:
    creds = ROOT / "data" / "demo_credentials.md"
    for line in creds.read_text().splitlines():
        if email in line and (m := re.search(r"`([^`]+)`", line)):
            return m.group(1)
    sys.exit(f"no password for {email} in {creds} (start the backend once to generate demo logins)")


def client(api: str, email: str) -> httpx.Client:
    c = httpx.Client(base_url=api, timeout=10)
    r = c.post("/api/auth/login", json={"email": email, "password": admin_password(email)})
    if r.status_code != 200:
        sys.exit(f"sign-in failed: {r.status_code} {r.text[:200]}")
    c.headers["x-csrf-token"] = r.json()["csrf_token"]
    return c


def set_scenario(c: httpx.Client, vid: str, scenario: str, intensity: float) -> None:
    r = c.post(f"/api/scenarios/{vid}", json={"scenario": scenario, "intensity": intensity})
    if r.status_code != 200:
        print(f"  ! could not set {vid} → {scenario}: {r.status_code} {r.text[:120]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--email", default="admin@vortex.example")
    ap.add_argument("--intensity", type=float, default=2.0, help=">1 is an exaggerated demo setting")
    ap.add_argument("--reset", action="store_true", help="only reset the fleet to healthy")
    ap.add_argument("--recover-after", type=int, default=0, help="start recovery N s after t+0")
    ap.add_argument("--duration", type=int, default=360)
    ap.add_argument("--settle-timeout", type=int, default=600, help="max wait for an all-Normal fleet")
    a = ap.parse_args()

    c = client(a.api, a.email)
    for vid, sc in BASELINE.items():
        set_scenario(c, vid, sc, 1.0)
    print("fleet reset to healthy baselines (SYNTHETIC data, illustrative thresholds)")
    if a.reset:
        return

    deadline = time.monotonic() + a.settle_timeout
    while time.monotonic() < deadline:
        fleet = {v["vehicle_id"]: v["risk_state"] for v in c.get("/api/fleet").json()}
        busy = {v: s for v, s in fleet.items() if v in BASELINE and s != "NORMAL"}
        if not busy:
            break
        waiting = ", ".join(f"{v} {LABEL[s]}" for v, s in sorted(busy.items()))
        print(f"waiting for the fleet to settle: {waiting}")
        time.sleep(15)
    else:
        print("fleet did not fully settle; starting anyway")

    states: dict[str, str] = {}
    seen_events: set[str] = {i["incident_id"] for i in c.get("/api/incidents?open=true&limit=200").json()}
    rider: dict[str, str | None] = {}
    pending = list(STORY)
    recovered = False
    t0 = time.monotonic()
    while (elapsed := time.monotonic() - t0) < a.duration:
        while pending and elapsed >= pending[0][0]:
            _, vid, sc, say = pending.pop(0)
            set_scenario(c, vid, sc, a.intensity if sc != "sensor_dropout" else 1.0)
            print(f"[{elapsed:5.0f}s] ▶ {say}")
        if a.recover_after and not recovered and elapsed >= a.recover_after:
            for vid in ("EV-002", "EV-003"):
                set_scenario(c, vid, "recovery", 1.0)
            set_scenario(c, "EV-005", BASELINE["EV-005"], 1.0)
            print(
                f"[{elapsed:5.0f}s] ▶ fault sources removed: recovery begins "
                "(Critical holds until the evidence clears)"
            )
            recovered = True
        for v in c.get("/api/fleet").json():
            vid, st = v["vehicle_id"], v["risk_state"]
            if states.get(vid) != st:
                if vid in states:
                    where = f" · {v['localization']['group_id']}" if v["localization"]["group_id"] else ""
                    change = f"{LABEL[states[vid]]} → {LABEL[st]}{where}"
                    print(f"[{elapsed:5.0f}s]   {vid}: {change} (score {v['risk_score']})")
                states[vid] = st
        for inc in c.get("/api/incidents?open=true&limit=20").json():
            iid = inc["incident_id"]
            if iid not in seen_events:
                seen_events.add(iid)
                print(f"[{elapsed:5.0f}s]   incident opened for {inc['vehicle_id']} → {LABEL[inc['state']]}")
            rs = inc.get("rider_status")
            if rs and rider.get(iid) != rs:
                print(f"[{elapsed:5.0f}s]   {inc['vehicle_id']} rider: {RIDER[rs]}")
            rider[iid] = rs
        time.sleep(2)
    print("story complete")


if __name__ == "__main__":
    main()
