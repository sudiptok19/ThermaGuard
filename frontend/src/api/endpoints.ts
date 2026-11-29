// Typed API surface (mirrors backend/api/*). All calls are same-origin via the Vite proxy.
import { request } from './http'
import type {
  ApiKeyOut,
  CreatedApiKey,
  CreatedUser,
  HistoryPoint,
  Incident,
  IncidentDetail,
  CreatedRider,
  Me,
  MessagingStatus,
  MyVehicle,
  OutboundMessageOut,
  RiderAlertView,
  RiderOut,
  RiderInbox,
  Role,
  SystemHealth,
  UserOut,
  VehicleDetail,
  VehicleSummary,
} from '@/types/contracts'

export interface ScenarioInfo {
  key: string
  label: string
  description: string
  expected: string
}

export interface SimVehicle {
  vehicle_id: string
  scenario: string
  scenario_label: string
  scenario_elapsed_s: number
  paused: boolean
  intensity: number
  intensity_label: string
}

export interface EngineConfig {
  illustrative: boolean
  rules: {
    fast_temperature_rise: { slope_c_per_min: number }
    high_thermal_spread: { spread_c: number }
    voltage_outlier: { deviation_v: number }
    idle_heating: { slope_c_per_min: number }
    high_absolute_temperature: { warning_band_c: number }
  }
  score_bands: { watch: number; critical: number; clear: number }
}

export interface MapVehicle {
  vehicle_id: string
  lat: number
  lon: number
  speed_kmh: number
  heading_deg: number
  mode: 'riding' | 'parked' | 'charging'
  place: string | null
  age_s: number
  stale: boolean
  risk_state: import('@/types/contracts').RiskState
  risk_score: number
  group_id: string | null
  max_cell_temp_c: number | null
  open_incident_id: string | null
}

export interface MapView {
  city: { name: string; center: [number, number]; zoom: number }
  vehicles: MapVehicle[]
  stations: { station_id: string; name: string; area: string; lat: number; lon: number; chargers: number; illustrative: boolean }[]
  note: string
}

export interface ConsumerGroupView {
  group: string
  state: string
  members: number
  inside_condense: number
  outside: number
  hosts: string[]
}

export interface PipelineView {
  stream_mode: 'local' | 'condense'
  topics: { telemetry: string; rejected: string; decisions: string; health: string; rider_alerts: string }
  health: SystemHealth | null
  vehicles: number
  decisions: { per_s: number; total: number }
  rider_alerts: { per_s: number; total: number; last_at: string | null }
  consumers: Partial<Record<'risk_engine' | 'rider_notifier', ConsumerGroupView>>
  consumers_checked_at: string | null
  probe_error: string | null
  backend: { dashboards_connected: number; open_incidents: number }
  outputs: { push_sent: number; texts_sent: number; text_channel: 'sms' | 'whatsapp' | 'simulated' }
  at: string
}

export interface BriefingResponse {
  configured: boolean
  sources: string[]
  briefing: {
    text: string
    model: string
    source: 'claude' | 'local_ai' | 'auto'
    ai_generated: boolean
    created_at: string
    created_by: string
    note: string | null
  } | null
}

const enc = encodeURIComponent

export const api = {
  // auth
  me: () => request<Me>('/api/auth/me', { skipAuthRedirect: true }),
  login: (email: string, password: string) =>
    request<Me>('/api/auth/login', { json: { email, password }, skipAuthRedirect: true }),
  logout: () => request<void>('/api/auth/logout', { method: 'POST' }),
  /** Public read-only demo viewer (only when the server enables it). */
  demoLogin: () => request<Me>('/api/auth/demo-login', { method: 'POST', skipAuthRedirect: true }),
  demoLoginAvailable: () =>
    request<{ demo_login?: boolean }>('/api/capabilities', { skipAuthRedirect: true }).then((c) => c.demo_login === true),
  /** Demo admin login the team chose to show to the jury (null unless the deployment enables it). */
  demoAccess: () =>
    request<{ demo_login?: boolean; demo_admin?: { email: string; password: string } | null }>('/api/capabilities', {
      skipAuthRedirect: true,
    }).then((c) => ({ viewer: c.demo_login === true, admin: c.demo_admin ?? null })),
  changePassword: (current_password: string, new_password: string) =>
    request<void>('/api/auth/change-password', { json: { current_password, new_password } }),

  // fleet
  fleet: () => request<VehicleSummary[]>('/api/fleet'),
  vehicle: (id: string) => request<VehicleDetail>(`/api/vehicles/${enc(id)}`),
  history: (id: string, seconds = 300) =>
    request<HistoryPoint[]>(`/api/vehicles/${enc(id)}/history?seconds=${seconds}`),
  config: () => request<EngineConfig>('/api/config'),
  health: () => request<SystemHealth>('/api/health'),
  pipeline: () => request<PipelineView>('/api/pipeline'),
  fleetMap: () => request<MapView>('/api/map'),

  // incidents
  incidents: (p: { vehicle_id?: string; open?: boolean; limit?: number } = {}) => {
    const q = new URLSearchParams()
    if (p.vehicle_id) q.set('vehicle_id', p.vehicle_id)
    if (p.open !== undefined) q.set('open', String(p.open))
    q.set('limit', String(p.limit ?? 200))
    return request<Incident[]>(`/api/incidents?${q}`)
  },
  incident: (id: string) => request<IncidentDetail>(`/api/incidents/${enc(id)}`),
  /** PDF report download (same-origin link; the session cookie authenticates it). */
  incidentReportUrl: (id: string) => `/api/incidents/${enc(id)}/report.pdf`,
  incidentBriefing: (id: string) => request<BriefingResponse>(`/api/incidents/${enc(id)}/briefing`),
  generateBriefing: (id: string) =>
    request<BriefingResponse>(`/api/incidents/${enc(id)}/briefing`, { method: 'POST' }),
  acknowledge: (id: string, note?: string) =>
    request<Incident>(`/api/incidents/${enc(id)}/ack`, { json: { note: note || null } }),

  // rider app (SIMULATED)
  riderInbox: (vehicleId: string) => request<RiderInbox>(`/api/rider/${enc(vehicleId)}`),
  riderAck: (alertId: string) =>
    request<RiderAlertView>(`/api/rider/alerts/${enc(alertId)}/ack`, { method: 'POST' }),

  // riders
  myVehicles: () => request<MyVehicle[]>('/api/my/vehicles'),
  riders: () => request<RiderOut[]>('/api/riders'),
  createRider: (body: { email: string; display_name: string; phone: string | null; vehicle_ids: string[] }) =>
    request<CreatedRider>('/api/riders', { json: body }),
  updateRider: (
    id: string,
    body: { display_name?: string; phone?: string | null; vehicle_ids?: string[]; is_active?: boolean },
  ) => request<RiderOut>(`/api/riders/${enc(id)}`, { method: 'PATCH', json: body }),
  riderTestMessage: (id: string) =>
    request<OutboundMessageOut>(`/api/riders/${enc(id)}/test-message`, { method: 'POST' }),
  messages: (limit = 50) =>
    request<{ status: MessagingStatus; messages: OutboundMessageOut[] }>(`/api/messages?limit=${limit}`),

  // rider phone alerts (Web Push)
  pushConfig: (vehicleId?: string) =>
    request<{ enabled: boolean; public_key: string; registered_phones?: number }>(
      `/api/push/config${vehicleId ? `?vehicle_id=${enc(vehicleId)}` : ''}`,
    ),
  pushSubscribe: (vehicle_id: string, subscription: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
    request<{ subscription_id: string; vehicle_id: string }>('/api/push/subscriptions', {
      json: { vehicle_id, subscription },
    }),
  pushUnsubscribe: (endpoint: string) =>
    request<void>('/api/push/subscriptions', { method: 'DELETE', json: { endpoint } }),

  // simulation (admin)
  scenarios: () => request<ScenarioInfo[]>('/api/scenarios'),
  simVehicles: () => request<SimVehicle[]>('/api/scenarios/vehicles'),
  setScenario: (vid: string, scenario: string, intensity: number) =>
    request<unknown>(`/api/scenarios/${enc(vid)}`, { json: { scenario, intensity } }),
  pause: (vid: string) => request<unknown>(`/api/scenarios/${enc(vid)}/pause`, { method: 'POST' }),
  resume: (vid: string) =>
    request<unknown>(`/api/scenarios/${enc(vid)}/resume`, { method: 'POST' }),

  // administration (admin)
  users: () => request<UserOut[]>('/api/users'),
  createUser: (body: { email: string; display_name: string; role: Role }) =>
    request<CreatedUser>('/api/users', { json: body }),
  updateUser: (id: string, body: { role?: Role; is_active?: boolean; display_name?: string }) =>
    request<UserOut>(`/api/users/${enc(id)}`, { method: 'PATCH', json: body }),
  resetPassword: (id: string) =>
    request<{ temporary_password: string }>(`/api/users/${enc(id)}/reset-password`, { json: {} }),
  apiKeys: () => request<ApiKeyOut[]>('/api/api-keys'),
  createApiKey: (name: string) => request<CreatedApiKey>('/api/api-keys', { json: { name } }),
  revokeApiKey: (id: string) => request<void>(`/api/api-keys/${enc(id)}`, { method: 'DELETE' }),
}
