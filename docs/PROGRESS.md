# Progress (contest window 28 Nov 00:00 → 29 Nov 23:59 IST)

| Phase | What | Status |
|---|---|---|
| 0 | Scaffold, contracts, Kafka connection check | ✅ 13 tests; Kafka check waits for `.env` |
| 1 | Simulator → `vortex_telemetry_raw` | ✅ 8 scenarios, control API; 25 tests total |
| 2 | Risk processor → `vortex_risk_decisions` | ✅ engine + service; 47 tests total. Imbalance ×1: Watch 96 s → Critical 238 s (G4); post-charge ×1: Watch 150 s → Critical 322 s (G3) |
| 3 | Backend storage, incidents, auth, API, live feed | ✅ 57 tests; verified live with the dashboard in local mode: EV-002 imbalance ×2 → Watch (G4, 45) → Critical (G4, 75), incident audit trail |
| 4 | Sign-in and organisation scoping | ✅ merged into phase 3 (every endpoint needs auth from day one) |
| 6 | Rider warnings (simulated rider app) | ✅ notifier service + backend delivery/ack/escalation + rider page; 71 Python / 58 frontend tests. Verified offline; on Condense it needs the `vortex_rider_alerts` topic and a second deployment (D-18) |
| 5 | End-to-end demo and docs | 🟡 **running live on Condense Kafka** (28 Nov 13:48 IST); **risk engine deployed inside Condense** (Transform v1.0.2, D-17); still to do: pitch video, submission |

## Log
- **28 Nov ~01:10–12:15 IST:** Condense broker rejects the Kafka login (`SaslAuthenticationFailed`, SCRAM-SHA-512) for both aiokafka and librdkafka, although the web console accepts the same credentials. Reported to the organisers.
- **28 Nov ~12:15 IST:** full pipeline verified over a local Condense-like Kafka (D-12): Watch → Critical on G4, rejects with reasons, lag ~31 ms, alert latency p50 31 ms.
- **28 Nov ~12:40 IST:** after the organisers reset the Kafka password, SCRAM login to Condense works. Creating topics from the client is not permitted (TOPIC_AUTHORIZATION_FAILED); topics were created in the sandbox UI, but produce/describe on all `vortex_` topics still fails with TOPIC_AUTHORIZATION_FAILED although the UI lists prefixed ALLOW ALL ACLs. Reported to the organisers (ACLs not applied to `User:vortex` on the broker).
- **28 Nov ~13:45 IST:** root cause of the "authorization" errors: the `vortex_` topics did not exist yet, and our ACLs have no CREATE, so Kafka's automatic topic creation was refused as TOPIC_AUTHORIZATION_FAILED. After the 4 topics were created in the sandbox UI, produce/consume works.
- **28 Nov 13:48 IST: full pipeline live on Condense Kafka.** Simulator, processor and backend all authenticate as `vortex` (SCRAM-SHA-512); 7 events/s through `vortex_telemetry_raw` → `vortex_risk_decisions`; stream lag ~70 ms. EV-002 cell imbalance ×2: Watch 08:20:30Z → Critical 08:21:47Z on G4 (score 75), visible in the dashboard; alert latency p50 70 ms / p95 77 ms; 0 rejected.
- **28 Nov ~14:00 IST:** risk processor packaged as a container (D-15), running against Condense Kafka; restart bug found and fixed (D-16), verified across a live restart.
- **28 Nov ~15:05 IST: risk engine running inside Condense** (Transform `thermaguard-risk-engine` v1.0.2). End-to-end through Condense: EV-002 Watch 09:35:56Z → Critical 09:37:08Z on G4; alert latency p50 185 ms / p95 374 ms; 7 events/s, 0 rejected (D-17).
- **28 Nov ~15:45 IST: demo polish.** `run.sh condense` now uses the Condense-hosted engine by default (checks its consumer group; `--local-engine` to run one locally), `--fresh` archives the demo DB, and `scripts/demo_story.py` plays a narrated, timed storyline. Verified through Condense: EV-002 Watch 71 s → Critical 99 s (G4), EV-005 Sensor fault 99 s, EV-003 Watch 152 s → Critical (G3), then all Recovering → Normal.
- **28 Nov ~19:30 IST: rider warnings (D-18).** New rider notifier service (`vortex_risk_decisions` → `vortex_rider_alerts`, same image, `SERVICE=notifier`), backend delivery with rider acknowledgement and "rider unresponsive" escalation after 60 s, and a simulated rider app page. Verified on an offline stack: EV-002 advisory at Watch → Critical warning with countdown → unresponsive after 60 s (operator toast) → rider acknowledged; all on the incident timeline. To do: create `vortex_rider_alerts` in the Condense sandbox UI and deploy the notifier as a second Condense app.
