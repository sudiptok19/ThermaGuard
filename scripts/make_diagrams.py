# ruff: noqa: E501  (drawing coordinates and diagram text read better unbroken)
"""Draw the ThermaGuard architecture diagram (vector PDF + PNG) into docs/diagrams/.

    uv run --with pypdfium2 python -m scripts.make_diagrams

ReportLab draws the PDF; pypdfium2 (optional, only for the PNG) renders it at 2x.
Coordinates below are top-left based (y grows downwards) on a 1600 x 1000 canvas.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "diagrams"
W, H = 1600, 1000

INK = HexColor("#0f1f17")
MUTED = HexColor("#5b6b63")
LINE = HexColor("#7d8d86")
CONDENSE_BG = HexColor("#eef7fd")
CONDENSE = HexColor("#0369a1")
TOPIC_BG = white
BACKEND_BG = HexColor("#ecfdf5")
BACKEND = HexColor("#047857")
EXT_BG = HexColor("#f5f5f4")
ALERT = HexColor("#c42b2b")


class D:
    def __init__(self, c: canvas.Canvas) -> None:
        self.c = c

    def y(self, top: float) -> float:
        return H - top

    def box(self, x, y, w, h, fill, stroke, r=12, dash=None, width=1.6):  # noqa: ANN001
        c = self.c
        c.saveState()
        c.setFillColor(fill)
        c.setStrokeColor(stroke)
        c.setLineWidth(width)
        if dash:
            c.setDash(*dash)
        c.roundRect(x, self.y(y + h), w, h, r, stroke=1, fill=1)
        c.restoreState()

    def text(self, x, y, s, size=13, color=INK, font="Helvetica", anchor="l"):  # noqa: ANN001
        c = self.c
        c.setFont(font, size)
        c.setFillColor(color)
        yy = self.y(y)
        if anchor == "c":
            c.drawCentredString(x, yy, s)
        elif anchor == "r":
            c.drawRightString(x, yy, s)
        else:
            c.drawString(x, yy, s)

    def lines(self, x, y, items, size=12, color=INK, gap=18, font="Helvetica"):  # noqa: ANN001
        for i, s in enumerate(items):
            self.text(x, y + i * gap, s, size=size, color=color, font=font)

    def arrow(self, pts, color=LINE, width=1.8, dash=None, label=None, label_at=None, label_color=MUTED):  # noqa: ANN001
        c = self.c
        c.saveState()
        c.setStrokeColor(color)
        c.setFillColor(color)
        c.setLineWidth(width)
        if dash:
            c.setDash(*dash)
        p = c.beginPath()
        p.moveTo(pts[0][0], self.y(pts[0][1]))
        for x, y in pts[1:]:
            p.lineTo(x, self.y(y))
        c.drawPath(p, stroke=1, fill=0)
        c.setDash()
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        dx, dy = x2 - x1, y2 - y1
        n = max((dx * dx + dy * dy) ** 0.5, 1)
        ux, uy = dx / n, dy / n
        size = 9
        bx, by = x2 - ux * size, y2 - uy * size
        p = c.beginPath()
        p.moveTo(x2, self.y(y2))
        p.lineTo(bx - uy * size * 0.55, self.y(by + ux * size * 0.55))
        p.lineTo(bx + uy * size * 0.55, self.y(by - ux * size * 0.55))
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        c.restoreState()
        if label:
            lx, ly = label_at
            self.text(lx, ly, label, size=10.5, color=label_color)

    def topic(self, x, y, w, name, note=None):  # noqa: ANN001
        self.box(x, y, w, 46, TOPIC_BG, CONDENSE, r=23, width=1.4)
        self.text(x + w / 2, y + 20, name, size=12, font="Courier-Bold", color=CONDENSE, anchor="c")
        if note:
            self.text(x + w / 2, y + 37, note, size=9.5, color=MUTED, anchor="c")


def architecture(path_pdf: Path) -> None:
    c = canvas.Canvas(str(path_pdf), pagesize=(W, H))
    c.setTitle("ThermaGuard system architecture")
    d = D(c)
    c.setFillColor(white)
    c.rect(0, 0, W, H, stroke=0, fill=1)

    # title
    d.text(40, 52, "ThermaGuard  ·  System architecture", size=28, font="Helvetica-Bold", color=BACKEND)
    d.text(
        40,
        80,
        "Explainable real-time thermal-safety monitoring for two-wheeler EV batteries. Stream processing runs on Condense.",
        size=14,
        color=MUTED,
    )

    # ---------------------------------------------------------------- data source
    d.box(40, 200, 255, 230, EXT_BG, LINE, dash=(6, 4))
    d.text(58, 228, "EV fleet simulator", size=16, font="Helvetica-Bold")
    d.lines(
        58,
        254,
        [
            "7 EVs moving around Kolkata",
            "4 cell groups per pack",
            "(per-group heat model)",
            "Faults: cell imbalance,",
            "post-charge heating,",
            "sensor dropout",
        ],
        size=12,
    )
    d.text(58, 372, "Synthetic data · outside Condense", size=11, color=MUTED)
    d.text(58, 390, "Swap for real vehicle telematics", size=11, color=MUTED)
    d.text(58, 408, "without changing anything else", size=11, color=MUTED)

    # ---------------------------------------------------------------- Condense region
    d.box(330, 110, 675, 790, CONDENSE_BG, CONDENSE, r=18, width=2.2)
    d.text(352, 140, "Condense  ·  managed Kafka + Pipelines", size=17, font="Helvetica-Bold", color=CONDENSE)
    d.text(352, 160, "SASL/SCRAM-SHA-512 · topics and consumer groups prefixed vortex_", size=11, color=MUTED)

    # input topics (left lane)
    d.topic(355, 250, 205, "telemetry_raw", "key = vehicle · 1 Hz")
    d.topic(355, 800, 205, "vehicle_positions", "key = vehicle · every 2 s")

    # transforms (middle lane)
    d.box(585, 185, 185, 300, CONDENSE, CONDENSE, r=12)
    d.text(677, 212, "Risk engine", size=16, font="Helvetica-Bold", color=white, anchor="c")
    d.text(677, 230, "Custom Transform", size=11, color=HexColor("#cfe8f7"), anchor="c")
    d.lines(
        598,
        262,
        [
            "60 s event-time features",
            "persistence-gated rules",
            "-> explainable score",
            "state machine with",
            "hysteresis (Normal, Watch,",
            "Critical, Recovering,",
            "Sensor fault)",
            "localizes the cell group",
            "restores state from Kafka",
            "after a restart",
        ],
        size=11,
        color=white,
        gap=17,
    )
    d.text(
        677, 476, "group vortex_risk_engine", size=10, color=HexColor("#cfe8f7"), anchor="c", font="Courier"
    )

    d.box(585, 560, 185, 175, CONDENSE, CONDENSE, r=12)
    d.text(677, 587, "Rider notifier", size=16, font="Helvetica-Bold", color=white, anchor="c")
    d.text(677, 605, "Custom Transform", size=11, color=HexColor("#cfe8f7"), anchor="c")
    d.lines(
        598,
        636,
        [
            "Critical -> warning",
            "(rider must confirm)",
            "Watch -> advisory",
            "Sensor fault, cleared",
        ],
        size=11,
        color=white,
        gap=17,
    )
    d.text(
        677,
        726,
        "group vortex_rider_notifier",
        size=10,
        color=HexColor("#cfe8f7"),
        anchor="c",
        font="Courier",
    )

    # output topics (right lane)
    d.topic(795, 190, 195, "telemetry_rejected", "invalid packets + reasons")
    d.topic(795, 262, 195, "system_health", "rates, lag, alert latency")
    d.topic(795, 400, 195, "risk_decisions", "state, score, evidence")
    d.topic(795, 650, 195, "rider_alerts", "advisory warnings")

    # why Kafka on Condense (fills the left lane between the input topics)
    d.box(352, 345, 212, 405, white, HexColor("#b9dcf0"), r=10, width=1.2)
    d.text(366, 372, "What Kafka on Condense", size=12.5, font="Helvetica-Bold", color=CONDENSE)
    d.text(366, 389, "gives ThermaGuard", size=12.5, font="Helvetica-Bold", color=CONDENSE)
    perks = [
        ("Ordered per vehicle", ["key = vehicle id keeps", "each pack's readings", "in order"]),
        ("Fan-out", ["backend and notifier read", "the same decisions in", "separate consumer groups"]),
        ("Durable memory", ["engine restores Critical", "state from the decisions", "topic after a restart"]),
        ("Nothing silently dropped", ["bad packets go to", "telemetry_rejected", "with the reason"]),
    ]
    yy = 418
    for head, body in perks:
        d.text(366, yy, head, size=11.5, font="Helvetica-Bold")
        d.lines(366, yy + 16, body, size=10.5, color=MUTED, gap=14)
        yy += 82

    # flows inside Condense
    d.arrow([(295, 273), (355, 273)])
    d.arrow([(168, 430), (168, 823), (355, 823)], label="positions", label_at=(176, 812))
    d.arrow([(560, 273), (585, 273)])
    d.arrow([(770, 213), (795, 213)])
    d.arrow([(770, 285), (795, 285)])
    d.arrow([(770, 423), (795, 423)])
    d.arrow([(860, 446), (860, 600), (770, 600)], label="reads decisions", label_at=(866, 545))
    d.arrow([(770, 673), (795, 673)])

    # ---------------------------------------------------------------- backend
    d.box(1040, 200, 300, 560, BACKEND_BG, BACKEND, r=14, width=2)
    d.text(1190, 230, "ThermaGuard backend", size=17, font="Helvetica-Bold", color=BACKEND, anchor="c")
    d.text(1190, 249, "FastAPI · outside Condense", size=11, color=MUTED, anchor="c")
    sections = [
        ("Incidents", ["one per vehicle episode,", "full audit trail (SQLite)"]),
        ("Rider delivery", ["push + SMS, 30 s reminder,", "60 s 'unresponsive' escalation"]),
        ("Access", ["sign-in, roles, riders,", "org scoping, API keys"]),
        ("Views", ["live fleet, Kolkata map,", "pipeline, PDF reports"]),
        ("Incident briefing", ["Claude -> local model ->", "auto-summary (advisory)"]),
    ]
    yy = 285
    for head, body in sections:
        d.text(1062, yy, head, size=12.5, font="Helvetica-Bold")
        d.lines(1062, yy + 18, body, size=11.5, color=INK, gap=16)
        yy += 80
    d.text(1190, 750, "group vortex_backend", size=10, color=MUTED, anchor="c", font="Courier")

    # consumers into the backend
    d.arrow([(990, 285), (1040, 285)])
    d.arrow([(990, 423), (1040, 423)])
    d.arrow([(990, 673), (1040, 673)])
    d.arrow([(560, 823), (1190, 823), (1190, 760)])

    # ---------------------------------------------------------------- outputs
    d.box(1385, 200, 190, 150, white, BACKEND, r=12, width=1.6)
    d.text(1480, 226, "Fleet dashboard", size=15, font="Helvetica-Bold", anchor="c")
    d.lines(
        1400,
        252,
        ["fleet, map, pipeline,", "incidents, riders,", "PDF reports", "live via WebSocket"],
        size=11.5,
        gap=17,
    )

    d.box(1385, 380, 190, 150, white, ALERT, r=12, width=1.6)
    d.text(1480, 406, "Rider", size=15, font="Helvetica-Bold", anchor="c", color=ALERT)
    d.lines(
        1400,
        432,
        ["phone notification", "over any app", "SMS (Twilio)", "rider app: 'I stopped'"],
        size=11.5,
        gap=17,
    )

    d.box(1385, 560, 190, 200, EXT_BG, LINE, r=12, dash=(6, 4))
    d.text(1480, 586, "External services", size=14, font="Helvetica-Bold", anchor="c")
    d.lines(
        1400,
        612,
        [
            "Twilio SMS API",
            "Browser push services",
            "(VAPID-signed)",
            "Claude API / local",
            "Ollama (briefing only)",
            "OpenStreetMap tiles",
        ],
        size=11.5,
        gap=17,
    )

    d.arrow([(1340, 275), (1385, 275)])
    d.arrow([(1340, 455), (1385, 455)], color=ALERT)
    d.arrow([(1480, 530), (1480, 380 + 150)], color=ALERT)
    d.arrow([(1340, 660), (1385, 660)])
    d.arrow(
        [(1385, 500), (1340, 500)],
        color=ALERT,
        dash=(4, 3),
        label="ack",
        label_at=(1350, 516),
        label_color=ALERT,
    )

    # ---------------------------------------------------------------- footer
    d.box(40, 920, 1535, 56, HexColor("#fafafa"), HexColor("#e3e9e6"), r=10, width=1)
    c.setFillColor(CONDENSE)
    c.roundRect(58, d.y(948 + 12), 26, 14, 4, stroke=0, fill=1)
    d.text(92, 948, "runs inside Condense", size=11.5)
    c.setStrokeColor(LINE)
    c.setDash(6, 4)
    c.roundRect(250, d.y(948 + 12), 26, 14, 4, stroke=1, fill=0)
    c.setDash()
    d.text(284, 948, "outside Condense", size=11.5)
    d.text(
        430,
        948,
        "Measured on Condense: 7 events/s · reading -> risk decision p50 ~185 ms, p95 ~374 ms · decision -> rider ~200 ms",
        size=11.5,
        color=INK,
    )
    d.text(
        430,
        966,
        "Synthetic data · illustrative thresholds · advisory only: never overrides the vehicle BMS or commands the vehicle",
        size=10.5,
        color=MUTED,
    )
    c.showPage()
    c.save()


def _page(path_pdf: Path, title: str, subtitle: str) -> tuple[canvas.Canvas, D]:
    c = canvas.Canvas(str(path_pdf), pagesize=(W, H))
    c.setTitle(f"ThermaGuard {title}")
    d = D(c)
    c.setFillColor(white)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    d.text(40, 52, f"ThermaGuard  ·  {title}", size=28, font="Helvetica-Bold", color=BACKEND)
    d.text(40, 80, subtitle, size=14, color=MUTED)
    return c, d


def _footer(d: D, text: str) -> None:
    d.box(40, 935, 1535, 42, HexColor("#fafafa"), HexColor("#e3e9e6"), r=10, width=1)
    d.text(58, 961, text, size=11.5, color=MUTED)


# ------------------------------------------------------------------------------- data flow


def data_flow(path_pdf: Path) -> None:
    c, d = _page(
        path_pdf,
        "Data flow and Kafka topics",
        "Who writes and who reads each vortex_ topic on Condense. Every topic is keyed by vehicle id, so each pack's events stay in order.",
    )
    cols = {"prod": (40, 250), "topic": (330, 290), "payload": (650, 380), "cons": (1080, 495)}
    for key, label in (
        ("prod", "Producer"),
        ("topic", "Topic (key · rate)"),
        ("payload", "What it carries"),
        ("cons", "Consumers (consumer group)"),
    ):
        d.text(cols[key][0], 140, label.upper(), size=11, font="Helvetica-Bold", color=MUTED)
    c.setStrokeColor(HexColor("#e3e9e6"))
    c.line(40, d.y(152), 1575, d.y(152))

    def node(x, y, w, h, title, sub, inside):  # noqa: ANN001
        if inside:
            d.box(x, y, w, h, CONDENSE, CONDENSE, r=10)
            d.text(x + 14, y + 26, title, size=13.5, font="Helvetica-Bold", color=white)
            d.text(x + 14, y + 45, sub, size=10.5, color=HexColor("#cfe8f7"), font="Courier")
        else:
            d.box(
                x,
                y,
                w,
                h,
                EXT_BG if title.startswith("EV") else BACKEND_BG,
                LINE if title.startswith("EV") else BACKEND,
                r=10,
                dash=(6, 4) if title.startswith("EV") else None,
            )
            d.text(x + 14, y + 26, title, size=13.5, font="Helvetica-Bold")
            d.text(x + 14, y + 45, sub, size=10.5, color=MUTED, font="Courier")

    rows = [
        (
            "EV fleet simulator",
            "laptop",
            False,
            "telemetry_raw",
            "key vehicle · 1 Hz",
            [
                "per-group temperatures and voltages,",
                "current, SoC, ambient, mode, sensor",
                "status (synthetic; null = not measured)",
            ],
            [("Risk engine", "vortex_risk_engine", True)],
        ),
        (
            "EV fleet simulator",
            "laptop",
            False,
            "vehicle_positions",
            "key vehicle · every 2 s",
            [
                "latitude, longitude, speed, heading,",
                "mode (riding / parked / charging)",
                "kept apart so the engine is unchanged",
            ],
            [("Backend", "vortex_backend", False)],
        ),
        (
            "Risk engine",
            "Condense transform",
            True,
            "risk_decisions",
            "key vehicle · per reading",
            [
                "state, score, confidence, evidence,",
                "localized cell group, recommended",
                "action, explanation, features",
            ],
            [("Backend", "vortex_backend", False), ("Rider notifier", "vortex_rider_notifier", True)],
        ),
        (
            "Risk engine",
            "Condense transform",
            True,
            "telemetry_rejected",
            "key vehicle · when invalid",
            [
                "the raw packet and the reasons it",
                "failed validation or plausibility",
                "(nothing is dropped silently)",
            ],
            [("Audit / debugging", "counted in system_health", False)],
        ),
        (
            "Risk engine",
            "Condense transform",
            True,
            "system_health",
            "key processor · every 2 s",
            [
                "events/s, accepted, rejected, late,",
                "duplicates, stale vehicles,",
                "stream lag, alert latency p50 / p95",
            ],
            [("Backend", "vortex_backend", False)],
        ),
        (
            "Rider notifier",
            "Condense transform",
            True,
            "rider_alerts",
            "key vehicle · on state change",
            [
                "level (critical / advisory / monitoring",
                "unavailable / cleared), safety steps,",
                "whether the rider must confirm",
            ],
            [("Backend", "vortex_backend", False)],
        ),
    ]
    y = 170
    for prod, prod_sub, prod_in, topic, rate, payload, consumers in rows:
        node(40, y, 250, 64, prod, prod_sub, prod_in)
        d.arrow([(290, y + 32), (330, y + 32)])
        d.topic(330, y + 9, 290, f"vortex_{topic}", rate)
        d.lines(650, y + 18, payload, size=11.5, gap=17)
        if len(consumers) == 1:
            name, group, inside = consumers[0]
            d.arrow([(1030, y + 32), (1080, y + 32)])
            node(1080, y, 300, 64, name, group, inside)
        else:  # fan-out: two consumer groups read the same topic independently
            c.setStrokeColor(LINE)
            c.setLineWidth(1.8)
            c.line(1030, d.y(y + 32), 1050, d.y(y + 32))
            c.line(1050, d.y(y - 8), 1050, d.y(y + 72))
            for j, (name, group, inside) in enumerate(consumers):
                by = y - 26 + j * 80
                d.arrow([(1050, by + 18 + 0), (1080, by + 18)])
                small_h = 36
                if inside:
                    d.box(1080, by, 300, small_h, CONDENSE, CONDENSE, r=8)
                    d.text(1094, by + 23, name, size=12.5, font="Helvetica-Bold", color=white)
                    d.text(
                        1370, by + 23, group, size=10, color=HexColor("#cfe8f7"), font="Courier", anchor="r"
                    )
                else:
                    d.box(1080, by, 300, small_h, BACKEND_BG, BACKEND, r=8)
                    d.text(1094, by + 23, name, size=12.5, font="Helvetica-Bold")
                    d.text(1370, by + 23, group, size=10, color=MUTED, font="Courier", anchor="r")
            d.text(1400, y + 38, "fan-out: each group", size=10.5, color=MUTED)
            d.text(1400, y + 54, "gets every decision", size=10.5, color=MUTED)
        y += 125
    _footer(
        d,
        "Each consumer group gets every message once. 2 partitions per topic, 30 min retention. On restart the risk engine also re-reads the "
        "tail of risk_decisions (no group) to restore each vehicle's last Watch / Critical state.",
    )
    c.showPage()
    c.save()


# ------------------------------------------------------------------------------- state machine


def state_machine(path_pdf: Path) -> None:
    c, d = _page(
        path_pdf,
        "Risk state machine",
        "Deterministic and explainable: persistence-gated rules add points, and the score moves the state with hysteresis. Thresholds are illustrative.",
    )
    colors = {
        "NORMAL": (HexColor("#dcfce7"), HexColor("#15803d")),
        "WATCH": (HexColor("#fef3c7"), HexColor("#b7791f")),
        "CRITICAL": (HexColor("#fde2e2"), HexColor("#c42b2b")),
        "RECOVERING": (HexColor("#eff6ff"), HexColor("#1e3a8a")),
        "SENSOR_FAULT": (HexColor("#eceff1"), HexColor("#5f6368")),
    }
    pos = {
        "NORMAL": (60, 400),
        "WATCH": (500, 190),
        "CRITICAL": (940, 400),
        "RECOVERING": (500, 610),
        "SENSOR_FAULT": (60, 760),
    }
    sub = {
        "NORMAL": "score below the bands",
        "WATCH": "inspect soon, ride gently",
        "CRITICAL": "stop safely, keep people away",
        "RECOVERING": "evidence cleared, still watched",
        "SENSOR_FAULT": "data missing: NOT safe",
    }
    label = {
        "NORMAL": "Normal",
        "WATCH": "Watch",
        "CRITICAL": "Critical",
        "RECOVERING": "Recovering",
        "SENSOR_FAULT": "Sensor fault / Unknown",
    }
    bw, bh = 250, 92
    for k, (x, y) in pos.items():
        bg, fg = colors[k]
        d.box(x, y, bw, bh, bg, fg, r=16, width=2.4)
        d.text(x + bw / 2, y + 40, label[k], size=19, font="Helvetica-Bold", color=fg, anchor="c")
        d.text(x + bw / 2, y + 64, sub[k], size=11.5, color=INK, anchor="c")

    red, amber, blue, green, grey = (
        colors[k][1] for k in ("CRITICAL", "WATCH", "RECOVERING", "NORMAL", "SENSOR_FAULT")
    )
    # Normal -> Watch, Watch -> Critical
    d.arrow([(250, 400), (500, 270)], color=amber, label="score >= 40 for 10 s", label_at=(270, 318))
    d.arrow([(750, 270), (1000, 400)], color=red, label="score >= 65 for 10 s", label_at=(850, 318))
    # Normal -> Critical directly
    d.arrow([(310, 446), (940, 446)], color=red, label="score >= 65 for 10 s (direct)", label_at=(330, 438))
    # Watch / Critical -> Recovering
    d.arrow([(605, 282), (605, 610)], color=blue, label="score <= 20", label_at=(527, 505), label_color=blue)
    d.text(527, 521, "for 60 s", size=10.5, color=blue)
    d.arrow(
        [(960, 492), (750, 625)],
        color=blue,
        label="score <= 20 for 60 s",
        label_at=(820, 476),
        label_color=blue,
    )
    # Recovering -> Watch / Critical / Normal
    d.arrow(
        [(665, 610), (665, 282)], color=amber, label="score >= 40", label_at=(675, 520), label_color=amber
    )
    d.text(675, 536, "for 10 s", size=10.5, color=amber)
    d.arrow(
        [(750, 660), (985, 492)],
        color=red,
        dash=(5, 3),
        label="score >= 65 for 10 s",
        label_at=(850, 660),
        label_color=red,
    )
    d.arrow(
        [(500, 660), (185, 492)], color=green, label="still <= 20 for", label_at=(360, 640), label_color=green
    )
    d.text(360, 656, "another 60 s", size=10.5, color=green)
    # Sensor fault
    d.arrow(
        [(150, 492), (150, 760)],
        color=grey,
        dash=(5, 3),
        label="data lost",
        label_at=(70, 560),
        label_color=grey,
    )
    d.text(70, 576, "(also from Watch", size=10.5, color=grey)
    d.text(70, 592, " or Recovering)", size=10.5, color=grey)
    d.arrow([(240, 760), (240, 492)], color=grey, label="data back:", label_at=(250, 690), label_color=grey)
    d.text(250, 706, "re-classified from", size=10.5, color=grey)
    d.text(250, 722, "the evidence", size=10.5, color=grey)

    # Critical guarantees
    d.box(1005, 515, 185, 92, white, red, r=10, width=1.2)
    d.lines(
        1016,
        536,
        [
            "Critical never drops",
            "to Watch or Sensor fault:",
            "missing data and fading",
            "evidence keep it Critical",
        ],
        size=10.8,
        color=red,
        gap=16,
    )

    # right panel: rules
    px = 1250
    d.box(px, 150, 325, 760, HexColor("#fafafa"), HexColor("#e3e9e6"), r=12, width=1)
    d.text(px + 18, 180, "Evidence -> points", size=15, font="Helvetica-Bold")
    d.text(px + 18, 198, "a rule counts only after it holds", size=11, color=MUTED)
    rules = [
        ("+25", "Fast temperature rise", "hottest >= 1.0 C/min for 20 s"),
        ("+20", "Cell temperature spread", ">= 6 C for 20 s (+10 if growing)"),
        ("+20", "Group voltage deviation", ">= 100 mV from peers for 30 s"),
        ("+40", "Idle / post-charge heating", ">= 0.5 C/min while parked, 60 s"),
        ("+15", "High absolute temperature", "hottest cell >= 55 C"),
        ("+40", "BMS fault flag", "reported by the vehicle"),
    ]
    yy = 232
    for pts, name, cond in rules:
        d.text(px + 18, yy, pts, size=14, font="Helvetica-Bold", color=CONDENSE)
        d.text(px + 64, yy, name, size=12, font="Helvetica-Bold")
        d.text(px + 64, yy + 17, cond, size=10.8, color=MUTED)
        yy += 50
    yy += 8
    d.text(px + 18, yy, "Score bands", size=15, font="Helvetica-Bold")
    for i, (txt, col) in enumerate(
        (("Watch: score >= 40", amber), ("Critical: score >= 65", red), ("Clear: score <= 20", blue))
    ):
        d.text(px + 18, yy + 24 + i * 20, txt, size=12, color=col, font="Helvetica-Bold")
    yy += 100
    d.text(px + 18, yy, "Data rules", size=15, font="Helvetica-Bold")
    d.lines(
        px + 18,
        yy + 22,
        [
            "60 s event-time window per vehicle",
            "fewer than 20 valid points, sensors",
            "down or no packet for 15 s",
            "-> Sensor fault / Unknown",
            "missing values stay null, never 0",
            "the cell group with the evidence is",
            "named (localization)",
        ],
        size=11,
        gap=16,
    )

    _footer(
        d,
        "Illustrative thresholds on synthetic data, not validated safety limits. Advisory only: the vehicle's BMS keeps authority.",
    )
    c.showPage()
    c.save()


# ------------------------------------------------------------------------------- alert flow


def alert_flow(path_pdf: Path) -> None:
    c, d = _page(
        path_pdf,
        "Alert and escalation flow",
        "What happens after a vehicle turns Critical: who is told, when, and how a missing response is escalated. Times are from the live demo.",
    )
    lanes = [
        ("Risk engine", "Condense transform", True),
        ("Rider notifier", "Condense transform", True),
        ("Backend", "incidents · delivery", False),
        ("Rider", "phone · rider app", False),
        ("Fleet operator", "dashboard", False),
    ]
    top, lh = 170, 138
    for i, (name, sub, inside) in enumerate(lanes):
        y = top + i * lh
        bg = CONDENSE_BG if inside else (HexColor("#fff5f5") if name == "Rider" else HexColor("#fafafa"))
        d.box(40, y, 1535, lh - 8, bg, HexColor("#e3e9e6"), r=10, width=1)
        d.text(
            58,
            y + 58,
            name,
            size=15,
            font="Helvetica-Bold",
            color=CONDENSE if inside else (ALERT if name == "Rider" else INK),
        )
        d.text(58, y + 78, sub, size=11, color=MUTED)
    cols = {"t0": 250, "t1": 520, "t2": 790, "t3": 1060, "t4": 1330}
    ticks = {
        "t0": "t = 0 · Critical",
        "t1": "+~0.2 s",
        "t2": "+30 s · no reply",
        "t3": "+60 s · no reply",
        "t4": "any time",
    }
    for k, x in cols.items():
        d.text(x + 112, 150, ticks[k], size=12.5, font="Helvetica-Bold", color=MUTED, anchor="c")

    def ev(col, lane, lines_, color=INK, border=LINE, fill=white):  # noqa: ANN001
        x, y = cols[col], top + lane * lh + 18
        d.box(x, y, 225, 96, fill, border, r=10, width=1.4)
        d.lines(x + 12, y + 24, lines_, size=11, color=color, gap=16)
        return x, y

    ev(
        "t0",
        0,
        ["Critical decision", "score >= 65 for 10 s,", "evidence + cell group", "-> risk_decisions"],
        color=white,
        border=CONDENSE,
        fill=CONDENSE,
    )
    ev(
        "t1",
        1,
        ["Critical warning", "(rider must confirm)", "-> rider_alerts"],
        color=white,
        border=CONDENSE,
        fill=CONDENSE,
    )
    ev("t0", 2, ["Incident escalated", "audit trail entry", "pushed to dashboards"])
    ev("t1", 2, ["Deliver to rider:", "phone push + SMS", "(Critical only),", "'rider warned' logged"])
    ev("t2", 2, ["No confirmation:", "one reminder", "(push + SMS)"])
    ev("t3", 2, ["Still none:", "'rider unresponsive'", "logged, operator told"])
    ev("t4", 2, ["'Rider acknowledged'", "logged, reminders", "stop (state unchanged)"])
    ev(
        "t1",
        3,
        ["Full-screen warning,", "notification over any", "app, SMS: 'when safe,", "pull over, move away'"],
        color=ALERT,
        border=ALERT,
    )
    ev("t2", 3, ["REMINDER push", "and REMINDER SMS"], color=ALERT, border=ALERT)
    ev("t4", 3, ["Taps 'I have stopped", "and moved away'", "(only once stopped)"], color=ALERT, border=ALERT)
    ev("t0", 4, ["Toast 'Critical: EV-002'", "map marker pulses red,", "incident card opens"])
    ev("t3", 4, ["Toast 'Rider", "unresponsive: contact", "the rider'"])
    ev("t4", 4, ["Operator acknowledges,", "briefing + PDF report", "(never clears the state)"])

    # arrows (lane centres: box mid at y = top + lane*lh + 66)
    def mid(lane):  # noqa: ANN001
        return top + lane * lh + 66

    d.arrow([(475, mid(0)), (520, mid(1) - 30)], color=CONDENSE)
    d.arrow([(362, top + 0 * lh + 114), (362, top + 2 * lh + 18)], color=CONDENSE)
    d.arrow([(632, top + 1 * lh + 114), (632, top + 2 * lh + 18)], color=CONDENSE)
    d.arrow([(632, top + 2 * lh + 114), (632, top + 3 * lh + 18)], color=ALERT)
    d.arrow([(902, top + 2 * lh + 114), (902, top + 3 * lh + 18)], color=ALERT)
    d.arrow([(745, mid(2)), (790, mid(2))])
    d.arrow([(1015, mid(2)), (1060, mid(2))])
    d.arrow([(1172, top + 2 * lh + 114), (1172, top + 4 * lh + 18)])
    d.arrow([(362, top + 2 * lh + 114), (362, top + 4 * lh + 18)])
    d.arrow([(1442, top + 3 * lh + 18), (1442, top + 2 * lh + 114)], color=ALERT, dash=(5, 3))

    _footer(
        d,
        "Watch -> quiet advisory (phone notification only, no SMS). Recovery -> Recovering -> Normal -> 'cleared' notice and the incident closes. "
        "No rider or number on file -> message recorded as simulated.",
    )
    c.showPage()
    c.save()


def to_png(pdf: Path, png: Path, scale: float = 2.0) -> bool:
    try:
        import pypdfium2 as pdfium
    except ImportError:
        print("pypdfium2 not installed: PDF only (run with `uv run --with pypdfium2 ...`)")
        return False
    doc = pdfium.PdfDocument(str(pdf))
    doc[0].render(scale=scale).to_pil().save(png)
    return True


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, draw in (
        ("architecture", architecture),
        ("data_flow", data_flow),
        ("state_machine", state_machine),
        ("alert_flow", alert_flow),
    ):
        pdf = OUT / f"{name}.pdf"
        draw(pdf)
        print(pdf)
        if to_png(pdf, OUT / f"{name}.png"):
            print(OUT / f"{name}.png")
