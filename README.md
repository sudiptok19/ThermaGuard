# ThermaGuard: Configure 2026

Explainable thermal-safety monitoring for two-wheeler EV batteries, built on Condense (Kafka). Advisory only: it does not replace or override the vehicle BMS. Demo data is synthetic and thresholds are illustrative.

- `frontend/`: pre-built dashboard (disclosed, see `docs/DISCLOSURE.md`). Run it with `cd frontend && npm install && npm run dev`, or open `/?demo=1` for offline playback.
- Backend and Condense pipeline: built during the event (in progress). See `docs/DECISIONS.md`.

```bash
uv sync                                         # Python 3.12 deps
uv run pytest                                   # tests
uv run python -m scripts.kafka_check --roundtrip  # check the Condense connection (needs .env)
```

Secrets: copy `.env.example` to `.env` and fill it in locally. Never commit it.
