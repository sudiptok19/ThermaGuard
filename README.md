# ThermaGuard: Configure 2026

Explainable thermal-safety monitoring for two-wheeler EV batteries, streaming on **Condense (Kafka)**.
**Advisory only:** it is not a certified thermal-runaway predictor and never overrides the vehicle BMS.
All data is **synthetic** and all thresholds are **illustrative**.

```
simulator ──► vortex_telemetry_raw ──► risk processor ──► vortex_risk_decisions ──► backend ──► dashboard
                                          ├─► vortex_telemetry_rejected  (invalid packets + reasons)
                                          └─► vortex_system_health       (rates, lag, alert latency)
```

- **Simulator** (`thermaguard/simulator`): per-cell-group heat model, 8 scenarios (cell imbalance, post-charge heating, sensor dropout, recovery …), fault intensity ×0.25–×3.
- **Risk processor**, deployed **inside Condense** as the Transform `thermaguard-risk-engine` (`Dockerfile`, see `docs/DECISIONS.md` D-17) (`thermaguard/processor`, pure engine in `thermaguard/engine`): event-time features, persistence-gated rules with points, hysteresis state machine (Normal / Watch / Critical / Sensor fault / Recovering), group localization, plain-language explanation and advisory action.
- **Backend** (`thermaguard/backend`): FastAPI, incidents with audit trail, sign-in, roles, organisation scoping, API keys, WebSocket live feed.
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

## Develop

```bash
uv run pytest                                      # tests
uv run ruff check . && uv run ruff format --check .
uv run python -m scripts.kafka_check --roundtrip  # Condense connection check (non-secret output)
./scripts/local_kafka.sh start && eval "$(./scripts/local_kafka.sh env)" && ./scripts/run.sh condense
                                                   # same pipeline over a local Condense-like broker
```

Docs: `docs/DECISIONS.md` (why things are built this way) · `docs/PROGRESS.md` · `docs/DISCLOSURE.md` · `frontend/README.md` (API contract).
