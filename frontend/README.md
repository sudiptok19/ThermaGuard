# ThermaGuard dashboard (frontend)

React 19 + Vite + TypeScript (strict) dashboard for ThermaGuard: an **advisory** thermal-safety monitoring layer for two-wheeler EV batteries. It is not a certified thermal-runaway predictor and never overrides the vehicle BMS. All demo data is **synthetic** and all thresholds are **illustrative**.

The frontend is self-contained. It talks to a backend only through the HTTP API and WebSocket described below, and it adapts to backends that implement only part of it.

## Run

```bash
npm install
npm run dev                                   # http://localhost:5173, proxies /api and /ws
THERMAGUARD_BACKEND=http://127.0.0.1:8011 npm run dev   # point the proxy at another backend
npm test                                      # Vitest
npm run lint && npm run build                 # oxlint + tsc + production build
```

## Offline demo playback (no backend)

Open **`/?demo=1`**. Turn it off again with `/?demo=0`. You can also build with `VITE_DEMO=1` to make a demo-only build.

- The dashboard replays a **recorded, synthetic** 10-minute timeline (`public/demo/playback.bin`, gzip JSON, 237 kB), shifted onto the current clock and looped.
- In that timeline, EV-002 develops a cell imbalance (Watch → Critical → acknowledged → Recovering → Normal), EV-003 heats up after charging, EV-005 loses sensor data (Sensor fault), and EV-004 rides hot but stays Normal.
- An amber banner on every page says it is offline playback. The identity is "Demo operator". Acknowledgements work, but only in memory.
- Requests are intercepted **in the page** (MSW `defineNetwork` + fetch/WebSocket interceptors, no Service Worker). Nothing is registered in the viewer's browser, and MSW and the recording download only in demo mode.
- A reload resumes where the tab was, because the start time is kept per tab.
- The recording is produced by `scripts/record_demo_fixture.py` in the rehearsal repository. It is not needed to run the dashboard.

## Backend contract the dashboard expects

The dev server proxies `/api/*` and `/ws/*` to `THERMAGUARD_BACKEND` (default `http://localhost:8000`), so cookies stay same-origin. Types are in `src/types/contracts.ts`.

### Capability discovery (graceful degradation)

On start the dashboard calls **`GET /api/capabilities`**. If that endpoint exists, it is trusted:

```json
{ "auth": true, "user_admin": true, "api_keys": true, "simulation": true,
  "incidents": true, "history": true, "config": true, "stream_mode": "condense" }
```

Missing keys default to `true`. Without the endpoint, the dashboard probes instead: 404 / 405 / 501 means absent, and 401 / 403 means present.

| Capability | Endpoints | If absent |
|---|---|---|
| `auth` | `GET /api/auth/me`, `POST /api/auth/login` / `logout` / `change-password` | No sign-in. A clearly labelled "Local operator" identity is used. |
| `incidents` | `GET /api/incidents?open=&vehicle_id=&limit=`, `GET /api/incidents/{id}`, `POST /api/incidents/{id}/ack` | Incidents page, timeline and Acknowledge are hidden. |
| `history` | `GET /api/vehicles/{id}/history?seconds=300` | Charts start empty and fill from the live stream. |
| `config` | `GET /api/config` (illustrative thresholds) | Charts have no reference lines. |
| `simulation` | `GET /api/scenarios`, `POST /api/scenarios/{vehicle_id}` | The fault-injection bar is hidden. |
| `user_admin` / `api_keys` | `/api/users`, `/api/api-keys` | Admin pages show "isn't available". |

If the backend is unreachable (network error or 5xx), the dashboard shows "Can't reach the ThermaGuard backend" with Retry and Open offline demo. It never silently drops sign-in.

### Required in every mode

**`WS /ws/fleet`**. On connect the backend sends a snapshot: one `vehicle_state` per vehicle, `incident_updated` per open incident, and `system_health`. After that it streams JSON messages:

```ts
{ type: 'vehicle_state', decision: RiskDecision, sent_at }
{ type: 'incident_opened' | 'incident_updated', incident, event | null, sent_at }
{ type: 'ack', incident, event, sent_at }
{ type: 'system_health', health, sent_at }   // about every 2 s
```

Close code `4401` means the session ended, and the UI signs out. With `auth`, the socket is authenticated by the session cookie (`tg_session`, HttpOnly) and writes carry the `X-CSRF-Token` header from `/api/auth/me`.

## Structure

`src/api` (HTTP client, endpoints) · `src/stores` (auth, capabilities, live stream) · `src/hooks/useLiveSocket.ts` · `src/pages` · `src/components` (`ui/` = shadcn-style primitives) · `src/mocks` (offline demo only) · `e2e/` (Playwright).
