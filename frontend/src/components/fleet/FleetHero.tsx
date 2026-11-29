// Fleet overview hero: one-line fleet status, a health ring by risk state, and live counters.
// Status colours are the reserved risk palette; the dark backdrop is decorative only.
import { useQuery } from '@tanstack/react-query'
import { Activity, BellRing, Gauge, Siren } from 'lucide-react'
import type { ReactNode } from 'react'
import { api } from '@/api/endpoints'
import { STATE_META } from '@/lib/format'
import { useCountUp } from '@/lib/useCountUp'
import { useNow } from '@/lib/useNow'
import { cn } from '@/lib/utils'
import { useCapabilities } from '@/stores/capabilities'
import { useLive } from '@/stores/live'
import type { RiskState } from '@/types/contracts'

const ORDER: RiskState[] = ['CRITICAL', 'WATCH', 'SENSOR_FAULT', 'RECOVERING', 'NORMAL']
export const RING_COLOR: Record<RiskState, string> = {
  CRITICAL: '#ef4444',
  WATCH: '#fbbf24',
  SENSOR_FAULT: '#9ca3af',
  RECOVERING: '#60a5fa',
  NORMAL: '#34d399',
}

/** Donut split by risk state; segments animate when counts change. */
function HealthRing({ counts, total }: { counts: Record<string, number>; total: number }) {
  const r = 58
  const c = 2 * Math.PI * r
  let offset = 0
  const shown = useCountUp(total)
  return (
    <div className="relative size-[150px] shrink-0 self-center">
      <svg viewBox="0 0 150 150" className="size-full -rotate-90" aria-hidden="true">
        <circle cx="75" cy="75" r={r} fill="none" stroke="rgb(255 255 255 / 0.12)" strokeWidth="14" />
        {total > 0 &&
          ORDER.map((s) => {
            const n = counts[s] ?? 0
            const len = (n / total) * c
            const seg = (
              <circle
                key={s}
                cx="75"
                cy="75"
                r={r}
                fill="none"
                stroke={RING_COLOR[s]}
                strokeWidth="14"
                strokeDasharray={`${Math.max(0, len - (n ? 3 : 0))} ${c}`}
                strokeDashoffset={-offset}
                strokeLinecap="butt"
                className="tg-ring-seg"
              />
            )
            offset += len
            return seg
          })}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="tabular text-4xl font-bold text-white">{Math.round(shown)}</span>
        <span className="text-[11px] tracking-wide text-white/70 uppercase">vehicles live</span>
      </div>
    </div>
  )
}

function Stat({ icon, label, value, hint, tone }: { icon: ReactNode; label: string; value: string; hint?: string; tone?: string }) {
  return (
    <div className="rounded-xl border border-white/10 bg-white/[0.06] px-4 py-3 backdrop-blur-sm transition-colors hover:bg-white/[0.1]">
      <div className="flex items-center gap-1.5 text-[11px] font-medium tracking-wide text-white/65 uppercase">
        {icon}
        {label}
      </div>
      <div className={cn('tabular mt-1 text-2xl font-semibold text-white', tone)}>{value}</div>
      {hint && <div className="text-[11px] text-white/55">{hint}</div>}
    </div>
  )
}

export function FleetHero() {
  const decisions = useLive((s) => s.decisions)
  const health = useLive((s) => s.health)
  const incidents = useLive((s) => s.incidents)
  const socket = useLive((s) => s.socket)
  const auth = useCapabilities((s) => s.caps.auth)
  const now = useNow(1000)
  const pipeline = useQuery({ queryKey: ['pipeline-hero'], queryFn: api.pipeline, refetchInterval: 5000, enabled: auth })

  const list = Object.values(decisions)
  const counts = list.reduce<Record<string, number>>((a, d) => ((a[d.risk_state] = (a[d.risk_state] ?? 0) + 1), a), {})
  const critical = counts.CRITICAL ?? 0
  const watch = counts.WATCH ?? 0
  const unknown = counts.SENSOR_FAULT ?? 0
  const openIncidents = Object.values(incidents).filter((i) => i.closed_at === null).length
  const fresh = health ? now - Date.parse(health.at) < 10_000 : false

  const eps = useCountUp(fresh && health ? health.events_per_s : 0)
  const p50 = useCountUp(health?.alert_latency_p50_ms ?? 0)
  const inc = useCountUp(openIncidents)
  const riderAlerts = (pipeline.data?.outputs.push_sent ?? 0) + (pipeline.data?.outputs.texts_sent ?? 0)
  const ra = useCountUp(riderAlerts)

  const headline =
    critical > 0
      ? { text: `${critical} vehicle${critical > 1 ? 's' : ''} at Critical risk: act now`, color: 'text-red-300' }
      : watch > 0
        ? { text: `${watch} vehicle${watch > 1 ? 's' : ''} on Watch: inspect soon`, color: 'text-amber-200' }
        : unknown > 0
          ? { text: `${unknown} vehicle${unknown > 1 ? 's' : ''} without data: not confirmed safe`, color: 'text-gray-200' }
          : list.length
            ? { text: 'All batteries within normal range', color: 'text-emerald-200' }
            : { text: 'Waiting for the first telemetry…', color: 'text-white/80' }

  return (
    <section
      className="tg-rise relative overflow-hidden rounded-2xl bg-gradient-to-br from-[#0b1a13] via-[#0f2a1f] to-[#123a2b] p-5 text-white shadow-lg md:p-6"
      aria-label="Fleet safety status"
    >
      <div className="tg-hero-glow pointer-events-none absolute -top-24 -right-24 size-72 rounded-full bg-emerald-400/20 blur-3xl" />
      <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center">
        <div className="min-w-0 flex-1">
          <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] font-medium text-white/80">
            <span className={cn('tg-live-dot size-2 rounded-full', socket === 'open' ? 'bg-emerald-400' : 'bg-gray-400')} />
            {socket !== 'open'
              ? 'Reconnecting…'
              : health?.stream_mode === 'local'
                ? 'Live · offline mode (in-memory stream)'
                : 'Live · streaming on Condense Kafka'}
          </div>
          <h2 className={cn('mt-3 text-2xl leading-tight font-semibold md:text-[28px]', headline.color)} aria-live="polite">
            {headline.text}
          </h2>
          <p className="mt-1.5 max-w-xl text-sm text-white/65">
            Explainable battery thermal-risk monitoring: every alert names its evidence and the cell group involved.
            Synthetic data · illustrative thresholds · advisory only.
          </p>
          <div className="mt-4 flex flex-wrap gap-1.5">
            {ORDER.map((s) => (
              <span key={s} className="inline-flex items-center gap-1.5 rounded-full bg-white/[0.07] px-2.5 py-1 text-xs text-white/85">
                <span className="size-2 rounded-full" style={{ background: RING_COLOR[s] }} />
                {STATE_META[s].label}
                <strong className="tabular text-white">{counts[s] ?? 0}</strong>
              </span>
            ))}
          </div>
        </div>
        <HealthRing counts={counts} total={list.length} />
        <div className="grid grid-cols-2 gap-2.5 lg:w-[360px]">
          <Stat icon={<Activity className="size-3.5" />} label="Telemetry" value={fresh ? `${eps.toFixed(1)}/s` : '—'} hint="events into Condense" />
          <Stat
            icon={<Gauge className="size-3.5" />}
            label="Decision"
            value={health?.alert_latency_p50_ms != null ? `${Math.round(p50)} ms` : '—'}
            hint="reading → alert, p50"
          />
          <Stat
            icon={<Siren className="size-3.5" />}
            label="Open incidents"
            value={String(Math.round(inc))}
            hint="with audit trail"
            tone={openIncidents ? 'text-red-300' : undefined}
          />
          <Stat icon={<BellRing className="size-3.5" />} label="Rider alerts" value={String(Math.round(ra))} hint="push + SMS sent" />
        </div>
      </div>
    </section>
  )
}
