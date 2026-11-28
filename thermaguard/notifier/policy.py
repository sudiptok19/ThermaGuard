"""What to tell the rider, and when (pure: no I/O, no wall clock; time comes from the decision).

SIMULATED rider app, advisory only. The wording follows the project's safety rules: it tells the
rider to get to safety and call for help; it never asks anyone to open, touch or cool a battery,
never claims a certified prediction, and never commands the vehicle or overrides the BMS.

  -> CRITICAL                         critical warning, must be acknowledged by the rider
  -> WATCH                            quiet advisory (no acknowledgement; avoids alarm fatigue)
  NORMAL/WATCH/RECOVERING -> SENSOR_FAULT   "monitoring unavailable" notice
  WATCH/RECOVERING/SENSOR_FAULT -> NORMAL   "cleared" notice (only after something was sent)
"""

from __future__ import annotations

from thermaguard.contracts import RiderAlert, RiderAlertLevel, RiskDecision

EMERGENCY = "If you see smoke or fire, call emergency services (112)."
NO_BATTERY = "Do not open, touch or try to cool the battery."

CRITICAL_TEXT: dict[str, tuple[str, str, list[str]]] = {
    "riding": (
        "Battery overheating risk: stop safely",
        "ThermaGuard has detected a possible battery overheating risk on your vehicle.",
        [
            "When it is safe, pull over and stop away from traffic.",
            "Switch the vehicle off.",
            "Get off and move well away from the vehicle. Keep other people away.",
            NO_BATTERY,
            "Call fleet support. " + EMERGENCY,
        ],
    ),
    "parked": (
        "Battery overheating risk: keep away",
        "ThermaGuard has detected a possible battery overheating risk on your parked vehicle.",
        [
            "Do not ride the vehicle.",
            "Stay well away from the vehicle. Keep other people away.",
            NO_BATTERY,
            "Call fleet support. " + EMERGENCY,
        ],
    ),
    "charging": (
        "Battery overheating risk while charging",
        "ThermaGuard has detected a possible battery overheating risk while your vehicle is charging. "
        "Fleet support has requested that charging stops (simulated).",
        [
            "Move away from the vehicle and the charger. Keep other people away.",
            "Do not touch the vehicle, the battery or the charger.",
            "Call fleet support. " + EMERGENCY,
        ],
    ),
}


def _situation(d: RiskDecision) -> str:
    f = d.features
    if f is not None and f.charging:
        return "charging"
    if f is not None and f.idle:
        return "parked"
    return "riding"


class RiderNotifier:
    def __init__(self) -> None:
        self.last_level: dict[str, RiderAlertLevel] = {}  # per vehicle, last alert sent

    def on_decision(self, d: RiskDecision) -> RiderAlert | None:
        if not d.state_changed or d.previous_state is None:
            return None
        cur, prev = d.risk_state, d.previous_state
        sent_before = self.last_level.get(d.vehicle_id)
        if cur == "CRITICAL":
            title, message, steps = CRITICAL_TEXT[_situation(d)]
            alert = self._make(d, "critical", title, message, steps, requires_ack=True)
        elif cur == "WATCH":
            alert = self._make(
                d,
                "advisory",
                "Battery check recommended",
                "A battery reading needs attention. Fleet support is watching it.",
                [
                    "Ride gently and plan to have the vehicle checked.",
                    "If it gets worse, you will get a clear warning here telling you to stop.",
                ],
            )
        elif cur == "SENSOR_FAULT" and prev in ("NORMAL", "WATCH", "RECOVERING"):
            alert = self._make(
                d,
                "monitoring_unavailable",
                "Battery monitoring unavailable",
                "ThermaGuard cannot read your battery sensors right now, so it cannot warn you "
                "about overheating.",
                [
                    "Have the vehicle checked soon.",
                    "If you notice smoke, a burning smell or unusual heat, stop safely and move "
                    "away from the vehicle. " + EMERGENCY,
                ],
            )
        elif cur == "NORMAL" and sent_before not in (None, "cleared"):
            after_critical = sent_before == "critical"
            alert = self._make(
                d,
                "cleared",
                "Battery readings back to normal",
                "The earlier battery warning has cleared.",
                ["Have the vehicle inspected before you ride again."]
                if after_critical
                else ["No action needed. Monitoring continues."],
            )
        else:
            return None
        self.last_level[d.vehicle_id] = alert.level
        return alert

    @staticmethod
    def _make(
        d: RiskDecision,
        level: RiderAlertLevel,
        title: str,
        message: str,
        steps: list[str],
        requires_ack: bool = False,
    ) -> RiderAlert:
        return RiderAlert(
            alert_id=f"RA-{d.vehicle_id}-{int(d.created_at.timestamp() * 1000)}",
            vehicle_id=d.vehicle_id,
            level=level,
            title=title,
            message=message,
            steps=steps,
            requires_ack=requires_ack,
            risk_state=d.risk_state,
            risk_score=d.risk_score,
            group_id=d.localization.group_id,
            decision_created_at=d.created_at,
            created_at=d.created_at,
        )
