# CLAUDE.md: working agreement for AI assistants (Configure 2026 contest repo)

ThermaGuard: explainable thermal-safety monitoring for two-wheeler EV batteries.
Pipeline on Condense's Kafka cluster: simulator → `vortex_telemetry_raw` → risk processor →
`vortex_risk_decisions` → FastAPI backend → pre-built React dashboard (`frontend/`, disclosed).

## Contest rules (Configure 2026, rulebook v1.1)
- Everything outside `frontend/` is written **during** the window (28 Nov 00:00 → 29 Nov 23:59 IST). Never copy code from the pre-event rehearsal repository.
- **Credentials only in `.env`** (git-ignored). Never read, print, log, commit or paste them. Code reads env vars; scripts print only non-secret results.
- Kafka ACLs: topics and consumer groups must start with `vortex_`.
- Commits go out under the team member's own name. **No AI co-author trailers.** AI use is declared in `docs/DISCLOSURE.md`.
- Keep `docs/DISCLOSURE.md` accurate; record any change to `frontend/` there.

## Safety framing (non-negotiable)
- Advisory decision support only: never a certified thermal-runaway predictor; never bypasses or overrides the BMS.
- All mitigations are "recommended" or "simulated". Never encourage anyone to approach, open or cool a compromised battery.
- Data is **synthetic** and thresholds are **illustrative**; label them so in code, config, UI and docs.
- Missing or stale data is never Normal. Never zero-fill; use `null` + a quality flag.
- Localize to a cell group only when per-group data exists.
- The Kafka listener is unencrypted (SASL_PLAINTEXT): send only synthetic data, never personal data.

## Code conventions
- Python 3.12 via `uv` (`uv run …`); never the system python.
- `thermaguard/engine/` is **pure**: no I/O, no clock; time comes from packet timestamps; thresholds from `config/thresholds.yaml`.
- Contracts in `thermaguard/contracts.py` mirror `frontend/src/types/contracts.ts`. Change both together.
- The backend stores and serves decisions; it never re-implements scoring.
- Every API endpoint has an auth dependency and is scoped to the caller's organisation (another org's resource → 404). Passwords → Argon2id; tokens/keys → SHA-256 digest. Cookie writes need the CSRF header.
- Build one phase at a time; tests must pass before moving on. `uv run pytest`, `uv run ruff check .`.
