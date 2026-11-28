import { cellLabel, packCells, packSummary, type CellStatus } from '@/lib/pack'
import type { RiskDecision } from '@/types/contracts'
import { cn } from '@/lib/utils'

// Reserved status colors only (never the brand emerald). The row's StateBadge carries the
// text label; this is a compact visual of WHERE in the pack the problem is.
const CELL: Record<CellStatus, string> = {
  normal: 'bg-[var(--status-normal-bg)] border-green-400',
  watch: 'bg-[var(--status-watch-bg)] border-[var(--status-watch-bg)]',
  critical: 'bg-[var(--status-critical-bg)] border-[var(--status-critical-bg)]',
  recovering: 'bg-[var(--status-recovering-bg)] border-blue-300',
  unknown: 'bg-[var(--status-unknown-bg)]/25 border-[var(--status-unknown-bg)]/40',
}

/** Tiny battery outline with one cell per cell group (G1…Gn). */
export function PackCells({ decision, className }: { decision: RiskDecision; className?: string }) {
  const cells = packCells(decision)
  return (
    <span
      role="img"
      aria-label={packSummary(cells)}
      title={cells.map(cellLabel).join('\n')}
      className={cn('inline-flex items-center', className)}
    >
      <span className="inline-flex gap-[3px] rounded-[4px] border border-border bg-card p-[2px]">
        {cells.map((c) => (
          <span
            key={c.group}
            data-status={c.status}
            className={cn('block h-3 w-2 rounded-[2px] border', CELL[c.status])}
          />
        ))}
      </span>
      <span aria-hidden="true" className="ml-px h-1.5 w-[2px] rounded-r-sm bg-border" />
    </span>
  )
}
