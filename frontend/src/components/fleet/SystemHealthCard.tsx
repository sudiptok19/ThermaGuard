import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { num } from '@/lib/format'
import { useLive } from '@/stores/live'

export function SystemHealthCard() {
  const h = useLive((s) => s.health)
  const rows: [string, string][] = h
    ? [
        ['Stream', h.stream_mode],
        ['Events / s', num(h.events_per_s, 1)],
        ['Accepted · rejected', `${h.accepted_total.toLocaleString()} · ${h.rejected_total}`],
        ['Duplicates · late', `${h.duplicate_total} · ${h.late_total}`],
        ['Stale vehicles', h.stale_vehicles.length ? h.stale_vehicles.join(', ') : 'none'],
        ['Stream lag', h.stream_lag_ms !== null ? `${num(h.stream_lag_ms, 0)} ms` : '—'],
        [
          'Ingest → decision',
          h.alert_latency_p50_ms !== null
            ? `p50 ${num(h.alert_latency_p50_ms, 1)} · p95 ${num(h.alert_latency_p95_ms, 1)} ms`
            : '—',
        ],
      ]
    : []
  return (
    <Card>
      <CardHeader>
        <CardTitle>System health</CardTitle>
      </CardHeader>
      <CardContent>
        {!h ? (
          <p className="text-sm text-muted-foreground">Waiting for the stream…</p>
        ) : (
          <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm">
            {rows.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted-foreground">{k}</dt>
                <dd className="tabular text-right font-medium">{v}</dd>
              </div>
            ))}
          </dl>
        )}
      </CardContent>
    </Card>
  )
}
