# ruff: noqa: E501  (long report text and layout lines read better unbroken)
"""Incident report as a PDF (for fleet managers, insurers or the OEM service team).

One document per incident: summary, the rule evidence at the peak, a sensor snapshot, the full
audit timeline, and the latest briefing with its source label. Built with ReportLab's standard
fonts, so text is normalised to the Latin-1 range (arrows, minus signs etc. become ASCII).
Staff-only (viewer and up, own organisation): it can contain staff names from the audit trail;
rider phone numbers only ever appear masked.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from thermaguard.contracts import Incident, IncidentEvent, RiskDecision
from thermaguard.engine.engine import ACTION_TEXT, ACTIONS

BRAND = colors.HexColor("#047857")
INK = colors.HexColor("#0f1f17")
MUTED = colors.HexColor("#5b6b63")
GRID = colors.HexColor("#e3e9e6")
STATE_COLOR = {
    "CRITICAL": colors.HexColor("#c42b2b"),
    "WATCH": colors.HexColor("#b7791f"),
    "SENSOR_FAULT": colors.HexColor("#5f6368"),
    "RECOVERING": colors.HexColor("#1e3a8a"),
    "NORMAL": colors.HexColor("#14532d"),
}
STATE_WORD = {
    "CRITICAL": "Critical",
    "WATCH": "Watch",
    "SENSOR_FAULT": "Sensor fault / Unknown",
    "RECOVERING": "Recovering",
    "NORMAL": "Normal",
}
EVENT_WORD = {
    "opened": "Opened",
    "escalated": "Escalated",
    "de_escalated": "De-escalated",
    "recovering": "Recovering",
    "closed": "Closed",
    "acknowledged": "Operator acknowledged",
    "sensor_fault": "Sensor fault",
    "rider_warned": "Rider warned",
    "rider_acknowledged": "Rider acknowledged",
    "rider_unresponsive": "Rider unresponsive",
    "rider_messaged": "Rider messaged (SMS/WhatsApp)",
}
SIGNAL_WORD = {
    "temperature_slope": "Fast temperature rise",
    "temperature_spread": "Cell temperature spread",
    "voltage_deviation": "Cell voltage deviation",
    "idle_heating": "Idle / post-charge heating",
    "high_absolute_temperature": "High absolute temperature",
    "bms_fault": "BMS hard fault",
    "data_quality": "Data quality",
}
SOURCE_WORD = {
    "claude": "AI-generated (Claude), advisory",
    "local_ai": "AI-generated (local model), advisory",
    "auto": "Auto-summary, no AI",
}
_ASCII = str.maketrans(
    {
        "→": "->",
        "←": "<-",
        "−": "-",
        "–": "-",
        "—": "-",
        "≥": ">=",
        "≤": "<=",
        "×": "x",
        "…": "...",
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "⚠": "!",
        "•": "*",
    }
)


def clean(text: object) -> str:
    """Latin-1-safe, XML-escaped text for ReportLab paragraphs."""
    s = str(text).translate(_ASCII)
    s = s.encode("latin-1", "replace").decode("latin-1")
    return escape(s)


def t(dt: datetime | None) -> str:
    return dt.astimezone(UTC).strftime("%d %b %Y, %H:%M:%S UTC") if dt else "-"


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    body = ParagraphStyle(
        "body", parent=base["BodyText"], fontName="Helvetica", fontSize=9, leading=12, textColor=INK
    )
    return {
        "title": ParagraphStyle(
            "title", parent=body, fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=BRAND
        ),
        "sub": ParagraphStyle("sub", parent=body, textColor=MUTED, fontSize=9),
        "h2": ParagraphStyle(
            "h2",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=15,
            spaceBefore=8,
            spaceAfter=4,
        ),
        "h3": ParagraphStyle(
            "h3", parent=body, fontName="Helvetica-Bold", fontSize=9, textColor=MUTED, spaceBefore=4
        ),
        "body": body,
        "line": ParagraphStyle(
            "line", parent=body, spaceBefore=0, spaceAfter=1.5, leftIndent=8, firstLineIndent=-8
        ),
        "small": ParagraphStyle("small", parent=body, fontSize=7.5, leading=10, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=body, fontSize=8, leading=10),
        "note": ParagraphStyle(
            "note",
            parent=body,
            fontSize=8,
            leading=11,
            textColor=INK,
            backColor=colors.HexColor("#f5f7f6"),
            borderColor=GRID,
            borderWidth=0.5,
            borderPadding=5,
        ),
    }


def _table(rows: list[list[object]], widths: list[float], header: bool = True) -> Table:
    tbl = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style += [
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
            ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
            ("LINEBELOW", (0, 0), (-1, 0), 0.8, MUTED),
        ]
    tbl.setStyle(TableStyle(style))
    return tbl


def build_incident_pdf(
    inc: Incident,
    events: list[IncidentEvent],
    decision: RiskDecision | None,
    briefing: dict | None,
    org_name: str,
    generated_by: str,
    now: datetime,
) -> bytes:
    st = _styles()
    P = lambda text, style="cell": Paragraph(clean(text), st[style])  # noqa: E731
    W = A4[0] - 36 * mm

    story: list = [
        Paragraph("ThermaGuard incident report", st["title"]),
        Paragraph(
            clean(
                f"{inc.incident_id} · vehicle {inc.vehicle_id} · {org_name} · generated {t(now)} by {generated_by}"
            ),
            st["sub"],
        ),
        Spacer(1, 6),
        Paragraph(
            "Advisory decision support only: not a certified thermal-runaway predictor. The vehicle's battery "
            "management system (BMS) keeps authority. Data is <b>synthetic</b> (simulator) and thresholds are "
            "<b>illustrative</b>, not validated safety limits.",
            st["note"],
        ),
        Spacer(1, 8),
    ]

    # ------------------------------------------------------------ summary
    peak_color = STATE_COLOR.get(inc.peak_state, INK).hexval()[2:]
    now_color = STATE_COLOR.get(inc.state, INK).hexval()[2:]
    at_peak = ACTION_TEXT.get(ACTIONS.get(inc.peak_state, inc.recommended_action), "")
    now_text = ACTION_TEXT.get(inc.recommended_action, inc.recommended_action)
    recommended = f"At peak ({STATE_WORD.get(inc.peak_state, inc.peak_state)}): {at_peak}"
    if now_text != at_peak:
        recommended += f". Now: {now_text}"
    summary = [
        ["Vehicle", P(inc.vehicle_id), "Opened", P(t(inc.opened_at))],
        [
            "Peak state",
            Paragraph(
                f'<font color="#{peak_color}"><b>{STATE_WORD.get(inc.peak_state, inc.peak_state)}</b></font>'
                f" · score {inc.peak_score}",
                st["cell"],
            ),
            "Status",
            P("Closed " + t(inc.closed_at) if inc.closed_at else "Open"),
        ],
        [
            "Current state",
            Paragraph(
                f'<font color="#{now_color}"><b>{STATE_WORD.get(inc.state, inc.state)}</b></font>'
                f" · score {inc.score}",
                st["cell"],
            ),
            "Localized to",
            P(inc.localization_group_id or "pack level (no single group)"),
        ],
        [
            "Confidence",
            P(f"{inc.confidence} · data quality {inc.data_quality}"),
            "Rider warning",
            P(inc.rider_status or "none"),
        ],
        [
            "Operator ack",
            P(
                f"{inc.acknowledged_by} at {t(inc.acknowledged_at)}"
                if inc.acknowledged_at
                else "not acknowledged"
            ),
            "Rider ack",
            P(t(inc.rider_acknowledged_at) if inc.rider_acknowledged_at else "-"),
        ],
        ["Recommended", P(recommended), "", ""],
    ]
    tbl = _table(summary, [26 * mm, W / 2 - 26 * mm, 26 * mm, W / 2 - 26 * mm], header=False)
    tbl.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 8),
                ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 8),
                ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
                ("TEXTCOLOR", (2, 0), (2, -1), MUTED),
                ("SPAN", (1, 5), (3, 5)),
            ]
        )
    )
    story += [Paragraph("Summary", st["h2"]), tbl]

    # ------------------------------------------------------------ evidence
    story.append(Paragraph("Why ThermaGuard raised it (rule evidence at the peak)", st["h2"]))
    if inc.evidence:
        rows: list[list[object]] = [["Rule", "Evidence", "Held", "Points", "Group"]]
        for e in sorted(inc.evidence, key=lambda e: -e.contribution):
            rows.append(
                [
                    P(SIGNAL_WORD.get(e.signal, e.signal)),
                    P(e.description),
                    P(f"{e.persisted_s:.0f} s" if e.persisted_s is not None else "-"),
                    P(f"+{e.contribution}"),
                    P(e.group_id or "-"),
                ]
            )
        rows.append([P("Total", "h3"), "", "", P(f"{sum(e.contribution for e in inc.evidence)}", "h3"), ""])
        story.append(_table(rows, [34 * mm, W - 34 * mm - 52 * mm, 16 * mm, 16 * mm, 20 * mm]))
        story.append(Paragraph(clean(f"Localization basis: {inc.localization_basis}"), st["small"]))
    else:
        story.append(
            Paragraph("No rule evidence recorded (data-quality or visibility incident).", st["body"])
        )

    # ------------------------------------------------------------ sensor snapshot
    f = decision.features if decision is not None and decision.vehicle_id == inc.vehicle_id else None
    if f is not None and f.group_temps_c:
        n = len(f.group_temps_c)
        fmt = lambda v, d=1: "-" if v is None else f"{v:.{d}f}"  # noqa: E731
        rows = [["", *[f"G{i + 1}" for i in range(n)]]]
        rows.append(["Temperature (C)", *[fmt(v) for v in f.group_temps_c]])
        if f.group_slopes_c_per_min:
            rows.append(["Slope (C/min)", *[fmt(v, 2) for v in f.group_slopes_c_per_min]])
        if f.voltage_residuals_v:
            rows.append(
                [
                    "Voltage vs peers (mV)",
                    *["-" if v is None else f"{v * 1000:.0f}" for v in f.voltage_residuals_v],
                ]
            )
        snap = _table(rows, [40 * mm, *[(W - 40 * mm) / n] * n])
        story += [
            Paragraph(
                clean(
                    f"Latest sensor snapshot ({t(f.computed_at)}, now {STATE_WORD.get(decision.risk_state, '')})"
                ),
                st["h2"],
            ),
            snap,
            Paragraph(
                clean(
                    f"Current {fmt(f.current_a)} A · SoC {fmt(f.soc_pct, 0)}% · ambient {fmt(f.ambient_temp_c)} C · "
                    f"{'charging' if f.charging else 'idle' if f.idle else 'riding'}"
                ),
                st["small"],
            ),
        ]

    # ------------------------------------------------------------ timeline
    rows = [["Time (UTC)", "Event", "State · score", "By / note"]]
    for ev in events:
        by = " · ".join(x for x in (ev.actor, ev.note) if x)
        state = f"{STATE_WORD.get(ev.state, ev.state)} · {ev.score}" if ev.state else "-"
        rows.append(
            [
                P(ev.at.astimezone(UTC).strftime("%H:%M:%S")),
                P(EVENT_WORD.get(ev.kind, ev.kind)),
                P(state),
                P(by or "-"),
            ]
        )
    story += [Paragraph("Audit timeline", st["h2"]), _table(rows, [22 * mm, 42 * mm, 34 * mm, W - 98 * mm])]

    # ------------------------------------------------------------ briefing
    block: list = [Paragraph("Incident briefing", st["h2"])]
    if briefing:
        block.append(
            Paragraph(
                clean(
                    f"{SOURCE_WORD.get(briefing['source'], briefing['source'])} · {briefing['model']} · "
                    f"{t(briefing['created_at'])} · requested by {briefing['created_by']}"
                ),
                st["small"],
            )
        )
        for line in briefing["text"].splitlines():
            s = line.strip()
            if not s:
                continue
            if s.rstrip(":").strip("#* ") in (
                "What happened",
                "Why ThermaGuard raised it",
                "Rider response",
                "Recommended next steps",
                "Confidence and limits",
            ):
                block.append(Paragraph(clean(s.rstrip(":").strip("#* ")), st["h3"]))
            else:
                block.append(Paragraph(clean(s), st["line"]))
    else:
        block.append(Paragraph("No briefing was generated for this incident.", st["body"]))
    story.append(KeepTogether(block[:3]) if len(block) > 3 else KeepTogether(block))
    story += block[3:]

    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(
            18 * mm, 10 * mm, clean(f"ThermaGuard · {inc.incident_id} · advisory · synthetic data")
        )
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"ThermaGuard incident report {inc.incident_id}",
        author="ThermaGuard",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
