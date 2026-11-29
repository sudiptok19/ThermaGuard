// Fleet at a glance: one card per vehicle with an animated risk gauge, the four cell groups with
// their temperatures, and a live hottest-cell sparkline. Most urgent first; click to open.
import { useMemo } from 'react'
import { useNavigate } from 'react-router'
import { BatteryCharging, Bike, ParkingSquare, Siren } from 'lucide-react'
import { StateBadge } from '@/components/StateBadge'
import { fleetRows, type FleetRow } from '@/lib/fleetRows'
import { age, num } from '@/lib/format'
import { packCells, type CellStatus } from '@/lib/pack'
import { useCountUp } from '@/lib/useCountUp'
import { useNow } from '@/lib/useNow'
import { cn } from '@/lib/utils'
import { useLive } from '@/stores/live'
import type { RiskState } from '@/types/contracts'

const STATE_STROKE: Record<RiskState, string> = {
  CRITICAL: '#c42b2b',
  WATCH: '#d4920a',
  SENSOR_FAULT: '#5f6368',
  RECOVERING: '#1e3a8a',
  NORMAL: '#15803d',
}
const CELL_BG: Record<CellStatus, string> = {
  normal: 'bg-[var(--status-normal-bg)] text-[var(--status-normal-fg)] border-green-300',
  watch: 'bg-[var(--status-watch-bg)] text-[var(--status-watch-fg)] border-transparent',
  critical: 'bg-[var(--status-critical-bg)] text-[var(--status-critical-fg)] border-transparent',
  recovering: 'bg-[var(--status-recovering-bg)] text-[var(--status-recovering-fg)] border-blue-300',
  unknown: 'bg-[var(--status-unknown-bg)]/15 text-muted-foreground border-[var(--status-unknown-bg)]/30',
}

/** Half-circle 0-100 gauge with Watch (40) and Critical (65) marks. */
function ScoreGauge({ score, state }: { score: number; state: RiskState }) {
  const shown = useCountUp(score)
  const r = 46
  const half = Math.PI * r
  const mark = (v: number) => {
    const a = Math.PI * (1 - v / 100)
    return { x: 60 + Math.cos(a) * r, y: 58 - Math.sin(a) * r }
  }
  const w = mark(40)
  const c = mark(65)
  return (
    <div className="relative h-[64px] w-[120px]" aria-label={`Risk score ${score} of 100`} role="img">
      <svg viewBox="0 0 120 64" className="size-full">
        <path d="M14 58 A46 46 0 0 1 106 58" fill="none" stroke="var(--border)" strokeWidth="9" strokeLinecap="round" />
        <path
          d="M14 58 A46 46 0 0 1 106 58"
          fill="none"
          stroke={STATE_STROKE[state]}
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray={`${(Math.min(100, score) / 100) * half} ${half}`}
          className="tg-gauge"
        />
        <circle cx={w.x} cy={w.y} r="2.4" fill="#d4920a" />
        <circle cx={c.x} cy={c.y} r="2.4" fill="#c42b2b" />
      </svg>
      <div className="absolute inset-x-0 bottom-0 text-center leading-none">
        <span className="tabular text-xl font-bold">{Math.round(shown)}</span>
        <span className="text-[10px] text-muted-foreground">/100</span>
      </div>
    </div>
  )
}

function Sparkline({ values, state }: { values: number[]; state: RiskState }) {
  if (values.length < 2) return <div className="h-8 text-[11px] text-muted-foreground">collecting…</div>
  const lo = Math.min(...values)
  const hi = Math.max(...values, lo + 2) // at least 2 °C tall so noise stays flat
  const pts = values
    .map((v, i) => `${(i / (values.length - 1)) * 100},${30 - ((v - lo) / (hi - lo)) * 26 - 2}`)
    .join(' ')
  return (
    <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="h-8 w-full" aria-hidden="true">
      <polyline points={`0,30 ${pts} 100,30`} fill={STATE_STROKE[state]} fillOpacity="0.08" stroke="none" />
      <polyline points={pts} fill="none" stroke={STATE_STROKE[state]} strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

function ModeIcon({ row }: { row: FleetRow }) {
  const f = row.decision.features
  if (f?.charging) return <BatteryCharging className="size-3.5" aria-label="charging" />
  if (f?.idle) return <ParkingSquare className="size-3.5" aria-label="parked" />
  return <Bike className="size-3.5" aria-label="riding" />
}

function VehicleCard({ row, index, ageS }: { row: FleetRow; index: number; ageS: number | null }) {
  const navigate = useNavigate()
  const trail = useLive((s) => s.trail[row.vehicleId]) ?? []
  const d = row.decision
  const f = d.features
  const cells = packCells(d)
  const critical = d.risk_state === 'CRITICAL'
  return (
    <button
      type="button"
      onClick={() => navigate(`/vehicles/${encodeURIComponent(row.vehicleId)}`)}
      style={{ animationDelay: `${Math.min(index, 8) * 60}ms` }}
      className={cn(
        'tg-rise tg-lift group relative grid gap-3 rounded-xl border bg-card p-4 text-left shadow-xs outline-none focus-visible:ring-2 focus-visible:ring-ring',
        critical && 'tg-critical-glow border-[var(--status-critical-bg)]',
        d.risk_state === 'WATCH' && 'border-[var(--status-watch-bg)]',
      )}
      aria-label={`${row.vehicleId}: ${d.risk_state}, score ${d.risk_score}`}
    >
      {/* keyed on state: the flash replays whenever the state changes */}
      <span key={d.risk_state} className="tg-state-flash pointer-events-none absolute inset-0 rounded-xl" aria-hidden="true" />
      <div className="flex items-center gap-2">
        <span className="text-base font-semibold">{row.vehicleId}</span>
        <StateBadge state={d.risk_state} />
        {row.incident && !row.incident.acknowledged_by && (
          <Siren className="ml-auto size-4 text-[var(--status-critical-bg)]" aria-label="open incident" />
        )}
      </div>
      <div className="flex items-end gap-4">
        <ScoreGauge score={d.risk_score} state={d.risk_state} />
        <div className="min-w-0 flex-1">
          <div className="text-[11px] text-muted-foreground">Hottest cell</div>
          <div className="tabular text-xl font-semibold">{num(f?.max_cell_temp_c)} °C</div>
          <div className="text-[11px] text-muted-foreground">
            spread {num(f?.temp_spread_c)} °C · {f?.soc_pct != null ? `${num(f.soc_pct, 0)}% SoC` : 'SoC —'}
          </div>
        </div>
      </div>
      <div className="grid grid-cols-4 gap-1.5" aria-label="Cell groups">
        {cells.map((c) => (
          <div
            key={c.group}
            className={cn('rounded-md border px-1.5 py-1 text-center transition-colors duration-500', CELL_BG[c.status])}
          >
            <div className="text-[10px] font-semibold opacity-80">{c.group}</div>
            <div className="tabular text-xs font-semibold">{c.tempC == null ? '—' : `${c.tempC.toFixed(1)}°`}</div>
          </div>
        ))}
      </div>
      <Sparkline values={trail} state={d.risk_state} />
      <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
        <ModeIcon row={row} />
        <span className="truncate">
          {d.localization.group_id ? `Problem area ${d.localization.group_id}` : 'No single problem area'}
        </span>
        <span className="tabular ml-auto">{age(ageS)} ago</span>
      </div>
    </button>
  )
}

export function VehicleCards() {
  const decisions = useLive((s) => s.decisions)
  const incidents = useLive((s) => s.incidents)
  const now = useNow(1000)
  const rows = useMemo(() => fleetRows(decisions, incidents), [decisions, incidents])
  if (!rows.length) {
    return <p className="text-sm text-muted-foreground">Waiting for telemetry from your organization's vehicles…</p>
  }
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 2xl:grid-cols-3">
      {rows.map((r, i) => (
        <VehicleCard
          key={r.vehicleId}
          row={r}
          index={i}
          ageS={r.lastEventMs !== null ? Math.max(0, (now - r.lastEventMs) / 1000) : null}
        />
      ))}
    </div>
  )
}
