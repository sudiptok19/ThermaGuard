# Technical decisions (contest build)

Plain-language reasons for the choices that shape this build.

### D-01 · The pipeline is our own services on Condense's Kafka
The Condense workspace we were given (`kafka-sandbox.condense.io`) offers Kafka management only: topics, messaging, consumer groups. It has no connector or transform builder. So the stream processing runs as our own small services that read and write Kafka topics on that cluster:
simulator → `vortex_telemetry_raw` → risk processor → `vortex_risk_decisions` → backend → dashboard. Invalid packets go to `vortex_telemetry_rejected` with reasons, and pipeline metrics go to `vortex_system_health`.
Topic and consumer-group names start with `vortex_` because the cluster's ACLs only allow that prefix for our identity.

### D-02 · Connection: SASL_PLAINTEXT + SCRAM-SHA-512, via aiokafka
The broker (`20.219.168.118:9093`) has no TLS and only enables SCRAM-SHA-512. We checked this with a TLS probe and Kafka's unauthenticated SASL handshake, and the Condense UI confirms it. `aiokafka` supports SCRAM and suits the async FastAPI backend. Because the link is unencrypted, only synthetic data is sent.

### D-03 · Local fallback bus
`MemoryBus` has the same interface as `KafkaBus`. Tests and offline demos run without the cluster, and the dashboard reports which mode is active (`stream_mode`).

### D-04 · Run from the repo root (`uv run python -m …`)
macOS marks the editable-install `.pth` file in `~/Documents` as hidden, and Python 3.12 skips hidden `.pth` files. Rather than fight that, the project isn't installed as a package (`[tool.uv] package = false`): pytest uses `pythonpath = ["."]` and scripts run as modules.

### D-05 · Secrets
Credentials live only in `.env` (git-ignored). `KafkaSettings` hides username and password from its `repr`, and scripts print only non-secret results.

### D-06 · Simulator: a simple heat-balance model per cell group
Each of a pack's 4 cell groups gains heat from I²R and from an injected fault, loses it to ambient, and shares it with its neighbours. Fault scenarios add heat and a voltage sag to one group. This produces localizable signals: a rising slope, a growing spread, and a voltage outlier in that group. The physics is illustrative and the data is labelled synthetic. Faults build over about 90 s; `intensity` scales them (×0.25–×3, and above ×1 is labelled "exaggerated demo setting"). The control API binds to 127.0.0.1 and is reached only through the backend's admin endpoints.

### D-07 · Risk engine: points for persistent evidence, plus a state machine with hysteresis
Each rule adds points only after its condition has held continuously (event time) for its persistence period. One noisy reading never raises an alert. The rules are fast rise, spread (bonus if growing), voltage outlier vs the median of the other groups, idle heating, absolute warning band, and the BMS fault flag. Score bands are Watch ≥ 40, Critical ≥ 65 and clear ≤ 20, all illustrative.
- Entering Watch or Critical needs the score held for 10 s. Leaving needs a clear score for 60 s, then a 60 s Recovering hold before Normal.
- **Critical holds until the evidence clears.** Tests showed a Critical → Watch → Critical flap once a temperature slope levelled off while the spread and voltage outlier persisted. A safety alert shouldn't flap, so there is no Critical → Watch step.
- **Missing data is never Normal.** Start-up, too few valid points, temperature sensors not reporting, or no packets for 15 s all mean Sensor fault / Unknown. **Losing data never lowers a Critical state**: the last score is kept, and the explanation says visibility was lost.
- **Absolute temperature alone never reaches Watch** (15 points < 40). A warm but uniform pack on a hot day stays Normal.
- **Idle heating counts once:** it replaces the generic slope evidence, because both come from the same measurement. It scores 40 and reaches Watch on its own, since heating with no load is unexplained heat.
- Localization picks the group with the most evidence points, and only when per-group arrays exist.

### D-08 · The processor never drops data silently
Malformed packets (contract errors) and physically implausible ones (e.g. 500 °C, 9 V cells) go to `vortex_telemetry_rejected` with reasons. Duplicates (same sequence, not newer) and late packets (older than the last accepted) are counted, not scored. A sequence restart or a gap longer than the window resets that vehicle's window. Health goes to `vortex_system_health` every 2 s: events/s, totals, stale vehicles, stream lag and alert latency p50/p95, where alert latency runs from the packet's event time to a Watch/Critical decision.

### D-09 · Backend: stores and serves decisions, never re-scores
FastAPI consumes `vortex_risk_decisions` and `vortex_system_health` with consumer group `vortex_backend`. It keeps the latest state and about 20 min of chart history per vehicle in memory, and writes every decision (6 h retention) and every incident to SQL (SQLite by default, PostgreSQL via `DATABASE_URL`).
- **Incidents** open on entering Watch/Critical, or on dropping into Sensor fault from an evaluated state. Each transition appends an audit event. An incident closes only on Normal. Acknowledging records who, when and a note, but never changes the risk state.
- **Live feed** (`/ws/fleet`): alerts are queued in order and never coalesced, while vehicle updates are latest-wins per vehicle. A slow client misses chart frames, never alerts. A client whose alert queue overflows is disconnected rather than silently losing alerts.
- **Registered but never-seen vehicles** show as Unknown, never Normal.

### D-10 · Security and tenancy built in from the start
- **Passwords:** Argon2id. Login failures return one generic message, take the same time whether or not the account exists, and lock the account for 5 min after 5 failures.
- **Sessions:** the HttpOnly SameSite=Lax cookie `tg_session` is stored only as a SHA-256 digest, with an 8 h idle and 24 h absolute limit. Cookie writes need the per-session `X-CSRF-Token`.
- **Roles:** admin > operator > viewer. Acknowledging needs operator; users, API keys and simulation need admin.
- **API keys** `tgk_…` are read-only, stored as SHA-256 and revocable, and shown only once. The same applies to generated temporary passwords, which force a password change at first sign-in.
- **Tenancy:** a vehicle registry maps each vehicle to an organisation. Every query is scoped to the caller's organisation, and another organisation's resource answers 404. The WebSocket requires a session (close code 4401) and refuses cross-site origins (1008).
- **Demo data:** first-run seed creates two demo organisations. Their generated passwords go only to `data/demo_credentials.md` (git-ignored, mode 600) and are never printed or logged.

### D-11 · Local all-in-one mode
Without Kafka settings (or with `STREAM_MODE=local`), the backend runs the simulator and processor in-process on the in-memory bus. The same code paths run offline, and the dashboard reports `stream_mode: local`. With Condense, they run as separate processes over Kafka.

### D-12 · A local Condense-like broker for testing the Kafka path
`scripts/local_kafka.sh` runs the official `apache/kafka:3.9.0` image with the same listener setup as the Condense sandbox: SASL_PLAINTEXT, with SCRAM-SHA-512 as the only mechanism (checked with the same handshake probe), plus the four `vortex_` topics. It uses its own generated test user (`data/local_kafka.env`, git-ignored), never the Condense login, and points ThermaGuard at it through environment variables, which take priority over `.env`.
Result on 28 Nov: the connection check passed. Through three separate processes, an EV-002 imbalance ×2 went Watch → Critical (G4). Malformed packets landed on `vortex_telemetry_rejected` with reasons. Stream lag was about 31 ms and alert latency p50 31 ms / p95 34 ms at 7 events/s.
This also showed that the Condense login failure (`SaslAuthenticationFailed`) is a credentials problem, not a client problem: the same client authenticates fine against an identically configured broker, and a second client (librdkafka) gets the same rejection from Condense.

### D-13 · Credential leak in commit 5c6c382, and the guards against a repeat
On 28 Nov, commit `5c6c382` (pushed 12:14 IST, public repo) included `.env.example` with the Condense Kafka username and the then-current password filled in. The template had been edited locally, and the commit used `git add -A` without reviewing changes to tracked files. The organisers had already rotated the Kafka password before it was found at ~13:25. The template was restored blank in the next commit.
Guards: `tests/test_repo_hygiene.py` fails if `.env.example` has a username/password value or if any `.env*` / `data/` / credentials file is tracked. Commits now stage files by name and review `git diff --cached` first; `git add -A` is no longer used.

### D-14 · Topics are created in the Condense sandbox UI
Our Kafka identity has READ/WRITE/DESCRIBE on `vortex_` topics and ALL on `vortex_` groups, but no CREATE. So topics are created in the sandbox UI, and `kafka_check --create-topics` reports the refusal honestly. A write to a missing topic surfaces as `TOPIC_AUTHORIZATION_FAILED`, because Kafka attempts auto-creation. The UI created them with 2 partitions, replication 1 and 30 min retention, which is fine for a live stream: ordering is per vehicle key and history lives in the backend.


### D-15 · The risk processor ships as a container (for a Condense Application)
The `Dockerfile` builds only the processor: Python 3.12 slim, hash-pinned dependencies (`requirements.txt` exported from `uv.lock`), and a non-root user. It exposes 8080 with a small `/healthz` JSON status. Kafka settings come only from the platform's environment variables. `.dockerignore` keeps `.env`, `data/`, the frontend and tests out of the image. With `REQUIRE_KAFKA=1` set in the image, the container refuses to start without Kafka settings instead of silently running on the in-memory bus. Verified on 28 Nov: the container took over from the host processor on Condense Kafka at 7 events/s.

### D-16 · A restart never lowers an alert
That test showed that a fresh processor forgot EV-002's Critical state. During warm-up it rated the vehicle Normal and the backend closed the open incident. Deployments restart processes, so this is a safety bug.
Fix: on start-up the processor reads the tail of `vortex_risk_decisions` (read-only, no consumer group, about 2 s) and restores each vehicle's last Watch / Critical / Recovering state. While a restored vehicle re-collects data, its state and score are kept, with the explanation "processor restarted: re-evaluating …". After that, normal hysteresis continues from the restored state, so Critical still needs 60 s of clear evidence before Recovering. Verified on Condense: across a restart, EV-002 stayed Critical with its incident open.

### D-17 · The risk engine runs as a Condense Application (Transform)
The processor is published in Condense Core (`app.condense.io`, workspace Vortex) as the Transform `thermaguard-risk-engine`, built by Condense from this repo's `main` branch (`Dockerfile`), and deployed in Pipelines as "ThermaGuard risk engine v2" (v1.0.2, 1 replica, 200m CPU, 256 MiB).
- **Configuration** comes from the app's env variables: the six `KAFKA_*` settings, with the password entered at deploy time and never in Git or in a default value.
- **Lessons from the deployment:**
  - Condense's builder has no PyPI access, so dependencies are vendored (`wheels/`).
  - Env-variable definitions live in the editor workspace, which can restart and lose them, so re-check `CONFIGURED ENVs` and use Download/Upload JSON before publishing.
  - Publishing an existing name needs a new version.
  - A missing variable makes the image exit at once (`REQUIRE_KAFKA=1`), which shows as Error with empty logs.
- **Verified 28 Nov 09:35 UTC:** consumer group `vortex_risk_engine` Stable with one member from Condense's internal network (10.224.x.x). 7 events/s, 0 rejected. EV-002 imbalance ×2: Watch 09:35:56Z → Critical 09:37:08Z on G4. Alert latency p50 185 ms / p95 374 ms. The simulator, backend and dashboard run outside Condense and use only its Kafka topics.

### D-18 · Warning the rider (simulated rider app)
An alert that only reaches an operator's dashboard leaves out the person most at risk: the rider sitting on the battery. So a Critical decision now also warns the rider.
- **Who decides:** a separate **rider notifier** service (`thermaguard/notifier`) reads `vortex_risk_decisions` in its own consumer group (`vortex_rider_notifier`) and publishes to `vortex_rider_alerts`. It ships in the same image as the risk engine (`SERVICE=notifier`), so it can run as a second Condense Application. The policy is pure (time comes from the decision) and only reacts to state changes:
  - Critical → a full-screen warning that the rider must acknowledge.
  - Watch → a quiet advisory, no acknowledgement (avoids alarm fatigue).
  - Normal/Watch/Recovering → Sensor fault → "monitoring unavailable".
  - Back to Normal after an alert → "cleared", with "have it inspected before you ride again" after a Critical.
- **Wording follows the safety rules:** the rider is told to stop when safe, switch off, move away, keep others away, and call fleet support or emergency services (112). The text never asks anyone to open, touch or cool a battery (a test checks this). It changes with the situation (riding / parked / charging) and claims no certified prediction.
- **Delivery and escalation** happen in the backend: it stores each alert, pushes it to the rider app over the WebSocket, records the rider's acknowledgement on the incident's audit trail (`rider_warned`, `rider_acknowledged`), and, if a Critical warning is not acknowledged within 60 s (`RIDER_ACK_TIMEOUT_S`, illustrative), marks the rider **unresponsive** and alerts the operator. A late acknowledgement still counts. Neither the rider's nor the operator's acknowledgement changes the risk state.
- **What is simulated:** the rider app is a phone-sized page (`/rider/:vehicleId`) in the dashboard, labelled "Simulated rider app". Any signed-in member of the vehicle's organisation can act as the rider; API keys cannot. Real SMS or push delivery needs a third-party account and more credentials, so it is out of scope for the contest. The vehicle is never commanded and the BMS is never overridden.
- **Verified 28 Nov (offline stack):** EV-002 imbalance ×2 → advisory at Watch, Critical warning on the rider page with a 60 s countdown, "rider unresponsive" after 60 s with an operator toast, then the rider's acknowledgement. Every step appeared on the incident timeline.
- **Running inside Condense (28 Nov, ~19:55 IST):** published as its own Transform, `thermaguard-rider-notifier` v1.0.0 (same repo and `Dockerfile`, env `SERVICE=notifier`), and deployed in Pipelines as "ThermaGuard rider notifier" next to the risk engine. Consumer group `vortex_rider_notifier` Stable with one member from Condense's internal network (10.224.2.100). With **both** the engine and the notifier running in Condense, EV-002 imbalance ×2 gave: rider advisory at Watch (decision 14:31:03.213Z → delivered +188 ms), then the Critical warning (14:32:15.214Z → +215 ms), the "rider unresponsive" escalation 60 s later, all on the incident timeline. No notifier ran on the laptop.

### D-19 · Rider warnings reach the phone over other apps (Web Push)
A delivery rider keeps the navigation app (e.g. a ride-hailing app or Maps) on screen and should not switch apps or tap the phone while riding. So a warning that only shows inside our page is not enough: it has to appear **on top of** whatever is open.
- **Choice: Web Push** (the browser standard), not SMS. It shows a real system notification (heads-up banner, sound, vibration) even when the ThermaGuard page is closed. It needs **no third-party account**: each push is signed with our own VAPID key (RFC 8292), generated on first start into `data/vapid_private.pem` (git-ignored, mode 600), and delivered free by the browser vendor's push service. SMS was rejected for the contest: it needs a paid provider account, more credentials, and Indian DLT sender/template registration that takes days.
- **Flow:** the rider taps "Enable alerts" once in the rider app; the browser registers a service worker (`frontend/public/rider-sw.js`, scope `/rider/`) and a push subscription, which the backend stores per vehicle. When `vortex_rider_alerts` delivers a warning, the backend pushes it to every phone registered for that vehicle, on a worker thread so the live feed never waits.
  - Critical: high urgency, stays on screen until dismissed, strong vibration; body = the first two safety steps ("When it is safe, pull over …"). If not acknowledged, **one reminder after 30 s** (`RIDER_PUSH_REMINDER_S`, illustrative) replaces the same notification instead of stacking; the 60 s "rider unresponsive" escalation to the operator is unchanged.
  - Advisory / monitoring unavailable / cleared: normal urgency.
  - Tapping the notification opens the rider app; the rider acknowledges there **after stopping**. Nothing asks for input while riding.
- **Security:** registering needs a signed-in member of the vehicle's organisation (CSRF-checked; API keys refused; other organisations get 404). Push endpoints must be **https on a known browser push service** (Google FCM, Mozilla, Apple, Windows), so the backend can never be made to POST to arbitrary or internal hosts. The registration details are never returned or logged; registrations the push service reports as gone (404/410) are deleted. Only the user who registered a phone can remove it. The VAPID "sub" contact is a generic placeholder, not a personal address.
- **Limits:** push needs a secure page (https or `localhost`); for a phone on the same Wi-Fi the README describes a Chrome developer setting that treats the laptop address as secure for the demo. iPhones only allow Web Push for web apps added to the home screen, so the demo uses Android. In production the same `vortex_rider_alerts` stream would feed the OEM / fleet app's own push and the vehicle's instrument cluster.

### D-20 · Rider accounts and WhatsApp alerts (Twilio)
Riders get their own sign-in and their own page, and Critical warnings reach them as a WhatsApp message, on top of the phone notification.
- **Rider role, below viewer** (`RANK`: rider −1 < viewer 0). Every existing staff endpoint needs at least viewer, so riders are refused there without touching each route. Rider-reachable routes (`/api/my/vehicles`, the rider inbox and acknowledgement, phone-alert registration) use `require_member` plus a per-request check that the vehicle is **assigned to that rider**; any other vehicle answers 404, so a rider cannot even learn which vehicles exist. The live fleet WebSocket closes with 4403 for riders; their pages poll their own data every 3 s. API keys stay read-only.
- **Data:** `rider_profiles` (phone), `vehicle_assignments` (one rider per vehicle; reassigning moves it), `outbound_messages` (outbox). New tables only, so existing databases keep working. Riders are managed on a staff **Riders** page (admins edit; operators view). The users admin page and API no longer handle riders, because a rider needs a profile.
- **Personal data:** phone numbers are entered by an admin, shown only on the staff Riders page, masked (`+91 •••••• 1234`) in the outbox, the incident timeline and logs, and never returned to riders. Provider errors are scrubbed of digit runs before storing. **Demo riders have no number**: invented numbers could belong to real people. The presenter enters their own number in the UI.
- **Channel: Twilio WhatsApp** (the Messages API, `https://api.twilio.com/2010-04-01/Accounts/{SID}/Messages.json`, `To=whatsapp:+…`). We chose it over SMS because Indian SMS needs DLT sender and template registration (days). The sandbox needs no business approval: each recipient joins once by sending the sandbox's join code, and free-form messages are allowed within 24 h of the recipient's last message. Credentials only in `.env` (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, optional `TWILIO_WHATSAPP_FROM`). Without them every message is recorded as **simulated** and nothing is sent.
- **What is sent:** **Critical only** (the warning, then one reminder after 30 s if not acknowledged). Watch stays in-app and on the phone notification to avoid alarm fatigue. The text is the rider warning's own safety steps ("when it is safe, pull over …; do not open, touch or try to cool the battery; 112"), says "only once you have stopped: confirm in the app", and is labelled as a demo with synthetic data. Every message lands in the outbox and as a `rider_messaged` event on the incident timeline. Sending runs on a worker thread, so the live feed never waits for Twilio.
- **Verified 28 Nov (Condense stack):** demo rider for EV-002 signs in and sees only EV-002 (fleet API 403, other vehicles 404, `/fleet` redirects to `/my`); EV-002 imbalance ×2 turned the rider's card Critical (G4) and produced the WhatsApp text in the outbox (simulated: no number yet) and a "Rider messaged" timeline event. Real delivery needs the presenter's Twilio sandbox keys.

### D-21 · Plain SMS as a second Twilio channel
Joining the WhatsApp sandbox failed for our Twilio account, while the same account had earlier delivered SMS to Indian numbers from its US number. So the messaging service can also send **plain SMS** through the same Twilio Messages API (`From` = the Twilio number, `To` = the rider's number). Setting `TWILIO_SMS_FROM` in `.env` selects SMS; without it WhatsApp is used; without credentials everything stays simulated. An invalid `TWILIO_SMS_FROM` falls back to WhatsApp instead of guessing.
- **SMS text is short and plain** (GSM-7, no emoji, at most 2 segments, about 300 characters): vehicle, "battery overheating risk", the main action for the situation (pull over and move away / do not ride / move away from the charger), "do not open, touch or cool the battery", "Smoke/fire: call 112", "confirm in the rider app once stopped", "(Demo, synthetic data)". WhatsApp keeps the longer step-by-step text.
- **Delivery to Indian numbers is not guaranteed:** carriers may filter international SMS without DLT registration (our own Twilio log shows both delivered and failed messages). The outbox records the provider's status and error for every message (numbers masked), so a blocked SMS is visible, not silent. Trial accounts can only text verified numbers and prefix the text with a trial notice.
- **Verified 28 Nov 23:34–23:37 IST (Condense stack, real SMS):** a test SMS reached the presenter's verified Indian mobile. Then EV-002 imbalance ×2 went Normal → Watch (23:35:24) → Critical (23:36:41). The alert SMS was accepted by Twilio in the same second the Critical decision arrived, and the REMINDER followed 32 s later because nobody acknowledged. Both were recorded in the outbox (number masked) and on the incident timeline. Setup pitfall seen: putting your own mobile in `TWILIO_SMS_FROM` gives Twilio error 21266 ("To and From cannot be the same"); the sender must be the Twilio number.

### D-22 · A live Pipeline page that shows the Condense data flow
Judges and operators should see that the stream processing really runs on Condense, not just read it. The **Live pipeline** page (`/pipeline`, any staff role) draws the real flow in two lanes: telemetry → risk decision (simulator → `vortex_telemetry_raw` → risk engine → `vortex_risk_decisions` → backend → dashboard), and risk decision → rider warning (rider notifier → `vortex_rider_alerts` → backend → Web Push / SMS). It refreshes every 2 s from `GET /api/pipeline`.
- **Rates and totals:** telemetry rate, rejected packets, alert latency and stream lag come from the risk engine's own `vortex_system_health` messages. Decisions/s and rider alerts are counted by the backend as it consumes them. Push and text counts are per organisation.
- **"Runs in Condense" is measured, not asserted:** every 10 s the backend asks Kafka's admin API for the members of `vortex_risk_engine` and `vortex_rider_notifier`. A member on a private 10.x address runs inside the Condense cluster network, so the box shows "Runs in Condense · 1 replica · Stable". A consumer elsewhere shows "outside Condense", and its address (e.g. a laptop's public IP) is never sent to the browser. If nothing is connected, the box turns red ("not connected"). In offline mode the boxes say "in-process".
- Flowing dots on a topic arrow only animate while data moves, and stay still under `prefers-reduced-motion`. Below `xl` width the lanes stack vertically.
- **Verified 29 Nov (Condense stack):** both transforms shown Stable inside Condense (10.224.4.175 and 10.224.2.100); 7.0 events/s in and 7.0 decisions/s out; SMS count matches the outbox.
