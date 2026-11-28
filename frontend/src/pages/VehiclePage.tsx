import { useEffect, useMemo } from 'react'
import { Link, useParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, FileDown, Siren, Smartphone } from 'lucide-react'
import { api } from '@/api/endpoints'
import { Spinner } from '@/components/common'
import { EvidencePanel } from '@/components/EvidencePanel'
import { IncidentTimeline } from '@/components/IncidentTimeline'
import { BriefingCard } from '@/components/BriefingCard'
import { RiderStatus } from '@/components/RiderStatus'
import { StateBadge } from '@/components/StateBadge'
import { TimeSeriesChart, type Row, type Series, type ThemeToken } from '@/components/TimeSeriesChart'
import { AckDialog } from '@/components/fleet/AckDialog'
import { ScenarioBar } from '@/components/fleet/ScenarioBar'
import { Badge, Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { ACTION_LABEL, groupLabel, num, signed } from '@/lib/format'
import { cn } from '@/lib/utils'
import { hasRole, useAuth } from '@/stores/auth'
import { useCapabilities } from '@/stores/capabilities'
import { HISTORY_SECONDS, useLive } from '@/stores/live'

const GROUP_TOKENS: ThemeToken[] = ['--series-1', '--series-2', '--series-3', '--series-4']

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border bg-background px-3 py-2">
      <div className="text-[11px] text-muted-foreground">{label}</div>
      <div className="tabular text-sm font-semibold">{value}</div>
    </div>
  )
}

export function VehiclePage() {
  const { vehicleId = '' } = useParams()
  const me = useAuth((s) => s.me)!
  const caps = useCapabilities((s) => s.caps)
  const d = useLive((s) => s.decisions[vehicleId])
  const history = useLive((s) => s.history[vehicleId])
  const setHistory = useLive((s) => s.setHistory)
  const openIncident = useLive((s) =>
    Object.values(s.incidents).find((i) => i.vehicle_id === vehicleId && i.closed_at === null),
  )
  const alertsForVehicle = useLive((s) => s.alerts.filter((a) => a.incident.vehicle_id === vehicleId).length)

  const cfg = useQuery({
    queryKey: ['config'],
    queryFn: api.config,
    staleTime: Infinity,
    enabled: caps.config,
  })
  const hist = useQuery({
    queryKey: ['history', vehicleId],
    queryFn: () => api.history(vehicleId, HISTORY_SECONDS),
    retry: false,
    enabled: caps.history,
  })
  useEffect(() => {
    if (hist.data) setHistory(vehicleId, hist.data)
    // Without a history endpoint, charts still fill from the live stream.
    else if (!caps.history || hist.isError) setHistory(vehicleId, [])
  }, [hist.data, hist.isError, caps.history, vehicleId, setHistory])

  const incidents = useQuery({
    queryKey: ['incidents', { vehicle_id: vehicleId }, alertsForVehicle],
    queryFn: () => api.incidents({ vehicle_id: vehicleId, limit: 10 }),
    enabled: caps.incidents,
  })
  const latest = incidents.data?.[0]
  const detail = useQuery({
    queryKey: ['incident', latest?.incident_id, alertsForVehicle],
    queryFn: () => api.incident(latest!.incident_id),
    enabled: !!latest,
  })

  const nGroups = d?.features?.group_temps_c?.length ?? 0
  const groupSeries: Series[] = useMemo(
    () =>
      Array.from({ length: nGroups }, (_, i) => ({
        key: `g${i}`,
        label: groupLabel(i),
        color: GROUP_TOKENS[i % GROUP_TOKENS.length],
      })),
    [nGroups],
  )
  const rows = useMemo(() => {
    const temp: Row[] = []
    const volt: Row[] = []
    const score: Row[] = []
    const current: Row[] = []
    for (const p of history ?? []) {
      const t = Date.parse(p.t)
      const tr: Row = { t, ambient: p.ambient_temp_c }
      const vr: Row = { t }
      p.group_temps_c?.forEach((v, i) => (tr[`g${i}`] = v))
      p.voltage_residuals_v?.forEach((v, i) => (vr[`g${i}`] = v === null ? null : v * 1000))
      temp.push(tr)
      volt.push(vr)
      score.push({ t, score: p.risk_score })
      current.push({ t, current: p.current_a })
    }
    return { temp, volt, score, current }
  }, [history])

  // "Not found" only if the backend says so AND the live stream has nothing for it.
  if (!d && hist.isError && (hist.error as { status?: number }).status === 404) {
    return (
      <div className="mx-auto mt-16 max-w-md text-center">
        <h1 className="text-lg font-semibold">Vehicle not found</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {vehicleId} isn't part of your organization's fleet ({me.org_name}), or hasn't sent telemetry yet.
        </p>
        <Link to="/fleet" className="mt-4 inline-block text-sm text-primary hover:underline">
          Back to fleet overview
        </Link>
      </div>
    )
  }
  if (!d) return <Spinner label={`Waiting for ${vehicleId}…`} />

  const f = d.features
  const warn = cfg.data?.rules.high_absolute_temperature.warning_band_c
  const vdev = cfg.data ? cfg.data.rules.voltage_outlier.deviation_v * 1000 : undefined
  const urgent = d.risk_state === 'CRITICAL'
  const actionTone =
    d.risk_state === 'CRITICAL'
      ? 'border-l-[var(--status-critical-bg)]'
      : d.risk_state === 'WATCH'
        ? 'border-l-[var(--status-watch-bg)]'
        : d.risk_state === 'SENSOR_FAULT'
          ? 'border-l-[var(--status-unknown-bg)]'
          : 'border-l-border'

  return (
    <div className="grid grid-cols-1 min-w-0 gap-4 [&>*]:min-w-0">
      <Link to="/fleet" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" /> Fleet overview
      </Link>

      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="mr-1 text-xl font-semibold">{vehicleId}</h1>
          <StateBadge state={d.risk_state} size="lg" />
          <Badge variant="secondary">Score {d.risk_score}</Badge>
          <Badge variant="secondary">Confidence {d.confidence}</Badge>
          <Badge variant="secondary">Data quality {d.data_quality}</Badge>
          <Badge variant="outline" title={d.localization.basis}>
            {d.localization.group_id ? `Localized: ${d.localization.group_id}` : d.localization.basis}
          </Badge>
          {d.synthetic && <Badge variant="outline">Synthetic</Badge>}
          {caps.incidents && openIncident && !openIncident.acknowledged_by && hasRole(me, 'operator') && (
            <span className="ml-auto">
              <AckDialog incident={openIncident} size="default" />
            </span>
          )}
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <Kpi label="Hottest / coolest" value={`${num(f?.max_cell_temp_c)} / ${num(f?.min_cell_temp_c)} °C`} />
          <Kpi label="Spread ΔT" value={`${num(f?.temp_spread_c)} °C`} />
          <Kpi label="Slope dT/dt" value={`${signed(f?.temp_slope_c_per_min)} °C/min`} />
          <Kpi
            label="Max voltage deviation"
            value={f?.max_voltage_residual_v != null ? `${Math.round(f.max_voltage_residual_v * 1000)} mV` : '—'}
          />
          <Kpi label="Current · mode" value={`${num(f?.current_a)} A · ${f?.charging ? 'charging' : f?.idle ? 'idle' : 'riding'}`} />
          <Kpi label="SoC · ambient" value={`${num(f?.soc_pct, 0)}% · ${num(f?.ambient_temp_c)} °C`} />
        </div>
        <div className={cn('mt-3 rounded-lg border border-l-4 bg-background p-3', actionTone)}>
          <div className="flex items-center gap-2 text-sm font-semibold">
            {urgent && <Siren className="size-4 text-[var(--status-critical-bg)]" aria-hidden="true" />}
            Recommended: {ACTION_LABEL[d.recommended_action]}
          </div>
          <p className="mt-1 text-xs text-muted-foreground">{d.explanation}</p>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          {openIncident && <RiderStatus incident={openIncident} />}
          <Link
            to={`/rider/${encodeURIComponent(vehicleId)}`}
            target="_blank"
            rel="noopener"
            className="ml-auto inline-flex items-center gap-1 text-xs text-primary hover:underline"
          >
            <Smartphone className="size-3.5" aria-hidden="true" /> Rider app (simulated)
          </Link>
        </div>
      </Card>

      <div className="grid grid-cols-1 min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px] [&>*]:min-w-0">
        <div className="grid grid-cols-1 min-w-0 gap-4 [&>*]:min-w-0">
          <Card>
            <CardHeader>
              <CardTitle>Why the system believes this</CardTitle>
            </CardHeader>
            <CardContent>
              <EvidencePanel decision={d} />
            </CardContent>
          </Card>
          <div className="grid grid-cols-1 min-w-0 gap-4 lg:grid-cols-2 [&>*]:min-w-0">
            <TimeSeriesChart
              title="Cell-group temperature"
              subtitle={`°C · last ${HISTORY_SECONDS / 60} min · synthetic`}
              data={rows.temp}
              series={[...groupSeries, { key: 'ambient', label: 'Ambient', color: '--text-muted', width: 1 }]}
              unit="°C"
              minSpan={10}
              refLines={warn !== undefined ? [{ y: warn, label: `${warn} °C warning band (illustrative)` }] : []}
            />
            <TimeSeriesChart
              title="Cell voltage deviation from peers"
              subtitle="mV vs. median of the other groups"
              data={rows.volt}
              series={groupSeries}
              unit="mV"
              digits={0}
              minSpan={60}
              refLines={vdev !== undefined ? [{ y: -vdev, label: `−${vdev.toFixed(0)} mV threshold (illustrative)` }] : []}
            />
            <TimeSeriesChart
              title="Risk score"
              subtitle="explainable rule points"
              data={rows.score}
              series={[{ key: 'score', label: 'Score', color: '--ink-line' }]}
              unit="pts"
              digits={0}
              yDomain={[0, 100]}
              refLines={
                cfg.data
                  ? [
                      { y: cfg.data.score_bands.watch, label: `Watch ${cfg.data.score_bands.watch}` },
                      { y: cfg.data.score_bands.critical, label: `Critical ${cfg.data.score_bands.critical}` },
                    ]
                  : []
              }
            />
            <TimeSeriesChart
              title="Pack current"
              subtitle="A · + discharge / − charging"
              data={rows.current}
              series={[{ key: 'current', label: 'Current', color: '--ink-line' }]}
              unit="A"
              minSpan={10}
            />
          </div>
        </div>
        <div className="grid grid-cols-1 min-w-0 gap-4 [&>*]:min-w-0">
          {hasRole(me, 'admin') && caps.simulation && <ScenarioBar defaultVehicle={vehicleId} />}
          {caps.incidents && (
          <Card>
            <CardHeader>
              <CardTitle>Incident timeline</CardTitle>
              {latest && (
                <p className="text-xs text-muted-foreground">
                  {latest.incident_id} · {latest.closed_at ? 'closed' : 'open'}
                  {(incidents.data?.length ?? 0) > 1 && ` · ${incidents.data!.length} incidents total`}
                </p>
              )}
              {latest && (
                <a
                  href={api.incidentReportUrl(latest.incident_id)}
                  download
                  className="mt-1 inline-flex w-fit items-center gap-1 text-xs text-primary hover:underline"
                >
                  <FileDown className="size-3.5" aria-hidden="true" /> Download PDF report
                </a>
              )}
            </CardHeader>
            <CardContent>
              {!latest ? (
                <p className="text-sm text-muted-foreground">No incidents recorded for this vehicle.</p>
              ) : detail.data ? (
                <IncidentTimeline events={detail.data.events} />
              ) : (
                <Spinner />
              )}
            </CardContent>
          </Card>
          )}
          {caps.incidents && latest && (
            <BriefingCard incidentId={latest.incident_id} canGenerate={hasRole(me, 'operator')} />
          )}
        </div>
      </div>
    </div>
  )
}
