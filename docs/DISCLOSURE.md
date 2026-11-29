# Configure 2026: disclosure

Rulebook v1.1: the backend and pipeline are built in the 48 h window (Sat 28 Nov 00:00 IST → Sun 29 Nov 23:59 IST). A pre-built frontend and AI tools are allowed **if disclosed**.

## 1. Pre-built frontend (reused, built before the event)

- `frontend/` was built **before** the event window. Its files were last modified on 24 Nov 2026. It was imported unchanged as this repository's **first commit** on 28 Nov 2026 (00:3x IST).
- Stack: React 19, TypeScript, Vite, Tailwind CSS 4, shadcn/ui-style components (Radix), TanStack Query/Table, Zustand, Recharts, MSW (offline demo only).
- It contains **no backend logic**: no risk scoring, no stream processing, no persistence. It calls the HTTP/WebSocket contract in `frontend/README.md` and hides features a backend doesn't provide.
- Changes made to it during the event (built in the window, listed with their commits):
  - 28 Nov: **pack-cell indicator** in the fleet table (`frontend/src/components/fleet/PackCells.tsx`, `frontend/src/lib/pack.ts`, a "Pack" column in `FleetTable.tsx`, tests in `pack.test.tsx`). It is a tiny battery with one cell per cell group, coloured from the risk engine's published state and localization: green when healthy, the alert colour on the affected group, grey when data is missing. Commit: see `git log -- frontend/src/lib/pack.ts`.
  - 28 Nov: **simulated rider app and rider status** (`docs/DECISIONS.md` D-18). New: `frontend/src/pages/RiderPage.tsx` (route `/rider/:vehicleId`), `frontend/src/components/RiderStatus.tsx`, `frontend/src/lib/rider.ts` with tests in `rider.test.ts`. Changed: rider types in `types/contracts.ts`, a `rider` slice in `stores/live.ts`, two calls in `api/endpoints.ts`, a "rider unresponsive" toast in `hooks/useLiveSocket.ts`, rider lines in `AlertsPanel.tsx` and `VehiclePage.tsx`, event labels in `IncidentTimeline.tsx`, and the route in `router.tsx`. Commit: see `git log -- frontend/src/pages/RiderPage.tsx`.
  - 28 Nov: **phone alerts via Web Push** (`docs/DECISIONS.md` D-19). New: `frontend/public/rider-sw.js` (service worker that shows the notifications), `frontend/src/lib/push.ts` (registration). Changed: an "Enable alerts" bar in `RiderPage.tsx`, three calls in `api/endpoints.ts`, a key-decoding test in `rider.test.ts`. Commit: see `git log -- frontend/public/rider-sw.js`.
  - 28 Nov: **rider accounts and WhatsApp outbox** (`docs/DECISIONS.md` D-20). New: `frontend/src/pages/MyVehiclesPage.tsx` (rider home, route `/my`), `frontend/src/pages/RidersPage.tsx` (staff Riders page, route `/riders`). Changed: rider types and the `rider` role in `types/contracts.ts`, role rank in `stores/auth.ts`, a `RequireStaff` guard in `routes/guards.tsx`, routes in `router.tsx`, a "Riders" nav item in `AppLayout.tsx`, rider API calls in `api/endpoints.ts`, polling for riders in `RiderPage.tsx`, an `enabled` option in `hooks/useLiveSocket.ts`, and the "Rider messaged" label in `lib/rider.ts` / `IncidentTimeline.tsx`. Commit: see `git log -- frontend/src/pages/RidersPage.tsx`.
  - 29 Nov: **Live pipeline page** (`docs/DECISIONS.md` D-22). New: `frontend/src/pages/PipelinePage.tsx` (route `/pipeline`). Changed: a nav item in `AppLayout.tsx`, the route in `router.tsx`, the `PipelineView` type and call in `api/endpoints.ts`, and a small flow animation in `index.css`. Commit: see `git log -- frontend/src/pages/PipelinePage.tsx`.
  - 29 Nov: **chart scale and simulation-panel fixes.** `TimeSeriesChart.tsx` gained a minimum y-range (`minSpan`, tested in `components.test.tsx`) so sensor noise on a healthy pack isn't stretched over the whole chart. `VehiclePage.tsx` uses it, and fixes the risk-score axis at 0–100 so the Watch and Critical lines are always visible. `ScenarioBar.tsx` retries after a backend restart instead of staying "unavailable". Commit: see `git log -- frontend/src/components/TimeSeriesChart.tsx`.
  - 29 Nov: **AI incident briefing card** (`docs/DECISIONS.md` D-23). New: `frontend/src/components/BriefingCard.tsx`. Changed: the card on `VehiclePage.tsx`, and two calls in `api/endpoints.ts`. Commit: see `git log -- frontend/src/components/BriefingCard.tsx`.
  - 29 Nov: **Fleet map** (`docs/DECISIONS.md` D-25). New: `frontend/src/pages/FleetMapPage.tsx` (route `/map`). New dependencies: `leaflet`, `react-leaflet`, `@types/leaflet`. Changed: `MapView` types and call in `api/endpoints.ts`, the route in `router.tsx`, a "Fleet map" nav item in `AppLayout.tsx`, and marker styles in `index.css`. Commit: see `git log -- frontend/src/pages/FleetMapPage.tsx`.
  - 29 Nov: **Demo viewer sign-in** (`docs/DECISIONS.md` D-26): an "Explore as demo viewer (read-only)" button in `LoginPage.tsx`, shown only when the server enables it, plus two calls in `api/endpoints.ts`; the hero's live label now reflects the stream mode.
  - 29 Nov: **Jury demo admin login** (`docs/DECISIONS.md` D-26): `LoginPage.tsx` shows the demo admin e-mail and password with a "Fill in the admin login" button when the server enables it; `demoAccess` in `api/endpoints.ts`; one test in `components/components.test.tsx`.
  - 29 Nov: **Fleet overview redesign and motion.** New: `components/fleet/FleetHero.tsx` (fleet status line, health ring by risk state, live counters), `components/fleet/VehicleCards.tsx` (per-vehicle cards: risk gauge, cell groups with temperatures, hottest-cell sparkline), `lib/useCountUp.ts`. Changed: `pages/FleetPage.tsx` (new layout; the table moved below), a per-vehicle temperature trail in `stores/live.ts`, a page fade on navigation in `AppLayout.tsx`, and motion styles in `index.css` (all disabled under prefers-reduced-motion). Risk states keep the reserved status colours; the dark hero backdrop is decorative only.
  - 29 Nov: **PDF report links** (`docs/DECISIONS.md` D-24): a "PDF report" button in `IncidentsPage.tsx`, a "Download PDF report" link in `VehiclePage.tsx`, and `incidentReportUrl` in `api/endpoints.ts`.

## 2. Built during the event window

- Everything outside `frontend/` (backend API, Condense pipeline, risk engine, persistence, data adapters) is written from scratch in this repository during the window. See the git history.
- Design ideas came from our own earlier prototype work (architecture notes and decision log); no backend source code was copied.

## 3. Recorded demo data

- `frontend/public/demo/playback.bin` is a **synthetic** 10-minute recording made before the event by our own earlier prototype simulator. It is used only by the clearly labelled offline playback mode (`/?demo=1`). It is **not** the output of this contest pipeline.
- All thresholds shown are **illustrative**, not validated safety limits.

## 4. AI tools

- **Claude Code (Anthropic, Claude Opus 5.5)** was used for code generation, tests and documentation, before the event (frontend) and during it (backend/pipeline). Team members ‹names› directed, reviewed and tested all of the work.
- No other teams' code or personal data was given to any AI tool. Event credentials are kept in a git-ignored `.env`.
- Incident: on 28 Nov 2026 (~00:35 IST) a Condense username and password were pasted into the AI chat (again at ~01:15 IST, and visible in a screenshot at ~12:20 IST). The assistant did not use or store them. Separately, commit `5c6c382` (pushed 12:14 IST) accidentally included the then-current Kafka username and password in `.env.example`; that password had already been rotated by the organisers when this was found (~13:25 IST), and the template was restored blank (see `docs/DECISIONS.md` D-13). The password was not changed.

## 4b. AI inside the product

- The **incident briefing** (D-23) summarises an incident in plain language for fleet managers. It uses Anthropic's Claude API (team's own key from `.env`) or, for free, a local open model through Ollama; otherwise a rule-based auto-summary with no AI. It is advisory, always labelled with its source ("AI-generated · Claude", "AI-generated · local model" or "Auto-summary · no AI"), and cannot change any risk state. Only synthetic battery data is sent to an AI, with no names, contact details or notes.

## 5. Safety framing

ThermaGuard is advisory decision support. It is not a certified thermal-runaway predictor, and it never bypasses or overrides the vehicle BMS. Mitigations shown are recommendations only.
