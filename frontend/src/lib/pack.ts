// Per-cell-group status for the compact pack indicator in the fleet table.
// Derived only from the decision the risk engine published; the UI never re-scores.
import type { RiskDecision } from '@/types/contracts'

export type CellStatus = 'normal' | 'watch' | 'critical' | 'recovering' | 'unknown'

export interface PackCell {
  group: string // "G1" …
  status: CellStatus
  tempC: number | null
}

const ALERT: Partial<Record<RiskDecision['risk_state'], CellStatus>> = {
  WATCH: 'watch',
  CRITICAL: 'critical',
  RECOVERING: 'recovering',
}

/**
 * - Sensor fault / Unknown (or no features): every cell unknown. Missing data is never "safe".
 * - Alert localized to a group: that group gets the alert status, the others stay normal.
 * - Alert not localized (pack-level only): every cell gets the alert status, so an alerting
 *   pack is never drawn all-green.
 * - A group whose reading is missing is unknown, whatever the state.
 */
export function packCells(d: RiskDecision, defaultGroups = 4): PackCell[] {
  const temps = d.features?.group_temps_c ?? null
  const n = temps?.length || defaultGroups
  const alert = ALERT[d.risk_state]
  const target = d.localization.group_id
  return Array.from({ length: n }, (_, i) => {
    const group = `G${i + 1}`
    const tempC = temps?.[i] ?? null
    let status: CellStatus = 'normal'
    if (d.risk_state === 'SENSOR_FAULT' || d.features === null) status = 'unknown'
    else if (temps !== null && tempC === null) status = 'unknown'
    else if (alert && (target === null || target === group)) status = alert
    return { group, status, tempC }
  })
}

const WORD: Record<CellStatus, string> = {
  normal: 'normal',
  watch: 'Watch',
  critical: 'Critical',
  recovering: 'Recovering',
  unknown: 'no data',
}

/** Screen-reader summary, e.g. "Battery pack: G4 Critical; G1, G2, G3 normal". */
export function packSummary(cells: PackCell[]): string {
  const by = new Map<CellStatus, string[]>()
  for (const c of cells) by.set(c.status, [...(by.get(c.status) ?? []), c.group])
  const order: CellStatus[] = ['critical', 'watch', 'recovering', 'unknown', 'normal']
  const parts = order.filter((s) => by.has(s)).map((s) => `${by.get(s)!.join(', ')} ${WORD[s]}`)
  return `Battery pack: ${parts.join('; ')}`
}

export function cellLabel(c: PackCell): string {
  const t = c.tempC === null ? 'no reading' : `${c.tempC.toFixed(1)} °C`
  return `${c.group} · ${WORD[c.status]} · ${t}`
}
