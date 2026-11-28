// Live pipeline: the real Condense data flow with live rates on every topic and where each
// service runs. Refreshes every 2 s from /api/pipeline (stream health comes from the risk engine).
import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  ArrowDown,
  ArrowRight,
  BellRing,
  Bike,
  Cloud,
  Cpu,
  LayoutDashboard,
  Laptop,
  MessageSquareText,
  Server,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { api, type PipelineView } from '@/api/endpoints'
import { PageHeader, Spinner } from '@/components/common'
import { Badge, Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { clock, num } from '@/lib/format'
import { cn } from '@/lib/utils'

type Health = 'ok' | 'idle' | 'down' | 'unknown'

const DOT: Record<Health, string> = {
  ok: 'bg-green-600',
  idle: 'bg-[var(--status-watch-bg)]',
  down: 'bg-[var(--status-critical-bg)]',
  unknown: 'bg-[var(--status-unknown-bg)]',
}

function Node({
  icon: Icon,
  title,
  sub,
  where,
  health,
  status,
  children,
}: {
  icon: typeof Cpu
  title: string
  sub: string
  where: 'condense' | 'laptop' | 'phone' | 'local'
  health: Health
  status: string
  children?: ReactNode
}) {
  const inCondense = where === 'condense'
  return (
    <div
      className={cn(
        'min-w-0 flex-1 rounded-xl border bg-card p-3 shadow-xs xl:min-w-[150px]',
        inCondense && 'border-2 border-sky-700/70 bg-sky-50/60',
      )}
    >
      <div className="flex items-center gap-2">
        <Icon className={cn('size-4 shrink-0', inCondense ? 'text-sky-800' : 'text-muted-foreground')} aria-hidden="true" />
        <span className="truncate text-sm font-semibold">{title}</span>
        <span className={cn('ml-auto size-2.5 shrink-0 rounded-full', DOT[health])} title={status} aria-hidden="true" />
      </div>
      <p className="mt-0.5 truncate text-xs text-muted-foreground">{sub}</p>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {inCondense ? (
          <Badge className="border-transparent bg-sky-800 text-white">
            <Cloud className="size-3" /> Runs in Condense
          </Badge>
        ) : (
          <Badge variant="outline">
            {where === 'phone' ? 'Rider phone' : where === 'local' ? 'In-process (offline mode)' : 'This laptop'}
          </Badge>
        )}
        <span className="text-xs text-muted-foreground">{status}</span>
      </div>
      {children && <div className="mt-2 text-xs">{children}</div>}
    </div>
  )
}

/** Topic arrow with a live rate; dots flow while data moves (static if reduced motion). */
function Topic({ name, rate, note }: { name: string; rate: string; note?: string }) {
  const moving = rate !== '0' && rate !== '—'
  return (
    <div className="flex shrink-0 flex-col items-center justify-center gap-1 px-1 py-1 xl:w-40">
      <code className="max-w-full rounded bg-muted px-1.5 py-0.5 text-center text-[11px] leading-tight break-all" title={name}>
        {name}
      </code>
      <div className="relative hidden h-2 w-full xl:block" aria-hidden="true">
        <div className="absolute top-1/2 h-px w-full -translate-y-1/2 bg-border" />
        {moving && (
          <>
            <span className="tg-flow absolute top-0 size-2 rounded-full bg-sky-700" />
            <span className="tg-flow absolute top-0 size-2 rounded-full bg-sky-700 [animation-delay:-0.6s]" />
            <span className="tg-flow absolute top-0 size-2 rounded-full bg-sky-700 [animation-delay:-1.2s]" />
          </>
        )}
        <ArrowRight className="absolute -right-1 top-1/2 size-3 -translate-y-1/2 text-muted-foreground" />
      </div>
      <ArrowDown className="size-4 text-muted-foreground xl:hidden" aria-hidden="true" />
      <span className="tabular text-xs font-semibold">{rate}</span>
      {note && <span className="text-[11px] text-muted-foreground">{note}</span>}
    </div>
  )
}

function Lane({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{label}</h3>
      <div className="flex flex-col items-stretch xl:flex-row xl:items-center">{children}</div>
    </div>
  )
}

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-background px-3 py-2">
      <div className="text-[11px] text-muted-foreground">{label}</div>
      <div className="tabular text-lg font-semibold">{value}</div>
      {hint && <div className="text-[11px] text-muted-foreground">{hint}</div>}
    </div>
  )
}

function consumerState(p: PipelineView, key: 'risk_engine' | 'rider_notifier'): {
  where: 'condense' | 'laptop' | 'local'
  health: Health
  status: string
} {
  const g = p.consumers[key]
  if (!g) return { where: 'condense', health: 'unknown', status: p.probe_error ? 'status unknown' : 'checking…' }
  if (g.state === 'in-process') return { where: 'local', health: 'ok', status: 'running' }
  if (g.members === 0) return { where: 'condense', health: 'down', status: 'not connected' }
  if (g.inside_condense > 0) {
    return { where: 'condense', health: 'ok', status: `${g.inside_condense} replica${g.inside_condense > 1 ? 's' : ''} · ${g.state}` }
  }
  return { where: 'laptop', health: 'ok', status: `${g.outside} consumer outside Condense` }
}

export function PipelinePage() {
  const q = useQuery({ queryKey: ['pipeline'], queryFn: api.pipeline, refetchInterval: 2000 })
  if (q.isPending) return <Spinner />
  if (q.isError) return <p className="text-sm text-muted-foreground">Could not load the pipeline view. Retrying…</p>
  const p = q.data
  const h = p.health
  const fresh = h ? Date.now() - Date.parse(h.at) < 10_000 : false
  const eps = h && fresh ? num(h.events_per_s, 1) : '—'
  const engine = consumerState(p, 'risk_engine')
  const notifier = consumerState(p, 'rider_notifier')
  const engineHealth: Health = engine.health === 'ok' && !fresh ? 'idle' : engine.health
  const condenseMode = p.stream_mode === 'condense'
  const textLabel = p.outputs.text_channel === 'sms' ? 'SMS' : p.outputs.text_channel === 'whatsapp' ? 'WhatsApp' : 'Text (simulated)'

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Live pipeline"
        description={
          condenseMode
            ? 'Every arrow is a Kafka topic on Condense. Numbers update every 2 seconds.'
            : 'Offline mode: the same pipeline on an in-memory bus inside the backend.'
        }
        actions={
          <Badge variant="outline" className="gap-1">
            <Activity className="size-3" /> {condenseMode ? 'Condense Kafka' : 'Offline (no Kafka)'}
          </Badge>
        }
      />

      <Card>
        <CardContent className="grid gap-6 p-4">
          <Lane label="Telemetry → risk decision">
            <Node icon={Bike} title="EV simulator" sub={`${p.vehicles} EVs · synthetic data`} where="laptop" health={fresh ? 'ok' : 'idle'} status={fresh ? 'streaming' : 'no recent data'} />
            <Topic name={p.topics.telemetry} rate={eps === '—' ? '—' : `${eps} /s`} note={h ? `${h.rejected_total} rejected` : undefined} />
            <Node icon={Cpu} title="Risk engine" sub="features · rules · state machine" where={engine.where} health={engineHealth} status={engine.status}>
              {h && (
                <span className="text-muted-foreground">
                  {h.accepted_total.toLocaleString()} packets scored
                  {h.stale_vehicles.length > 0 && ` · ${h.stale_vehicles.length} stale`}
                </span>
              )}
            </Node>
            <Topic name={p.topics.decisions} rate={`${num(p.decisions.per_s, 1)} /s`} note={`${p.decisions.total.toLocaleString()} received`} />
            <Node icon={Server} title="Backend" sub="incidents · audit · auth" where="laptop" health={p.decisions.per_s > 0 ? 'ok' : 'idle'} status={`${p.backend.open_incidents} open incident${p.backend.open_incidents === 1 ? '' : 's'}`} />
            <Topic name="WebSocket" rate={`${p.backend.dashboards_connected}`} note="dashboards live" />
            <Node icon={LayoutDashboard} title="Fleet dashboard" sub="operators" where="laptop" health={p.backend.dashboards_connected > 0 ? 'ok' : 'idle'} status="live" />
          </Lane>

          <Lane label="Risk decision → rider warning">
            <Node icon={Cpu} title="Rider notifier" sub={`reads ${p.topics.decisions}`} where={notifier.where} health={notifier.health} status={notifier.status} />
            <Topic
              name={p.topics.rider_alerts}
              rate={`${p.rider_alerts.total}`}
              note={p.rider_alerts.last_at ? `last ${clock(p.rider_alerts.last_at)}` : 'alerts so far'}
            />
            <Node icon={Server} title="Backend" sub="delivery · ack · escalation" where="laptop" health={p.rider_alerts.total > 0 ? 'ok' : 'idle'} status="delivers to rider" />
            <Topic name="Web Push" rate={`${p.outputs.push_sent}`} note="notifications" />
            <Node icon={BellRing} title="Rider phone" sub="over any open app" where="phone" health={p.outputs.push_sent > 0 ? 'ok' : 'idle'} status="push" />
            <Topic name={textLabel} rate={`${p.outputs.texts_sent}`} note="Critical only" />
            <Node icon={MessageSquareText} title="Rider SMS" sub="Twilio" where="phone" health={p.outputs.texts_sent > 0 ? 'ok' : 'idle'} status={p.outputs.text_channel} />
          </Lane>
        </CardContent>
      </Card>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <Kpi label="Telemetry in" value={eps === '—' ? '—' : `${eps}/s`} hint={`${p.vehicles} vehicles`} />
        <Kpi label="Rejected packets" value={h ? String(h.rejected_total) : '—'} hint="invalid → rejected topic" />
        <Kpi label="Alert latency p50" value={h?.alert_latency_p50_ms != null ? `${Math.round(h.alert_latency_p50_ms)} ms` : '—'} hint="reading → decision" />
        <Kpi label="Alert latency p95" value={h?.alert_latency_p95_ms != null ? `${Math.round(h.alert_latency_p95_ms)} ms` : '—'} />
        <Kpi label="Stream lag" value={h?.stream_lag_ms != null ? `${Math.round(h.stream_lag_ms)} ms` : '—'} hint="Kafka → engine" />
        <Kpi label="Rider alerts" value={String(p.rider_alerts.total)} hint={`${p.outputs.push_sent} push · ${p.outputs.texts_sent} ${textLabel}`} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>What runs where</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-1.5 text-sm text-muted-foreground">
          <p className="flex items-start gap-2">
            <Cloud className="mt-0.5 size-4 shrink-0 text-sky-800" />
            <span>
              <strong className="text-foreground">Inside Condense:</strong> the Kafka topics, the risk engine and the rider notifier (two Custom Transforms).
              {p.consumers_checked_at && ` Consumer groups checked ${clock(p.consumers_checked_at)}.`}
            </span>
          </p>
          <p className="flex items-start gap-2">
            <Laptop className="mt-0.5 size-4 shrink-0" />
            <span>
              <strong className="text-foreground">Outside:</strong> the EV simulator (swap in real telematics later), the backend and this dashboard.
            </span>
          </p>
          <p className="text-xs">Synthetic data · illustrative thresholds · advisory only, never controls the vehicle.</p>
        </CardContent>
      </Card>
    </div>
  )
}
