# Progress (contest window 28 Nov 00:00 → 29 Nov 23:59 IST)

| Phase | What | Status |
|---|---|---|
| 0 | Scaffold, contracts, Kafka connection check | ✅ 13 tests; Kafka check waits for `.env` |
| 1 | Simulator → `vortex_telemetry_raw` | ✅ 8 scenarios, control API; 25 tests total |
| 2 | Risk processor → `vortex_risk_decisions` | ✅ engine + service; 47 tests total. Imbalance ×1: Watch 96 s → Critical 238 s (G4); post-charge ×1: Watch 150 s → Critical 322 s (G3) |
| 3 | Backend storage, API, live feed | ⏳ |
| 4 | Sign-in and organisation scoping | ⏳ |
| 5 | End-to-end demo and docs | ⏳ |
