#!/usr/bin/env bash
# One-command demo.
#   ./scripts/run.sh condense [--fresh] [--local-engine]
#       Condense Kafka (needs .env). The risk engine runs INSIDE Condense (Pipelines → Transform
#       "thermaguard-risk-engine"); --local-engine runs one on this machine instead.
#       The rider notifier (SIMULATED rider app) uses the Condense-hosted one when it is connected,
#       otherwise one is started on this machine.
#   ./scripts/run.sh local [--fresh]      offline: everything in one process, no Kafka
#   --fresh   archive the demo database (data/archive/) and start clean, with new demo logins
# Ports: BACKEND_PORT (default 8000), UI_PORT (5173), SIM_PORT (8100). Ctrl-C stops everything.
# UI_HOST=0.0.0.0 also serves the dashboard to phones on the same Wi-Fi (rider app demo);
# the default 127.0.0.1 keeps it on this machine only.
set -euo pipefail
cd "$(dirname "$0")/.."
MODE="condense"
FRESH=0
LOCAL_ENGINE=0
for arg in "$@"; do
  case "${arg}" in
    condense|local) MODE="${arg}" ;;
    --fresh) FRESH=1 ;;
    --local-engine) LOCAL_ENGINE=1 ;;
    *) echo "usage: $0 [condense|local] [--fresh] [--local-engine]" >&2; exit 2 ;;
  esac
done
BACKEND_PORT="${BACKEND_PORT:-8000}"
UI_PORT="${UI_PORT:-5173}"
UI_HOST="${UI_HOST:-127.0.0.1}"
SIM_PORT="${SIM_PORT:-8100}"
LOGS="data/logs"
mkdir -p "${LOGS}"
PIDS=()

say() { printf '\033[1;32m▸\033[0m %s\n' "$*"; }
killtree() {  # a process and all its descendants (npx → node, uv → python …)
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do killtree "${child}"; done
  kill "$1" 2>/dev/null || true
}
cleanup() {
  trap - EXIT INT TERM
  say "stopping…"
  for pid in "${PIDS[@]:-}"; do [ -n "${pid}" ] && killtree "${pid}"; done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

for port in "${BACKEND_PORT}" "${UI_PORT}" "${SIM_PORT}"; do
  if lsof -nP -iTCP:"${port}" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "port ${port} is in use; set BACKEND_PORT / UI_PORT / SIM_PORT to free ports" >&2
    exit 1
  fi
done

wait_http() {  # url name seconds
  for _ in $(seq 1 "$3"); do curl -sf "$1" >/dev/null 2>&1 && return 0; sleep 1; done
  echo "$2 did not start; see ${LOGS}/" >&2
  exit 1
}

[ -d frontend/node_modules ] || (cd frontend && npm ci --no-audit --no-fund >/dev/null)

if [ "${FRESH}" = 1 ]; then
  stamp="$(date +%Y%m%d-%H%M%S)"
  mkdir -p data/archive
  for f in data/thermaguard.db data/thermaguard.db-wal data/thermaguard.db-shm data/demo_credentials.md; do
    [ -e "${f}" ] && mv "${f}" "data/archive/$(basename "${f}").${stamp}"
  done
  say "fresh start: previous demo data archived in data/archive/ (new demo logins will be generated)"
fi

if [ "${MODE}" = "condense" ]; then
  say "checking the Condense Kafka connection…"
  uv run python -m scripts.kafka_check
  say "simulator → vortex_telemetry_raw (SYNTHETIC data)"
  uv run python -m thermaguard.simulator --vehicles 7 --control-port "${SIM_PORT}" >"${LOGS}/simulator.log" 2>&1 &
  PIDS+=($!)
  if [ "${LOCAL_ENGINE}" = 1 ]; then
    say "risk engine on this machine → vortex_risk_decisions (--local-engine)"
    uv run python -m thermaguard.processor >"${LOGS}/processor.log" 2>&1 &
    PIDS+=($!)
  else
    say "risk engine: hosted in Condense (Pipelines → thermaguard-risk-engine)"
    uv run python -m scripts.kafka_check --engine | tail -2 \
      || say "WARNING: no risk engine connected; decisions will not flow until it runs (or use --local-engine)"
  fi
  if uv run python -m scripts.kafka_check --notifier >/dev/null 2>&1; then
    say "rider notifier: hosted in Condense (vortex_risk_decisions → vortex_rider_alerts)"
  else
    say "rider notifier on this machine → vortex_rider_alerts (not deployed in Condense yet)"
    uv run python -m thermaguard.notifier >"${LOGS}/notifier.log" 2>&1 &
    PIDS+=($!)
  fi
  export SIM_CONTROL_URL="http://127.0.0.1:${SIM_PORT}"
elif [ "${MODE}" = "local" ]; then
  export STREAM_MODE=local
  say "local mode: simulator + processor + rider notifier run inside the backend (no Kafka)"
fi

say "backend on :${BACKEND_PORT}"
uv run uvicorn thermaguard.backend.main:app --host 127.0.0.1 --port "${BACKEND_PORT}" >"${LOGS}/backend.log" 2>&1 &
PIDS+=($!)
wait_http "http://127.0.0.1:${BACKEND_PORT}/api/healthz" backend 40

say "dashboard on :${UI_PORT}"
(cd frontend && THERMAGUARD_BACKEND="http://127.0.0.1:${BACKEND_PORT}" npx vite --host "${UI_HOST}" --port "${UI_PORT}" --strictPort) \
  >"${LOGS}/dashboard.log" 2>&1 &
PIDS+=($!)
wait_http "http://127.0.0.1:${UI_PORT}" dashboard 40

cat <<MSG

  ThermaGuard is running (${MODE} mode). Advisory prototype · synthetic data · illustrative thresholds.
    Dashboard   http://localhost:${UI_PORT}    (demo sign-in: data/demo_credentials.md)
    Rider app   http://localhost:${UI_PORT}/rider/EV-002   (SIMULATED)
    API docs    http://localhost:${BACKEND_PORT}/docs
    Logs        ${LOGS}/
  Press Ctrl-C to stop.
MSG
if [ "${UI_HOST}" != "127.0.0.1" ]; then
  lan="$(ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')"
  [ -n "${lan}" ] && echo "    Phone (same Wi-Fi): http://${lan}:${UI_PORT}/rider/EV-002   (see README: phone alerts)"
fi
wait
