// Derive the risk-ranked fleet rows from live decisions + open incidents.
import { STATE_PRIORITY, type Incident, type RiskDecision } from '@/types/contracts'

export interface FleetRow {
  vehicleId: string
  decision: RiskDecision
  incident: Incident | null
  lastEventMs: number | null
}

export function fleetRows(
  decisions: Record<string, RiskDecision>,
  incidents: Record<string, Incident>,
): FleetRow[] {
  const openByVehicle: Record<string, Incident> = {}
  for (const inc of Object.values(incidents)) {
    if (inc.closed_at === null) openByVehicle[inc.vehicle_id] = inc
  }
  return Object.values(decisions)
    .map((d) => {
      const ts = d.features?.computed_at ?? d.event_timestamp
      return {
        vehicleId: d.vehicle_id,
        decision: d,
        incident: openByVehicle[d.vehicle_id] ?? null,
        lastEventMs: ts ? Date.parse(ts) : null,
      }
    })
    .sort(
      (a, b) =>
        STATE_PRIORITY[a.decision.risk_state] - STATE_PRIORITY[b.decision.risk_state] ||
        b.decision.risk_score - a.decision.risk_score ||
        a.vehicleId.localeCompare(b.vehicleId),
    )
}
