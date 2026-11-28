import { Link } from 'react-router'
import { CheckCheck } from 'lucide-react'
import { RiderStatus } from '@/components/RiderStatus'
import { StateBadge } from '@/components/StateBadge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { ACTION_LABEL, STATE_META, clock } from '@/lib/format'
import { EVENT_LABEL } from '@/lib/rider'
import { hasRole, useAuth } from '@/stores/auth'
import { useCapabilities } from '@/stores/capabilities'
import { useLive } from '@/stores/live'
import { STATE_PRIORITY } from '@/types/contracts'
import { AckDialog } from './AckDialog'

export function AlertsPanel() {
  const incidents = useLive((s) => s.incidents)
  const alerts = useLive((s) => s.alerts)
  const incidentsApi = useCapabilities((s) => s.caps.incidents)
  const canAck = useAuth((s) => hasRole(s.me, 'operator')) && incidentsApi
  const open = Object.values(incidents)
    .filter((i) => i.closed_at === null)
    .sort(
      (a, b) =>
        STATE_PRIORITY[a.state] - STATE_PRIORITY[b.state] || b.opened_at.localeCompare(a.opened_at),
    )

  return (
    <Card>
      <CardHeader>
        <CardTitle>Open incidents</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {open.length === 0 && <p className="text-sm text-muted-foreground">No open incidents.</p>}
        {open.map((inc) => (
          <div
            key={inc.incident_id}
            className="rounded-lg border p-3"
            style={{
              borderLeftWidth: 4,
              borderLeftColor:
                inc.state === 'CRITICAL'
                  ? 'var(--status-critical-bg)'
                  : inc.state === 'WATCH'
                    ? 'var(--status-watch-bg)'
                    : 'var(--status-unknown-bg)',
            }}
          >
            <div className="flex flex-wrap items-center gap-2">
              <StateBadge state={inc.state} />
              <Link to={`/vehicles/${encodeURIComponent(inc.vehicle_id)}`} className="font-semibold hover:underline">
                {inc.vehicle_id}
              </Link>
              {inc.localization_group_id && (
                <span className="text-xs text-muted-foreground">{inc.localization_group_id}</span>
              )}
              <span className="ml-auto text-xs text-muted-foreground tabular">
                opened {clock(inc.opened_at)}
              </span>
            </div>
            <p className="mt-2 text-sm">{ACTION_LABEL[inc.recommended_action]}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Peak {STATE_META[inc.peak_state].label} · score {inc.peak_score}
            </p>
            <RiderStatus incident={inc} className="mt-1" />
            <div className="mt-2">
              {inc.acknowledged_by ? (
                <p className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                  <CheckCheck className="size-3.5" /> Acknowledged by{' '}
                  <strong className="text-foreground">{inc.acknowledged_by}</strong> at{' '}
                  {clock(inc.acknowledged_at!)}
                </p>
              ) : canAck ? (
                <AckDialog incident={inc} />
              ) : (
                <p className="text-xs text-muted-foreground">Awaiting operator acknowledgement.</p>
              )}
            </div>
          </div>
        ))}
        <div className="mt-1">
          <h4 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Recent events
          </h4>
          {alerts.length === 0 ? (
            <p className="text-sm text-muted-foreground">No events yet this session.</p>
          ) : (
            <ul className="max-h-64 divide-y overflow-auto text-sm">
              {alerts.map((a) => (
                <li key={a.id} className="flex gap-2 py-1.5">
                  <span className="tabular text-xs text-muted-foreground">{clock(a.at)}</span>
                  <span className="font-medium">{a.incident.vehicle_id}</span>
                  <span className="text-muted-foreground">
                    {EVENT_LABEL[a.event.kind] ?? a.event.kind}
                    {a.event.state && ` → ${STATE_META[a.event.state].label}`}
                    {a.event.actor && ` by ${a.event.actor}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
