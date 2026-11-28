"""AI incident briefing (Claude): a plain-language summary of an incident for fleet managers.

The deterministic rule engine decides every risk state. The briefing only EXPLAINS the evidence
the engine already published; it never changes a state, closes an incident or overrides a more
cautious result, and the UI labels it "AI-generated · advisory".

Privacy: only synthetic battery data is sent (evidence, sensor features, state timeline). No
rider or operator names, e-mails, phone numbers, notes or logins ever go into the prompt.
Sources, in order: Claude (ANTHROPIC_API_KEY in `.env`), a local open model via Ollama (free, on
this machine), then a rule-based auto-summary that needs no AI and always works.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from thermaguard.backend.briefing_local import (
    OLLAMA_MODEL,
    ollama_chat,
    ollama_model_available,
    template_summary,
    unsafe_advice,
    well_formed,
)
from thermaguard.contracts import Incident, IncidentEvent, RiskDecision

log = logging.getLogger("thermaguard.briefing")

MODEL = os.environ.get("BRIEFING_MODEL", "claude-opus-5-5")
COOLDOWN_S = 20  # one generation per incident per 20 s (cost control)

SYSTEM = """You write short incident briefings for fleet safety managers using ThermaGuard, an \
ADVISORY thermal-monitoring prototype for two-wheeler EV batteries. All data is SYNTHETIC (from a \
simulator) and all thresholds are ILLUSTRATIVE, not validated safety limits.

A deterministic rule engine already decided the risk state from the evidence you are given. \
Explain that decision; never contradict it, never call the battery safe, never downgrade the \
state, and never claim the system is a certified or validated thermal-runaway predictor. The \
vehicle's own battery management system (BMS) keeps authority.

Safety rules for your recommendations:
- Never tell anyone to approach, open, touch, puncture or cool a battery that may be compromised.
- Recommend keeping people away, taking the vehicle out of service, and inspection by the OEM or \
an authorised service team. If the data mentions smoke or fire, say: call emergency services (112).
- Do not invent facts that are not in the data. Say so when something is unknown.

Write plain text, under 180 words, with exactly these headings, each on its own line followed by \
1-3 short lines (use "- " for list items, no other markdown):
What happened
Why ThermaGuard raised it
Rider response
Recommended next steps
Confidence and limits"""


class BriefingUnavailable(Exception):
    """Not configured, refused, or the AI service failed. The message is safe to show users."""


@dataclass
class Briefing:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    source: str = "claude"  # claude | local_ai | auto
    note: str | None = None  # why an earlier source was skipped


def incident_facts(
    inc: Incident, events: list[IncidentEvent], decision: RiskDecision | None
) -> dict[str, Any]:
    """Only synthetic battery data. Deliberately leaves out every actor, note and identity."""
    facts: dict[str, Any] = {
        "vehicle": inc.vehicle_id,
        "data": "synthetic (simulator), thresholds illustrative",
        "opened_at": inc.opened_at.isoformat(),
        "closed_at": inc.closed_at.isoformat() if inc.closed_at else None,
        "current_state": inc.state,
        "peak_state": inc.peak_state,
        "score": inc.score,
        "peak_score": inc.peak_score,
        "confidence": inc.confidence,
        "data_quality": inc.data_quality,
        "localized_group": inc.localization_group_id,
        "localization_basis": inc.localization_basis,
        "engine_recommended_action": inc.recommended_action,
        "operator_acknowledged": inc.acknowledged_at is not None,
        "rider_warning_status": inc.rider_status,
        "evidence_at_peak": [
            {
                "signal": e.signal,
                "value": e.value,
                "unit": e.unit,
                "threshold": e.threshold,
                "persisted_s": e.persisted_s,
                "points": e.contribution,
                "group": e.group_id,
                "description": e.description,
            }
            for e in inc.evidence
        ],
        "timeline": [
            {"at": ev.at.isoformat(), "event": ev.kind, "state": ev.state, "score": ev.score}
            for ev in events  # no actor, actor_user_id or note: they can hold names or numbers
        ],
    }
    f = decision.features if decision is not None and decision.vehicle_id == inc.vehicle_id else None
    if f is not None:
        facts["latest_sensor_features"] = {
            "group_temps_c": f.group_temps_c,
            "group_slopes_c_per_min": f.group_slopes_c_per_min,
            "voltage_residuals_v": f.voltage_residuals_v,
            "temp_spread_c": f.temp_spread_c,
            "max_cell_temp_c": f.max_cell_temp_c,
            "current_a": f.current_a,
            "soc_pct": f.soc_pct,
            "charging": f.charging,
            "idle": f.idle,
            "ambient_temp_c": f.ambient_temp_c,
            "latest_state": decision.risk_state if decision else None,
        }
    return facts


class BriefingService:
    def __init__(self, client: Any | None = None, local_chat: Any | None = None) -> None:
        self._client = client
        self._local_chat = local_chat  # tests inject a fake; None = real Ollama if running

    @property
    def configured(self) -> bool:
        """Always true: without Claude or a local model, the rule-based auto-summary is used."""
        return True

    @property
    def claude_configured(self) -> bool:
        return self._client is not None or bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())

    def sources(self) -> list[str]:
        out = ["Claude Opus 5.5"] if self.claude_configured else []
        if self.local_ok():
            out.append(f"local {OLLAMA_MODEL} (Ollama)")
        return [*out, "auto-summary (no AI)"]

    def local_ok(self) -> bool:
        return self._local_chat is not None or ollama_model_available()

    def generate(self, facts: dict[str, Any]) -> Briefing:
        """Claude -> local model -> rule-based auto-summary. AI text that fails the format or
        safety check is discarded and the next source is used."""
        notes: list[str] = []
        user = "Write the briefing for this incident. Incident data (JSON):\n" + json.dumps(
            facts, indent=1, default=str
        )
        if self.claude_configured:
            try:
                b = self._claude(user)
                if unsafe_advice(b.text):
                    notes.append("Claude's text failed the safety check")
                else:
                    return b
            except BriefingUnavailable as e:
                notes.append(f"Claude unavailable: {e}")
        if self.local_ok():
            try:
                chat = self._local_chat or ollama_chat
                text = chat(SYSTEM, user)
                if not well_formed(text):
                    notes.append("the local model's answer was incomplete")
                elif unsafe_advice(text):
                    notes.append("the local model's text failed the safety check")
                else:
                    return Briefing(
                        text=text[:4000],
                        model=f"{OLLAMA_MODEL} (local, Ollama)",
                        input_tokens=0,
                        output_tokens=0,
                        source="local_ai",
                        note="; ".join(notes) or None,
                    )
            except (httpx.HTTPError, ValueError) as e:
                notes.append(f"local model unavailable ({type(e).__name__})")
        return Briefing(
            text=template_summary(facts),
            model="auto-summary (no AI)",
            input_tokens=0,
            output_tokens=0,
            source="auto",
            note="; ".join(notes) or None,
        )

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(max_retries=2, timeout=90.0)
        return self._client

    def _claude(self, user: str) -> Briefing:
        import anthropic

        client = self._get_client()
        try:
            resp = client.beta.messages.create(
                model=MODEL,
                max_tokens=4000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # if Claude declines, the API retries on a fallback model
                output_config={"effort": "medium"},
                system=SYSTEM,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.AuthenticationError as e:
            raise BriefingUnavailable("The AI service rejected the API key. Check ANTHROPIC_API_KEY.") from e
        except anthropic.PermissionDeniedError as e:
            raise BriefingUnavailable("The API key may not use this model.") from e
        except anthropic.RateLimitError as e:
            raise BriefingUnavailable("The AI service is busy (rate limit). Try again in a minute.") from e
        except anthropic.APIStatusError as e:
            log.warning("briefing failed: HTTP %s", e.status_code)
            if "credit balance" in str(e.message).lower():
                raise BriefingUnavailable(
                    "The Anthropic account has no API credit. Add credit under Plans & Billing at "
                    "console.anthropic.com, then try again."
                ) from e
            raise BriefingUnavailable(f"The AI service returned an error ({e.status_code}).") from e
        except anthropic.APIConnectionError as e:
            raise BriefingUnavailable("Could not reach the AI service. Check the internet connection.") from e

        if resp.stop_reason == "refusal":
            raise BriefingUnavailable(
                "The AI declined to write this briefing. The rule-based evidence above still applies."
            )
        text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
        if not text:
            raise BriefingUnavailable("The AI returned an empty briefing. Try again.")
        usage = resp.usage
        return Briefing(
            text=text[:4000],
            model=str(resp.model),
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        )
