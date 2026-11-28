// Rider warnings (SIMULATED rider app). Pure helpers so the wording/state logic is testable.
import type { Incident, IncidentEventKind, RiderAlertView } from '@/types/contracts'

export type RiderScreen = 'quiet' | 'advisory' | 'monitoring' | 'critical' | 'critical_acked' | 'cleared'

/** Which screen the rider app shows for the vehicle's latest alert. */
export function riderScreen(v: RiderAlertView | null | undefined): RiderScreen {
  if (!v || v.superseded_at) return 'quiet'
  switch (v.alert.level) {
    case 'critical':
      return v.acknowledged_at ? 'critical_acked' : 'critical'
    case 'advisory':
      return 'advisory'
    case 'monitoring_unavailable':
      return 'monitoring'
    case 'cleared':
      return 'cleared'
  }
}

/** Seconds left before an unacknowledged Critical warning is escalated (never below 0). */
export function secondsToEscalation(v: RiderAlertView, timeoutS: number, now: number): number {
  const left = Date.parse(v.delivered_at) / 1000 + timeoutS - now / 1000
  return Math.max(0, Math.ceil(left))
}

export interface RiderStatusInfo {
  label: string
  tone: 'critical' | 'warning' | 'neutral'
}

/** Dashboard line for the rider's side of an incident, or null when no rider warning was sent. */
export function riderStatusInfo(inc: Pick<Incident, 'rider_status'>): RiderStatusInfo | null {
  switch (inc.rider_status) {
    case 'warned':
      return { label: 'Rider warned · awaiting acknowledgement', tone: 'warning' }
    case 'acknowledged':
      return { label: 'Rider acknowledged the warning', tone: 'neutral' }
    case 'unresponsive':
      return { label: 'Rider unresponsive · contact the rider', tone: 'critical' }
    default:
      return null
  }
}

export const EVENT_LABEL: Record<IncidentEventKind, string> = {
  opened: 'Opened',
  escalated: 'Escalated',
  de_escalated: 'De-escalated',
  recovering: 'Recovering',
  closed: 'Closed',
  acknowledged: 'Acknowledged',
  sensor_fault: 'Sensor fault',
  rider_warned: 'Rider warned',
  rider_acknowledged: 'Rider acknowledged',
  rider_unresponsive: 'Rider unresponsive',
  rider_messaged: 'Rider messaged',
}
