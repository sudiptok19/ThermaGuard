// TypeScript mirror of the Python contracts in /contracts (schema v1.0).
// Keep in sync by hand: change a Python contract => change this file in the same commit.

export type RiskState = 'NORMAL' | 'WATCH' | 'CRITICAL' | 'SENSOR_FAULT' | 'RECOVERING'
export type Confidence = 'high' | 'medium' | 'low'
export type DataQuality = 'good' | 'degraded' | 'poor'
export type OperatingMode = 'riding' | 'parked' | 'charging'
export type SensorStatus = 'ok' | 'degraded' | 'fault'

export type EvidenceSignal =
  | 'temperature_slope'
  | 'temperature_spread'
  | 'voltage_deviation'
  | 'idle_heating'
  | 'high_absolute_temperature'
  | 'bms_fault'
  | 'data_quality'

export type RecommendedAction =
  | 'CONTINUE_MONITORING'
  | 'INSPECT_AND_OPERATE_CONSERVATIVELY'
  | 'URGENT_SAFE_STOP_AND_INSPECT'
  | 'REQUEST_STOP_CHARGING_SIMULATED'
  | 'INSPECT_SENSORS_VISIBILITY_LOST'
  | 'MONITOR_RECOVERY'

/** ISO-8601 UTC timestamp string. */
export type UtcString = string

export interface TelemetryPacket {
  schema_version: '1.0'
  vehicle_id: string
  pack_id: string
  timestamp: UtcString
  sequence: number
  max_cell_temp_c: number | null
  min_cell_temp_c: number | null
  cell_voltage_delta_v: number | null
  current_a: number
  soc_pct: number
  ambient_temp_c: number
  cell_temps_c?: (number | null)[] | null
  cell_voltages_v?: (number | null)[] | null
  pack_voltage_v: number
  charging: boolean
  operating_mode: OperatingMode
  sensor_status: SensorStatus
  bms_fault?: boolean
  synthetic?: boolean
}

export interface FeatureSet {
  vehicle_id: string
  computed_at: UtcString
  window_s: number
  valid_points: number
  coverage: number
  max_cell_temp_c: number | null
  min_cell_temp_c: number | null
  temp_slope_c_per_min: number | null
  temp_spread_c: number | null
  spread_slope_c_per_min: number | null
  voltage_spread_v: number | null
  max_voltage_residual_v: number | null
  voltage_outlier_group: string | null
  hottest_group: string | null
  hottest_group_slope_c_per_min: number | null
  ambient_adjusted_rise_c: number | null
  idle: boolean | null
  idle_duration_s: number | null
  idle_slope_c_per_min: number | null
  group_temps_c: (number | null)[] | null
  group_slopes_c_per_min: (number | null)[] | null
  voltage_residuals_v: (number | null)[] | null
  gap_packets: number
  current_a: number | null
  ambient_temp_c: number | null
  soc_pct: number | null
  charging: boolean | null
  data_quality: DataQuality
  quality_flags: string[]
}

export interface Evidence {
  signal: EvidenceSignal
  value: number | null
  unit: string
  threshold: number | null
  window_s: number | null
  persisted_s: number | null
  contribution: number
  group_id: string | null
  description: string
}

export interface Localization {
  group_id: string | null
  basis: string
}

export interface RiskDecision {
  vehicle_id: string
  risk_state: RiskState
  previous_state: RiskState | null
  state_changed: boolean
  risk_score: number
  confidence: Confidence
  data_quality: DataQuality
  evidence: Evidence[]
  localization: Localization
  recommended_action: RecommendedAction
  explanation: string
  features: FeatureSet | null
  source_sequence: number | null
  event_timestamp: UtcString | null
  created_at: UtcString
  synthetic: boolean
}

export type IncidentEventKind =
  | 'opened'
  | 'escalated'
  | 'de_escalated'
  | 'recovering'
  | 'closed'
  | 'acknowledged'
  | 'sensor_fault'
  | 'rider_warned'
  | 'rider_acknowledged'
  | 'rider_unresponsive'
  | 'rider_messaged'

export type RiderStatus = 'warned' | 'acknowledged' | 'unresponsive'
export type RiderAlertLevel = 'critical' | 'advisory' | 'monitoring_unavailable' | 'cleared'

export interface Incident {
  incident_id: string
  vehicle_id: string
  opened_at: UtcString
  last_updated_at: UtcString
  state: RiskState
  peak_state: RiskState
  score: number
  peak_score: number
  confidence: Confidence
  data_quality: DataQuality
  evidence: Evidence[]
  localization_basis: string
  localization_group_id: string | null
  recommended_action: RecommendedAction
  acknowledged_by: string | null
  acknowledged_at: UtcString | null
  closed_at: UtcString | null
  source_event_sequence: number | null
  // Rider warning (SIMULATED rider app)
  rider_status?: RiderStatus | null
  rider_warned_at?: UtcString | null
  rider_acknowledged_at?: UtcString | null
  synthetic: boolean
}

export interface IncidentEvent {
  event_id: string
  incident_id: string
  vehicle_id: string
  kind: IncidentEventKind
  at: UtcString
  state: RiskState | null
  score: number | null
  actor: string | null
  actor_user_id: string | null
  note: string | null
}

// ---- rider warnings (SIMULATED rider app) ----

export interface RiderAlert {
  alert_id: string
  vehicle_id: string
  level: RiderAlertLevel
  title: string
  message: string
  steps: string[]
  requires_ack: boolean
  risk_state: RiskState
  risk_score: number
  group_id: string | null
  decision_created_at: UtcString
  created_at: UtcString
  simulated: boolean
  synthetic: boolean
}

export interface RiderAlertView {
  alert: RiderAlert
  delivered_at: UtcString
  acknowledged_at: UtcString | null
  acknowledged_by: string | null
  unresponsive_at: UtcString | null
  superseded_at: UtcString | null
  incident_id: string | null
}

export interface RiderInbox {
  vehicle_id: string
  current: RiderAlertView | null
  recent: RiderAlertView[]
  ack_timeout_s: number
}

export interface AcknowledgementRequest {
  note?: string | null
}

export interface SystemHealth {
  stream_mode: 'local' | 'condense'
  events_per_s: number
  accepted_total: number
  rejected_total: number
  duplicate_total: number
  late_total: number
  stale_vehicles: string[]
  stream_lag_ms: number | null
  alert_latency_p50_ms: number | null
  alert_latency_p95_ms: number | null
  at: UtcString
}

export type WsMessage =
  | { type: 'vehicle_state'; decision: RiskDecision; sent_at: UtcString }
  | {
      type: 'incident_opened' | 'incident_updated'
      incident: Incident
      event: IncidentEvent | null
      sent_at: UtcString
    }
  | { type: 'ack'; incident: Incident; event: IncidentEvent; sent_at: UtcString }
  | { type: 'system_health'; health: SystemHealth; sent_at: UtcString }
  | { type: 'rider_alert'; rider_alert: RiderAlertView; sent_at: UtcString }

// ---- REST read models (contracts/views.py) ----

export interface VehicleSummary {
  vehicle_id: string
  risk_state: RiskState
  risk_score: number
  confidence: Confidence
  data_quality: DataQuality
  recommended_action: RecommendedAction
  localization: Localization
  explanation: string
  max_cell_temp_c: number | null
  temp_spread_c: number | null
  temp_slope_c_per_min: number | null
  soc_pct: number | null
  current_a: number | null
  charging: boolean | null
  ambient_temp_c: number | null
  last_packet_at: UtcString | null
  last_packet_age_s: number | null
  open_incident_id: string | null
  incident_acknowledged: boolean
  synthetic: boolean
  updated_at: UtcString
}

export interface HistoryPoint {
  t: UtcString
  max_cell_temp_c: number | null
  min_cell_temp_c: number | null
  group_temps_c: (number | null)[] | null
  group_voltages_v: (number | null)[] | null
  voltage_residuals_v: (number | null)[] | null
  current_a: number | null
  soc_pct: number | null
  ambient_temp_c: number | null
  charging: boolean | null
  temp_slope_c_per_min: number | null
  temp_spread_c: number | null
  risk_score: number
  risk_state: RiskState
}

export interface VehicleDetail {
  summary: VehicleSummary
  decision: RiskDecision | null
  latest_packet: TelemetryPacket | null
  open_incident: Incident | null
}

// ---- riders ----

export interface MyVehicle {
  summary: VehicleSummary
  decision: RiskDecision | null
  rider_alert: RiderAlertView | null
}

export interface RiderOut {
  user_id: string
  email: string
  display_name: string
  role: 'rider'
  is_active: boolean
  must_change_password: boolean
  created_at: UtcString
  last_login_at: UtcString | null
  phone: string | null
  phone_masked: string
  vehicle_ids: string[]
}

export interface CreatedRider extends RiderOut {
  initial_password: string
}

export interface OutboundMessageOut {
  message_id: string
  vehicle_id: string | null
  rider_user_id: string
  channel: 'sms' | 'whatsapp' | 'simulated'
  to_masked: string
  body: string
  status: 'queued' | 'sent' | 'failed' | 'simulated'
  error: string | null
  created_at: UtcString
}

export interface MessagingStatus {
  channel: 'sms' | 'whatsapp' | 'simulated'
  provider: string | null
  sandbox: boolean
  sends: string
}

export interface IncidentDetail {
  incident: Incident
  events: IncidentEvent[]
}

export const STATE_PRIORITY: Record<RiskState, number> = {
  CRITICAL: 0,
  WATCH: 1,
  SENSOR_FAULT: 2,
  RECOVERING: 3,
  NORMAL: 4,
}

// ---- Auth / administration (backend/api/auth.py, admin.py) ----

export type Role = 'admin' | 'operator' | 'viewer' | 'rider'

export interface Me {
  user_id: string
  email: string
  display_name: string
  role: Role
  org_id: string
  org_name: string
  must_change_password: boolean
  csrf_token: string
}

export interface UserOut {
  user_id: string
  email: string
  display_name: string
  role: Role
  is_active: boolean
  must_change_password: boolean
  created_at: UtcString
  last_login_at: UtcString | null
}

export interface CreatedUser extends UserOut {
  initial_password: string
}

export interface ApiKeyOut {
  key_id: string
  name: string
  prefix: string
  scopes: string[]
  created_at: UtcString
  last_used_at: UtcString | null
  revoked_at: UtcString | null
}

export interface CreatedApiKey extends ApiKeyOut {
  api_key: string
}
