"""Free briefing sources: a local open-source model (Ollama) and a rule-based auto-summary.

- Ollama runs an open model on this machine (default `llama3.2`), so nothing leaves the laptop.
  Configure with OLLAMA_URL (default http://127.0.0.1:11434) and OLLAMA_MODEL; set OLLAMA_URL=off
  to disable. Uses Ollama's documented /api/tags and /api/chat endpoints.
- The auto-summary uses no AI at all: fixed sentences filled from the incident's own evidence,
  so it is always available and never invents anything.
- `unsafe_advice` rejects any AI text that would send someone to a compromised battery.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any

import httpx

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")
HEADINGS = (
    "What happened",
    "Why ThermaGuard raised it",
    "Rider response",
    "Recommended next steps",
    "Confidence and limits",
)

_DANGER = re.compile(
    r"\b(open|opening|touch|touching|puncture|cool|cooling|spray|pour|water on|approach|approaching)\b",
    re.I,
)
_NEGATION = re.compile(r"\b(do not|don't|never|avoid|must not|should not|not to|no one)\b", re.I)


def unsafe_advice(text: str) -> bool:
    """True if any sentence about the battery tells someone to open/touch/cool/approach it
    without a negation. Conservative on purpose: a false alarm only means a fallback is used."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        s = sentence.strip()
        if not s or not re.search(r"battery|pack|cell|vehicle", s, re.I):
            continue
        if _DANGER.search(s) and not _NEGATION.search(s):
            return True
    return False


def well_formed(text: str) -> bool:
    found = sum(1 for h in HEADINGS if re.search(rf"^\W*{re.escape(h)}\W*$", text, re.I | re.M))
    return found >= 4


# ---------------------------------------------------------------- local model (Ollama)


def ollama_model_available(url: str = OLLAMA_URL, model: str = OLLAMA_MODEL) -> bool:
    if url.lower() in ("", "off", "none"):
        return False
    try:
        r = httpx.get(f"{url}/api/tags", timeout=1.5)
        names = [m.get("name", "") for m in r.json().get("models", [])]
    except (httpx.HTTPError, ValueError):
        return False
    return any(n == model or n.startswith(f"{model}:") for n in names)


def ollama_chat(system: str, user: str, url: str = OLLAMA_URL, model: str = OLLAMA_MODEL) -> str:
    r = httpx.post(
        f"{url}/api/chat",
        json={
            "model": model,
            "stream": False,
            "options": {"temperature": 0.2},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=120,
    )
    r.raise_for_status()
    return str(r.json().get("message", {}).get("content", "")).strip()


# ---------------------------------------------------------------- rule-based auto-summary


def _t(iso: str | None) -> str:
    if not iso:
        return "unknown time"
    return datetime.fromisoformat(iso).strftime("%H:%M:%S UTC")


def _num(v: Any, digits: int = 1) -> str:
    return "n/a" if v is None else (f"{v:.{digits}f}" if isinstance(v, float) else str(v))


STATE_WORD = {
    "CRITICAL": "Critical",
    "WATCH": "Watch",
    "SENSOR_FAULT": "Sensor fault / Unknown",
    "RECOVERING": "Recovering",
    "NORMAL": "Normal",
}


def template_summary(f: dict[str, Any]) -> str:
    """Five-section briefing written only from the incident's own data (no AI, no guessing)."""
    v, timeline = f["vehicle"], f.get("timeline", [])
    first = next((e for e in timeline if e["event"] == "opened"), None)
    peak_at = next((e["at"] for e in timeline if e.get("state") == f["peak_state"]), None)
    group = f.get("localized_group")

    happened = [
        f"- {v}: incident opened at {_t(f['opened_at'])}"
        + (f" ({STATE_WORD.get(first['state'], first['state'])})" if first and first.get("state") else "")
        + ".",
        f"- Peak: {STATE_WORD.get(f['peak_state'], f['peak_state'])}, score {f['peak_score']}"
        + (f" at {_t(peak_at)}" if peak_at else "")
        + (f", localized to cell group {group}" if group else "")
        + ".",
        f"- Now: {STATE_WORD.get(f['current_state'], f['current_state'])}"
        + (f"; closed at {_t(f['closed_at'])}" if f.get("closed_at") else " (incident open)")
        + ".",
    ]

    ev = sorted(f.get("evidence_at_peak", []), key=lambda e: -(e.get("points") or 0))
    why = [f"- {e['description'].rstrip('.')} (+{e.get('points', 0)} points)." for e in ev[:4]] or [
        "- No rule evidence was recorded at the peak (data-quality or visibility incident)."
    ]
    if f.get("localization_basis"):
        why.append(f"- Localization: {f['localization_basis']}.")

    kinds = [e["event"] for e in timeline]
    rider = {
        "warned": "- The rider was warned (Critical) and has not confirmed stopping yet.",
        "acknowledged": "- The rider confirmed they stopped and moved away.",
        "unresponsive": "- The rider did not confirm within the time limit; the operator was alerted.",
    }.get(f.get("rider_warning_status") or "", "- No rider warning was needed or no rider is assigned.")
    rider_lines = [rider]
    if "rider_messaged" in kinds:
        rider_lines.append(f"- Text messages sent to the rider: {kinds.count('rider_messaged')}.")
    rider_lines.append(
        "- An operator acknowledged the incident."
        if f.get("operator_acknowledged")
        else "- Not yet acknowledged by an operator."
    )

    peak = f["peak_state"]
    if peak == "CRITICAL":
        steps = [
            "- Keep the vehicle out of service and keep people away from it.",
            "- Have the battery inspected by the OEM or an authorised service team"
            + (f", starting with cell group {group}." if group else "."),
            "- Do not open, touch or try to cool the battery.",
            "- If there is smoke or fire, call emergency services (112).",
        ]
    elif peak == "WATCH":
        steps = [
            "- Arrange an inspection soon; ride gently until then.",
            "- Keep monitoring: the system escalates to Critical if the evidence grows.",
        ]
    elif peak == "SENSOR_FAULT":
        steps = [
            "- Treat the battery as NOT confirmed safe until data returns.",
            "- Inspect the sensors and telemetry link.",
        ]
    else:
        steps = ["- Inspect the vehicle before returning it to normal service."]

    limits = [
        f"- Engine confidence {f.get('confidence')}, data quality {f.get('data_quality')}.",
        "- Rule-based summary written without AI from synthetic data and illustrative thresholds;"
        " the vehicle BMS keeps authority.",
    ]

    sections = [happened, why, rider_lines, steps, limits]
    return "\n".join(f"{h}\n" + "\n".join(lines) for h, lines in zip(HEADINGS, sections, strict=True))
