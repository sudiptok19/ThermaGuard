// Live fleet state (Zustand), fed by the WebSocket. Components subscribe to slices, so a
// vehicle update re-renders only what reads that vehicle (unlike a single Context value).
import { create } from 'zustand'
import type {
  HistoryPoint,
  Incident,
  IncidentEvent,
  RiderAlertView,
  RiskDecision,
  SystemHealth,
  WsMessage,
} from '@/types/contracts'

export const HISTORY_SECONDS = 300
export const TRAIL_POINTS = 60
const MAX_ALERTS = 80

export type SocketStatus = 'idle' | 'connecting' | 'open' | 'closed'

export interface AlertItem {
  id: string
  at: string
  incident: Incident
  event: IncidentEvent
}

export interface LiveState {
  socket: SocketStatus
  decisions: Record<string, RiskDecision>
  incidents: Record<string, Incident>
  alerts: AlertItem[]
  health: SystemHealth | null
  history: Record<string, HistoryPoint[]>
  /** Latest rider warning per vehicle (SIMULATED rider app). */
  rider: Record<string, RiderAlertView>
  /** Recent hottest-cell temperatures per vehicle (for the fleet cards' sparklines). */
  trail: Record<string, number[]>
  apply: (msg: WsMessage) => void
  setSocket: (s: SocketStatus) => void
  setHistory: (vehicleId: string, points: HistoryPoint[]) => void
  upsertIncident: (inc: Incident) => void
  upsertRider: (v: RiderAlertView) => void
  reset: () => void
}

export function pointFromDecision(d: RiskDecision): HistoryPoint | null {
  const f = d.features
  if (!f) return null
  return {
    t: f.computed_at,
    max_cell_temp_c: f.max_cell_temp_c,
    min_cell_temp_c: f.min_cell_temp_c,
    group_temps_c: f.group_temps_c,
    group_voltages_v: null,
    voltage_residuals_v: f.voltage_residuals_v,
    current_a: f.current_a,
    soc_pct: f.soc_pct,
    ambient_temp_c: f.ambient_temp_c,
    charging: f.charging,
    temp_slope_c_per_min: f.temp_slope_c_per_min,
    temp_spread_c: f.temp_spread_c,
    risk_score: d.risk_score,
    risk_state: d.risk_state,
  }
}

export function trimHistory(points: HistoryPoint[]): HistoryPoint[] {
  if (!points.length) return points
  const cutoff = Date.parse(points[points.length - 1].t) - HISTORY_SECONDS * 1000
  let i = 0
  while (i < points.length && Date.parse(points[i].t) < cutoff) i++
  return i ? points.slice(i) : points
}

/** Keep the newest alert per vehicle; an update to an older (superseded) alert is ignored. */
export function mergeRider(
  cur: Record<string, RiderAlertView>,
  v: RiderAlertView,
): Record<string, RiderAlertView> {
  const vid = v.alert.vehicle_id
  const prev = cur[vid]
  if (prev && prev.alert.alert_id !== v.alert.alert_id && prev.alert.created_at > v.alert.created_at) {
    return cur
  }
  if (v.superseded_at && (!prev || prev.alert.alert_id === v.alert.alert_id)) {
    const { [vid]: _drop, ...rest } = cur
    void _drop
    return rest
  }
  return { ...cur, [vid]: v }
}

const empty = {
  socket: 'idle' as SocketStatus,
  decisions: {},
  incidents: {},
  alerts: [],
  health: null,
  history: {},
  rider: {},
  trail: {},
}

export const useLive = create<LiveState>((set) => ({
  ...empty,
  setSocket: (socket) => set({ socket }),
  reset: () => set({ ...empty }),
  upsertIncident: (inc) =>
    set((s) => ({ incidents: { ...s.incidents, [inc.incident_id]: inc } })),
  upsertRider: (v) => set((s) => ({ rider: mergeRider(s.rider, v) })),
  setHistory: (vehicleId, points) =>
    set((s) => {
      const live = s.history[vehicleId] ?? []
      const lastRest = points.length ? points[points.length - 1].t : ''
      return {
        history: {
          ...s.history,
          [vehicleId]: trimHistory([...points, ...live.filter((p) => p.t > lastRest)]),
        },
      }
    }),
  apply: (msg) =>
    set((s) => {
      switch (msg.type) {
        case 'vehicle_state': {
          const d = msg.decision
          const pt = pointFromDecision(d)
          const prev = s.history[d.vehicle_id]
          const history =
            pt && prev && (!prev.length || pt.t > prev[prev.length - 1].t)
              ? { ...s.history, [d.vehicle_id]: trimHistory([...prev, pt]) }
              : s.history
          const t = d.features?.max_cell_temp_c
          const trail =
            t == null ? s.trail : { ...s.trail, [d.vehicle_id]: [...(s.trail[d.vehicle_id] ?? []), t].slice(-TRAIL_POINTS) }
          return { decisions: { ...s.decisions, [d.vehicle_id]: d }, history, trail }
        }
        case 'incident_opened':
        case 'incident_updated':
        case 'ack': {
          const incidents = { ...s.incidents, [msg.incident.incident_id]: msg.incident }
          const ev = msg.event
          const alerts = ev
            ? [
                { id: ev.event_id, at: ev.at, incident: msg.incident, event: ev },
                ...s.alerts.filter((a) => a.id !== ev.event_id),
              ].slice(0, MAX_ALERTS)
            : s.alerts
          return { incidents, alerts }
        }
        case 'system_health':
          return { health: msg.health }
        case 'rider_alert':
          return { rider: mergeRider(s.rider, msg.rider_alert) }
      }
    }),
}))
