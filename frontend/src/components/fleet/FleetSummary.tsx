import { AlertTriangle, CircleCheck, CircleHelp, Eye, TrendingDown } from 'lucide-react'
import { KpiTile } from '@/components/common'
import { STATE_META } from '@/lib/format'
import { useLive } from '@/stores/live'
import type { RiskState } from '@/types/contracts'

const ORDER: { state: RiskState; icon: typeof AlertTriangle }[] = [
  { state: 'CRITICAL', icon: AlertTriangle },
  { state: 'WATCH', icon: Eye },
  { state: 'SENSOR_FAULT', icon: CircleHelp },
  { state: 'RECOVERING', icon: TrendingDown },
  { state: 'NORMAL', icon: CircleCheck },
]

export function FleetSummary() {
  const decisions = useLive((s) => s.decisions)
  const counts = Object.values(decisions).reduce<Record<string, number>>((acc, d) => {
    acc[d.risk_state] = (acc[d.risk_state] ?? 0) + 1
    return acc
  }, {})
  return (
    <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" aria-label="Vehicles by state">
      {ORDER.map(({ state, icon: Icon }) => (
        <KpiTile
          key={state}
          label={STATE_META[state].label}
          value={<span className="tabular">{counts[state] ?? 0}</span>}
          icon={<Icon className="size-3.5" aria-hidden="true" />}
          emphasis={state === 'CRITICAL' && (counts[state] ?? 0) > 0}
        />
      ))}
    </section>
  )
}
