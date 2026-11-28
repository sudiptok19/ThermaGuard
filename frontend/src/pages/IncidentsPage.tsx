import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { CheckCheck, FileDown } from 'lucide-react'
import { api } from '@/api/endpoints'
import { DataTable } from '@/components/DataTable'
import { columnHelper } from '@/lib/table'
import { PageHeader, Spinner } from '@/components/common'
import { IncidentTimeline } from '@/components/IncidentTimeline'
import { StateBadge } from '@/components/StateBadge'
import { AckDialog } from '@/components/fleet/AckDialog'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/overlays'
import { Card, CardContent } from '@/components/ui/primitives'
import { ACTION_LABEL, STATE_META } from '@/lib/format'
import { hasRole, useAuth } from '@/stores/auth'
import { useLive } from '@/stores/live'
import type { Incident } from '@/types/contracts'

const fmt = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'medium' }) : '—'

const h = columnHelper<Incident>()
const columns = h.columns([
  h.accessor('peak_state', {
    header: 'Peak',
    cell: (c) => <StateBadge state={c.getValue()} />,
    sortFn: 'text',
  }),
  h.accessor('vehicle_id', { header: 'Vehicle', sortFn: 'alphanumeric' }),
  h.accessor('state', {
    header: 'Current state',
    cell: (c) => STATE_META[c.getValue()].label,
    sortFn: 'text',
  }),
  h.accessor('peak_score', { header: 'Peak score', meta: { align: 'right' }, sortFn: 'basic' }),
  h.accessor('localization_group_id', {
    header: 'Group',
    cell: (c) => c.getValue() ?? '—',
  }),
  h.accessor('opened_at', { header: 'Opened', cell: (c) => fmt(c.getValue()), sortFn: 'text' }),
  h.accessor((r) => (r.closed_at ? 'Closed' : 'Open'), {
    id: 'status',
    header: 'Status',
    cell: (c) => (c.getValue() === 'Open' ? <strong>Open</strong> : <span className="text-muted-foreground">Closed</span>),
  }),
  h.accessor((r) => r.acknowledged_by ?? '', {
    id: 'ack',
    header: 'Acknowledged by',
    cell: (c) =>
      c.getValue() ? (
        <span className="inline-flex items-center gap-1">
          <CheckCheck className="size-3.5 text-muted-foreground" />
          {c.getValue()}
        </span>
      ) : (
        <span className="text-muted-foreground">—</span>
      ),
  }),
])

const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'open', label: 'Open' },
  { key: 'closed', label: 'Closed' },
] as const

function IncidentDialog({ incident, onClose }: { incident: Incident; onClose: () => void }) {
  const me = useAuth((s) => s.me)
  const detail = useQuery({
    queryKey: ['incident', incident.incident_id],
    queryFn: () => api.incident(incident.incident_id),
  })
  const inc = detail.data?.incident ?? incident
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <StateBadge state={inc.peak_state} /> {inc.vehicle_id} · {inc.incident_id}
          </DialogTitle>
          <DialogDescription>
            Opened {fmt(inc.opened_at)} · {inc.closed_at ? `closed ${fmt(inc.closed_at)}` : 'open'} ·
            peak score {inc.peak_score} · {inc.localization_basis}
          </DialogDescription>
        </DialogHeader>
        <div className="rounded-lg border bg-muted/50 p-3 text-sm">
          <strong>Recommended:</strong> {ACTION_LABEL[inc.recommended_action]}
        </div>
        {inc.evidence.length > 0 && (
          <div>
            <h4 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              Evidence at peak
            </h4>
            <ul className="grid gap-1 text-sm">
              {inc.evidence.map((e) => (
                <li key={e.signal}>
                  <span className="tabular font-semibold">+{e.contribution}</span> {e.description}
                </li>
              ))}
            </ul>
          </div>
        )}
        <div>
          <h4 className="mb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Audit trail
          </h4>
          {detail.data ? <IncidentTimeline events={detail.data.events} /> : <Spinner />}
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <div className="flex gap-2">
            <Button variant="outline" asChild>
              <Link to={`/vehicles/${encodeURIComponent(inc.vehicle_id)}`}>Open vehicle</Link>
            </Button>
            <Button variant="outline" asChild>
              <a href={api.incidentReportUrl(inc.incident_id)} download>
                <FileDown /> PDF report
              </a>
            </Button>
          </div>
          {!inc.closed_at && !inc.acknowledged_by && hasRole(me, 'operator') && <AckDialog incident={inc} size="default" />}
        </div>
      </DialogContent>
    </Dialog>
  )
}

export function IncidentsPage() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]['key']>('all')
  const [selected, setSelected] = useState<Incident | null>(null)
  const liveEvents = useLive((s) => s.alerts.length)
  const q = useQuery({
    queryKey: ['incidents', { filter }, liveEvents],
    queryFn: () => api.incidents({ open: filter === 'all' ? undefined : filter === 'open', limit: 500 }),
  })

  return (
    <>
      <PageHeader
        title="Incidents"
        description="Every Watch, Critical and sensor-fault episode, with its full audit trail."
      />
      <Card>
        <CardContent className="pt-4">
          {q.isLoading ? (
            <Spinner />
          ) : (
            <DataTable
              ariaLabel="Incident history"
              columns={columns}
              data={q.data ?? []}
              getRowId={(r) => r.incident_id}
              initialSorting={[{ id: 'opened_at', desc: true }]}
              searchPlaceholder="Search incidents…"
              onRowClick={setSelected}
              emptyText="No incidents for this filter."
              toolbar={
                <div className="flex gap-1" role="group" aria-label="Status filter">
                  {FILTERS.map((f) => (
                    <Button
                      key={f.key}
                      size="sm"
                      variant={filter === f.key ? 'default' : 'outline'}
                      aria-pressed={filter === f.key}
                      onClick={() => setFilter(f.key)}
                    >
                      {f.label}
                    </Button>
                  ))}
                </div>
              }
            />
          )}
        </CardContent>
      </Card>
      {selected && <IncidentDialog incident={selected} onClose={() => setSelected(null)} />}
    </>
  )
}
