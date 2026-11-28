import { cn } from '@/lib/utils'
import { STATE_META, clock } from '@/lib/format'
import { EVENT_LABEL } from '@/lib/rider'
import type { IncidentEvent } from '@/types/contracts'

const DOT: Record<string, string> = {
  opened: 'border-[var(--status-critical-bg)]',
  escalated: 'border-[var(--status-critical-bg)]',
  sensor_fault: 'border-[var(--status-unknown-bg)]',
  acknowledged: 'border-primary',
  recovering: 'border-blue-600',
  closed: 'border-green-700',
  de_escalated: 'border-amber-500',
  rider_warned: 'border-[var(--status-watch-bg)]',
  rider_acknowledged: 'border-primary',
  rider_unresponsive: 'border-[var(--status-critical-bg)]',
  rider_messaged: 'border-[var(--status-watch-bg)]',
}

/** Append-only audit trail of one incident. */
export function IncidentTimeline({ events }: { events: IncidentEvent[] }) {
  if (!events.length) return <p className="text-sm text-muted-foreground">No events.</p>
  return (
    <ol className="ml-1.5 border-l-2 border-border">
      {events.map((e) => (
        <li key={e.event_id} className="relative pb-3 pl-4 text-sm last:pb-0">
          <span
            className={cn(
              'absolute top-1 -left-[7px] size-3 rounded-full border-2 bg-background',
              DOT[e.kind] ?? 'border-border',
            )}
            aria-hidden="true"
          />
          <span className="tabular text-xs text-muted-foreground">{clock(e.at)}</span>{' '}
          <span className="font-medium">{EVENT_LABEL[e.kind] ?? e.kind}</span>
          {e.state && <span className="text-muted-foreground"> → {STATE_META[e.state].label}</span>}
          {e.score !== null && <span className="text-muted-foreground"> · score {e.score}</span>}
          {e.actor && (
            <span>
              {' '}
              · by <strong>{e.actor}</strong>
            </span>
          )}
          {e.kind === 'acknowledged' && e.note && (
            <p className="mt-0.5 text-xs text-muted-foreground">“{e.note}”</p>
          )}
          {e.kind.startsWith('rider_') && e.note && (
            <p className="mt-0.5 text-xs text-muted-foreground">{e.note}</p>
          )}
        </li>
      ))}
    </ol>
  )
}
