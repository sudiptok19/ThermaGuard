import { Info } from 'lucide-react'
import type { RiskDecision } from '@/types/contracts'
import { SIGNAL_LABEL, evidenceValue } from '@/lib/format'

/** The exact signals, values, thresholds, persistence and points behind the score. */
export function EvidencePanel({ decision }: { decision: RiskDecision }) {
  const heat = decision.evidence.filter((e) => e.contribution > 0)
  const info = decision.evidence.filter((e) => e.contribution === 0)
  if (!decision.evidence.length) {
    return <p className="text-sm text-muted-foreground">No risk evidence.</p>
  }
  return (
    <ul className="grid gap-2 sm:grid-cols-2" aria-label="Evidence">
      {heat.map((e) => (
        <li key={e.signal} className="rounded-lg border bg-background p-3" title={e.description}>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-sm font-medium">
              {SIGNAL_LABEL[e.signal] ?? e.signal}
              {e.group_id && <span className="text-muted-foreground"> · {e.group_id}</span>}
            </span>
            <span className="tabular rounded bg-muted px-1.5 text-xs font-bold">
              +{e.contribution}
            </span>
          </div>
          <div className="mt-1 text-xs text-muted-foreground tabular">
            {evidenceValue(e.value, e.unit)}
            {e.threshold !== null && ` · threshold ${evidenceValue(e.threshold, e.unit)}`}
            {e.persisted_s !== null && ` · held ${Math.round(e.persisted_s)} s`}
          </div>
        </li>
      ))}
      {info.map((e) => (
        <li
          key={e.signal}
          className="flex gap-2 rounded-lg border border-dashed bg-background p-3 text-xs text-muted-foreground sm:col-span-2"
        >
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span>
            <span className="font-medium text-foreground">{SIGNAL_LABEL[e.signal] ?? e.signal}:</span>{' '}
            {e.description}
          </span>
        </li>
      ))}
    </ul>
  )
}
