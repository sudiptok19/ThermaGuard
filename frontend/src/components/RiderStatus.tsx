import { BellRing, PhoneCall, UserCheck } from 'lucide-react'
import { clock } from '@/lib/format'
import { riderStatusInfo } from '@/lib/rider'
import { cn } from '@/lib/utils'
import type { Incident } from '@/types/contracts'

const TONE = {
  critical: 'text-[var(--status-critical-bg)] font-semibold',
  warning: 'text-foreground',
  neutral: 'text-muted-foreground',
}
const ICON = { warned: BellRing, acknowledged: UserCheck, unresponsive: PhoneCall }

/** One line: what happened with the rider warning for this incident (SIMULATED rider app). */
export function RiderStatus({ incident, className }: { incident: Incident; className?: string }) {
  const info = riderStatusInfo(incident)
  if (!info || !incident.rider_status) return null
  const Icon = ICON[incident.rider_status]
  const at =
    incident.rider_status === 'acknowledged' ? incident.rider_acknowledged_at : incident.rider_warned_at
  return (
    <p className={cn('inline-flex items-center gap-1 text-xs', TONE[info.tone], className)}>
      <Icon className="size-3.5" aria-hidden="true" />
      {info.label}
      {at && <span className="tabular font-normal text-muted-foreground"> · {clock(at)}</span>}
    </p>
  )
}
