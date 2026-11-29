# ThermaGuard: Configure 2026

Explainable thermal-safety monitoring for two-wheeler EV batteries, streaming on **Condense (Kafka)**.
**Advisory only:** it is not a certified thermal-runaway predictor and never overrides the vehicle BMS.
All data is **synthetic** and all thresholds are **illustrative**.

## Try it live (for the jury)

**https://thermaguard-y0va.onrender.com**

1. Open the link. On Render's free plan the first visit can take about a minute to wake the service.
2. Sign in in one of two ways, both shown on the sign-in page:
   - **Full demo (admin):** the demo admin e-mail and password are shown on the sign-in page; type them in and click **Sign in**. This unlocks the simulation bar (inject a fault, e.g. EV-002 → Cell-group imbalance ×2 → Watch → Critical in about 2½ min) and the admin pages. Please don't change the demo password.
   - **Read-only:** click **"Explore as demo viewer (read-only)"**. No password needed.
3. Worth a look: **Fleet overview** (live risk per vehicle and cell group), **Fleet map** (Kolkata), **Live pipeline** (the Condense data flow, measured live), **Incidents** (audit trail, AI briefing, PDF report) and any vehicle's evidence.

The risk engine and rider notifier run as transforms **inside Condense**; the web app connects to Condense Kafka. All data is synthetic; the demo login is for this demo organisation only.

```
simulator ──► vortex_telemetry_raw ──► risk processor ──► vortex_risk_decisions ──► backend ──► dashboard
                                          ├─► vortex_telemetry_rejected      │              ▲   └──► rider app
                                          └─► vortex_system_health           ▼              │        (simulated)
                                                                      rider notifier ──► vortex_rider_alerts
```

- **Simulator** (`thermaguard/simulator`): per-cell-group heat model, 8 scenarios (cell imbalance, post-charge heating, sensor dropout, recovery …), fault intensity ×0.25–×3.
- **Risk processor**, deployed **inside Condense** as the Transform `thermaguard-risk-engine` (`Dockerfile`, see `docs/DECISIONS.md` D-17) (`thermaguard/processor`, pure engine in `thermaguard/engine`): event-time features, persistence-gated rules with points, hysteresis state machine (Normal / Watch / Critical / Sensor fault / Recovering), group localization, plain-language explanation and advisory action.
- **Rider notifier**, deployed **inside Condense** as its own Transform `thermaguard-rider-notifier` (`thermaguard/notifier`, same image with `SERVICE=notifier`): turns state changes into rider warnings. Critical → a full-screen warning the rider must acknowledge; Watch → a quiet advisory; plus "monitoring unavailable" and "cleared" notices (D-18).
- **Backend** (`thermaguard/backend`): FastAPI, incidents with audit trail, rider-warning delivery and "rider unresponsive" escalation after 60 s, sign-in, roles, organisation scoping, API keys, WebSocket live feed.
- **Dashboard** (`frontend/`): pre-built before the event and disclosed (`docs/DISCLOSURE.md`).

## Run

```bash
uv sync
cp .env.example .env              # then fill in your Condense credentials (never commit .env)
./scripts/run.sh condense         # pipeline on Condense Kafka
./scripts/run.sh local            # offline: same code on an in-memory bus
```

Open http://localhost:5173 and sign in with an account from `data/demo_credentials.md` (generated on first run, git-ignored).

In `condense` mode the risk engine runs **inside Condense** (Pipelines → Transform `thermaguard-risk-engine`); the launcher checks that it is connected (`kafka_check --engine`). Use `--local-engine` to run one on this machine instead.
The rider notifier is used from Condense when it is connected (`kafka_check --notifier`); otherwise the launcher starts one locally.

**Incident briefing:** an operator opens a vehicle with an incident and clicks **Generate briefing** for a plain-language summary with next steps. It is advisory and never changes the risk state. Sources, in order (the card shows which one wrote it):
1. **Claude** (Opus 5.5): set `ANTHROPIC_API_KEY` in `.env`. It needs API credit; each briefing costs a few cents.
2. **A free local AI:** install Ollama from ollama.com, run `ollama pull llama3.2` once, and keep the Ollama app running. Nothing leaves your machine.
3. **Auto-summary (no AI):** always available.

Only synthetic battery data is sent to any AI (no names or numbers), and AI text that fails a safety check is discarded.

**Fleet map (Kolkata):** **Fleet map** in the sidebar shows every vehicle moving live, coloured by battery risk (Critical markers pulse), plus illustrative charging stations. Click a vehicle for its state and a link to its page. Positions use their own topic, so create **`vortex_vehicle_positions`** in the Condense sandbox UI before running `run.sh condense`.

**Incident PDF report:** on the Incidents page, open an incident and click **PDF report**, or use **Download PDF report** on the vehicle page. The report has the summary, rule evidence, sensor snapshot, full audit timeline and the latest briefing, with the advisory and synthetic-data disclaimers.

**Live pipeline:** the **Live pipeline** page in the sidebar shows the real Condense flow with live rates on every topic. It also measures where each stream service runs, using Kafka's consumer groups: the risk engine and rider notifier show "Runs in Condense". Good for the demo video.

**Simulated rider app:** open http://localhost:5173/rider/EV-002 (signed in) next to the dashboard. When EV-002 turns Critical, the phone screen turns red with what to do; "I have stopped and moved away" acknowledges it. Without an acknowledgement for 60 s, the operator gets a "rider unresponsive" alert. Every step is on the incident timeline.

**Phone alerts (Web Push):** in the rider app, tap **Enable alerts** and allow notifications. Warnings then appear as system notifications on top of other apps (e.g. navigation), even with the page closed. On this laptop it works at once in Chrome (macOS: allow Chrome in System Settings → Notifications). **Brave** blocks web push by default: turn on `brave://settings/privacy` → "Use Google services for push messaging" and relaunch. To show it on an **Android phone** on the same Wi-Fi:
1. Start with `UI_HOST=0.0.0.0 ./scripts/run.sh condense`; it prints the phone address (`http://<laptop-ip>:5173/rider/EV-002`). Allow incoming connections if macOS asks.
2. On the phone, open `chrome://flags/#unsafely-treat-insecure-origin-as-secure`, enable it, enter `http://<laptop-ip>:5173`, and tap **Relaunch**. (Push only works on secure pages; this developer setting treats the laptop as secure for the demo. Turn it off afterwards.)
3. Open the phone address, sign in, tap **Enable alerts**, and allow. A "ThermaGuard alerts are on" notification confirms it.
4. Open a navigation app, then trigger EV-002 from the laptop (`demo_story` or the simulation bar). The Critical warning pops up over the navigation app. If it only appears in the notification shade, long-press it → settings → turn on **Pop on screen**.

**Riders and WhatsApp alerts:** staff open **Riders** in the sidebar to see who rides which vehicle. Admins add riders, set their WhatsApp number and assign vehicles. A rider signs in with their own account and sees only their vehicles (`/my`). Demo riders (`rider.ev001/2/3@vortex.example`, logins in `data/demo_credentials.md`) have no phone number. When an assigned vehicle turns **Critical**, the rider gets a WhatsApp message, plus one reminder after 30 s if not acknowledged. Every message is in the Riders page outbox and on the incident timeline. To send **SMS** instead (uses a Twilio phone number; delivery to Indian numbers may be filtered by carriers): put `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_SMS_FROM` (your Twilio number, `+1…`) in `.env`, restart, then set the rider's number and click **Test**. On a trial account the rider's number must be verified in Twilio (Phone Numbers → Verified Caller IDs). To send on WhatsApp (Twilio sandbox, free):
1. Create a Twilio account (free trial) at twilio.com and verify your phone.
2. In the Twilio Console: **Messaging → Try it out → Send a WhatsApp message**. Note the sandbox number (+1 415 523 8886) and your **join code**. From your phone's WhatsApp, send `join <code>` to that number.
3. Put **Account SID** and **Auth Token** (Console home) into `.env` as `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`. Never paste them anywhere else.
4. Restart `./scripts/run.sh condense`. The Riders page then says "WhatsApp alerts are on".
5. On **Riders**, edit the rider for EV-002, enter your WhatsApp number (+91…), save, and click **Test**. Then trigger EV-002.
The sandbox only allows free-form messages within 24 h of your last message to it; if nothing arrives, send the join code again.

**Deploying the rider notifier in Condense:** create the topic `vortex_rider_alerts` in the sandbox UI, publish a new version of the Transform from `main`, and deploy it a second time with the same `KAFKA_*` variables plus `SERVICE=notifier`. The running risk engine deployment needs no change (`SERVICE` defaults to `processor`).

### Recording the demo

```bash
./scripts/run.sh condense --fresh                 # clean incident list, new demo logins
uv run python -m scripts.demo_story --recover-after 300   # in a second terminal (~9 min)
```

`demo_story` resets the fleet, waits until every vehicle is Normal, then plays a timed story with live narration:
- EV-002 **cell-group imbalance** → Watch → Critical, localized to G4.
- EV-003 **post-charge heating** while parked → idle heating → Watch → Critical, localized to G3.
- EV-005 **sensor dropout** → Sensor fault / Unknown, never Normal.
- Optionally, **recovery** → Recovering → Normal. Critical holds until the evidence clears.

`--reset` only restores the healthy baselines.
Then use the simulation bar as admin, e.g. EV-002 → Cell-group imbalance ×2 → Watch → Critical (G4) in about 2½ min.

## Deploy (Render)

The dashboard, API and simulator run as one web service; the risk engine and rider notifier stay in Condense.
1. Push to GitHub. On **render.com** choose **New → Blueprint**, pick this repository, and Render reads `render.yaml`.
2. Fill in the secrets it asks for: `KAFKA_USERNAME`, `KAFKA_PASSWORD`, `DEMO_PASSWORD` (10+ characters, for the team's demo accounts). Twilio and Anthropic keys are optional.
3. Deploy. The app is at `https://<service>.onrender.com`. The login page offers **Explore as demo viewer (read-only)** for visitors.
4. **Run only one simulator:** stop `./scripts/run.sh condense` on your laptop while the cloud service runs.

The free plan sleeps when idle; the first visit takes about a minute to wake it.

## Develop

```bash
uv run pytest                                      # tests
uv run ruff check . && uv run ruff format --check .
uv run python -m scripts.kafka_check --roundtrip  # Condense connection check (non-secret output)
./scripts/local_kafka.sh start && eval "$(./scripts/local_kafka.sh env)" && ./scripts/run.sh condense
                                                   # same pipeline over a local Condense-like broker
```

Diagrams: `docs/diagrams/` (architecture, data flow and topics, risk state machine, alert and escalation flow; PNG + vector PDF, redraw with `uv run --with pypdfium2 python -m scripts.make_diagrams`).

Docs: `docs/DECISIONS.md` (why things are built this way) · `docs/PROGRESS.md` · `docs/DISCLOSURE.md` · `frontend/README.md` (API contract).

## License

MIT, see `LICENSE`. Third-party libraries keep their own licenses; map tiles © OpenStreetMap contributors (ODbL).
