import { AlertTriangle, CircleCheck, CircleHelp, Eye, TrendingDown } from 'lucide-react'
import type { RiskState } from '@/types/contracts'
import { STATE_META } from '@/lib/format'
import { cn } from '@/lib/utils'

const STYLE: Record<RiskState, string> = {
  CRITICAL: 'bg-[var(--status-critical-bg)] text-[var(--status-critical-fg)] border-transparent',
  WATCH: 'bg-[var(--status-watch-bg)] text-[var(--status-watch-fg)] border-transparent',
  SENSOR_FAULT: 'bg-[var(--status-unknown-bg)] text-[var(--status-unknown-fg)] border-transparent',
  RECOVERING:
    'bg-[var(--status-recovering-bg)] text-[var(--status-recovering-fg)] border-blue-200',
  NORMAL: 'bg-[var(--status-normal-bg)] text-[var(--status-normal-fg)] border-green-200',
}

const ICON: Record<RiskState, typeof AlertTriangle> = {
  CRITICAL: AlertTriangle,
  WATCH: Eye,
  SENSOR_FAULT: CircleHelp,
  RECOVERING: TrendingDown,
  NORMAL: CircleCheck,
}

/** Risk state = icon + text label + reserved status color (never color alone). */
export function StateBadge({
  state,
  size = 'sm',
  className,
}: {
  state: RiskState
  size?: 'sm' | 'lg'
  className?: string
}) {
  const Icon = ICON[state]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-md border font-semibold whitespace-nowrap',
        size === 'lg' ? 'px-2.5 py-1 text-sm' : 'px-2 py-0.5 text-xs',
        STYLE[state],
        className,
      )}
    >
      <Icon className={size === 'lg' ? 'size-4' : 'size-3.5'} aria-hidden="true" />
      {STATE_META[state].label}
    </span>
  )
}
