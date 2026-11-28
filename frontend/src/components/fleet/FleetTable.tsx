import { useMemo } from 'react'
import { useNavigate } from 'react-router'
import { CheckCheck } from 'lucide-react'
import { DataTable } from '@/components/DataTable'
import { columnHelper } from '@/lib/table'
import { StateBadge } from '@/components/StateBadge'
import { PackCells } from '@/components/fleet/PackCells'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { fleetRows, type FleetRow } from '@/lib/fleetRows'
import { age, num, signed } from '@/lib/format'
import { useNow } from '@/lib/useNow'
import { useLive } from '@/stores/live'
import { STATE_PRIORITY } from '@/types/contracts'

const h = columnHelper<FleetRow & { ageS: number | null }>()

const columns = h.columns([
  h.accessor((r) => STATE_PRIORITY[r.decision.risk_state] * 1000 - r.decision.risk_score, {
    id: 'state',
    header: 'State',
    cell: (c) => <StateBadge state={c.row.original.decision.risk_state} />,
    sortFn: 'basic',
  }),
  h.accessor('vehicleId', {
    header: 'Vehicle',
    cell: (c) => (
      <span className="font-medium">
        {c.getValue()}
        {c.row.original.decision.localization.group_id && (
          <span className="text-muted-foreground"> · {c.row.original.decision.localization.group_id}</span>
        )}
      </span>
    ),
    sortFn: 'alphanumeric',
  }),
  h.display({
    id: 'pack',
    header: 'Pack',
    cell: (c) => <PackCells decision={c.row.original.decision} />,
  }),
  h.accessor((r) => r.decision.risk_score, { id: 'score', header: 'Score', meta: { align: 'right' }, sortFn: 'basic' }),
  h.accessor((r) => r.decision.features?.max_cell_temp_c ?? null, {
    id: 'max',
    header: 'Max °C',
    meta: { align: 'right' },
    cell: (c) => num(c.getValue() as number | null),
    sortFn: 'basic',
  }),
  h.accessor((r) => r.decision.features?.temp_spread_c ?? null, {
    id: 'spread',
    header: 'ΔT °C',
    meta: { align: 'right' },
    cell: (c) => num(c.getValue() as number | null),
    sortFn: 'basic',
  }),
  h.accessor((r) => r.decision.features?.temp_slope_c_per_min ?? null, {
    id: 'slope',
    header: 'dT/dt °C/min',
    meta: { align: 'right' },
    cell: (c) => signed(c.getValue() as number | null),
    sortFn: 'basic',
  }),
  h.accessor((r) => r.decision.features?.soc_pct ?? null, {
    id: 'soc',
    header: 'SoC',
    meta: { align: 'right' },
    cell: (c) => {
      const v = c.getValue() as number | null
      return v === null ? '—' : `${num(v, 0)}%`
    },
    sortFn: 'basic',
  }),
  h.accessor('ageS', {
    header: 'Last packet',
    meta: { align: 'right' },
    cell: (c) => age(c.getValue()),
    sortFn: 'basic',
  }),
  h.accessor((r) => (r.incident ? (r.incident.acknowledged_by ? 'acknowledged' : 'open') : ''), {
    id: 'incident',
    header: 'Incident',
    cell: (c) => {
      const inc = c.row.original.incident
      if (!inc) return <span className="text-muted-foreground">—</span>
      return inc.acknowledged_by ? (
        <span className="inline-flex items-center gap-1 text-muted-foreground">
          <CheckCheck className="size-3.5" /> Acknowledged
        </span>
      ) : (
        <span className="font-semibold">Open</span>
      )
    },
  }),
])

export function FleetTable() {
  const decisions = useLive((s) => s.decisions)
  const incidents = useLive((s) => s.incidents)
  const now = useNow()
  const navigate = useNavigate()
  const data = useMemo(
    () =>
      fleetRows(decisions, incidents).map((r) => ({
        ...r,
        ageS: r.lastEventMs !== null ? Math.max(0, (now - r.lastEventMs) / 1000) : null,
      })),
    [decisions, incidents, now],
  )
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>Fleet · most urgent first</CardTitle>
        <span className="text-xs text-muted-foreground">{data.length} vehicles · synthetic</span>
      </CardHeader>
      <CardContent>
        <DataTable
          ariaLabel="Fleet vehicles"
          columns={columns}
          data={data}
          getRowId={(r) => r.vehicleId}
          initialSorting={[{ id: 'state', desc: false }]}
          searchPlaceholder="Search vehicles…"
          onRowClick={(r) => navigate(`/vehicles/${encodeURIComponent(r.vehicleId)}`)}
          emptyText="Waiting for telemetry from your organization's vehicles…"
        />
      </CardContent>
    </Card>
  )
}
