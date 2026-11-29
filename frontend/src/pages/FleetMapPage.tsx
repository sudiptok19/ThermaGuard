// Fleet map (Kolkata): live SIMULATED vehicle positions coloured by risk state, plus
// ILLUSTRATIVE charging stations. Refreshes every 2 s from /api/map. Never suggests taking a
// Critical vehicle to a charger.
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { MapContainer, Marker, Popup, TileLayer, useMap } from 'react-leaflet'
import { Crosshair, MapPin, Zap } from 'lucide-react'
import { api, type MapVehicle, type MapView } from '@/api/endpoints'
import { PageHeader, Spinner } from '@/components/common'
import { StateBadge } from '@/components/StateBadge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { STATE_META, num } from '@/lib/format'
import { cn } from '@/lib/utils'
import { STATE_PRIORITY, type RiskState } from '@/types/contracts'

// Dot colours: the reserved status palette (darker shades so a small dot reads on the map).
const DOT: Record<RiskState, string> = {
  CRITICAL: '#c42b2b',
  WATCH: '#d4920a',
  SENSOR_FAULT: '#5f6368',
  RECOVERING: '#1e3a8a',
  NORMAL: '#15803d',
}

function vehicleIcon(v: MapVehicle): L.DivIcon {
  const critical = v.risk_state === 'CRITICAL'
  return L.divIcon({
    className: '',
    iconSize: [0, 0],
    html: `<div class="tg-veh${critical ? ' tg-veh-critical' : ''}${v.stale ? ' tg-veh-stale' : ''}" style="--c:${DOT[v.risk_state]}">
      <span class="tg-veh-dot">${STATE_META[v.risk_state].icon}</span>
      <span class="tg-veh-label">${v.vehicle_id}</span></div>`,
  })
}

const stationIcon = L.divIcon({
  className: '',
  iconSize: [0, 0],
  html: `<div class="tg-station" title="Charging station (illustrative)"><svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="white" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></svg></div>`,
})

function km(a: [number, number], b: [number, number]): number {
  const r = Math.PI / 180
  const h =
    Math.sin(((b[0] - a[0]) * r) / 2) ** 2 +
    Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(((b[1] - a[1]) * r) / 2) ** 2
  return 6371 * 2 * Math.asin(Math.sqrt(h))
}

/** Pans the map to a vehicle when one is picked from the list. */
function FlyTo({ target }: { target: [number, number] | null }) {
  const map = useMap()
  useEffect(() => {
    if (target) map.flyTo(target, Math.max(map.getZoom(), 14), { duration: 0.8 })
  }, [target, map])
  return null
}

function VehiclePopup({ v, data }: { v: MapVehicle; data: MapView }) {
  const nearest = useMemo(() => {
    let best: { name: string; d: number } | null = null
    for (const s of data.stations) {
      const d = km([v.lat, v.lon], [s.lat, s.lon])
      if (!best || d < best.d) best = { name: s.name, d }
    }
    return best
  }, [v.lat, v.lon, data.stations])
  return (
    <div className="grid min-w-52 gap-1.5 text-xs">
      <div className="flex items-center gap-2">
        <strong className="text-sm">{v.vehicle_id}</strong>
        <StateBadge state={v.risk_state} />
      </div>
      <div className="text-muted-foreground">
        Score {v.risk_score}
        {v.group_id && ` · problem area ${v.group_id}`}
        {v.max_cell_temp_c != null && ` · hottest ${num(v.max_cell_temp_c)} °C`}
      </div>
      <div className="text-muted-foreground">
        {v.mode === 'riding' ? `Riding · ${num(v.speed_kmh, 0)} km/h` : v.place ?? v.mode}
        {v.stale && ' · position not updated recently'}
      </div>
      {v.risk_state === 'CRITICAL' ? (
        <div className="rounded bg-[var(--status-critical-bg)] px-2 py-1 font-semibold text-white">
          Keep the vehicle stopped and people away. Do not ride or charge it.
        </div>
      ) : (
        nearest && (
          <div className="text-muted-foreground">
            Nearest charging point: {nearest.name} ({nearest.d.toFixed(1)} km, illustrative)
          </div>
        )
      )}
      <Link to={`/vehicles/${encodeURIComponent(v.vehicle_id)}`} className="font-semibold text-primary hover:underline">
        Open vehicle →
      </Link>
    </div>
  )
}

export function FleetMapPage() {
  const q = useQuery({ queryKey: ['map'], queryFn: api.fleetMap, refetchInterval: 2000 })
  const [target, setTarget] = useState<[number, number] | null>(null)
  const [showStations, setShowStations] = useState(true)

  if (q.isPending) return <Spinner />
  if (q.isError) return <p className="text-sm text-muted-foreground">Could not load the map. Retrying…</p>
  const data = q.data
  const vehicles = [...data.vehicles].sort(
    (a, b) => STATE_PRIORITY[a.risk_state] - STATE_PRIORITY[b.risk_state] || a.vehicle_id.localeCompare(b.vehicle_id),
  )

  return (
    <div className="grid gap-4">
      <PageHeader
        title={`Fleet map · ${data.city.name}`}
        description="Live vehicle positions coloured by battery risk, with charging stations. Updates every 2 seconds."
        actions={
          <label className="inline-flex items-center gap-2 text-sm">
            <input type="checkbox" checked={showStations} onChange={(e) => setShowStations(e.target.checked)} />
            Charging stations
          </label>
        }
      />
      <div className="grid min-w-0 gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="min-w-0 overflow-hidden p-0">
          <div className="h-[560px] w-full">
            <MapContainer center={data.city.center} zoom={data.city.zoom} scrollWheelZoom className="h-full w-full">
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
                maxZoom={19}
                className="tg-tiles"
              />
              <FlyTo target={target} />
              {showStations &&
                data.stations.map((s) => (
                  <Marker key={s.station_id} position={[s.lat, s.lon]} icon={stationIcon}>
                    <Popup>
                      <div className="grid gap-1 text-xs">
                        <strong className="text-sm">{s.name}</strong>
                        <span>
                          {s.chargers} chargers · {s.area}
                        </span>
                        <span className="text-muted-foreground">Illustrative location for the demo, not a real station.</span>
                      </div>
                    </Popup>
                  </Marker>
                ))}
              {vehicles.map((v) => (
                <Marker
                  key={v.vehicle_id}
                  position={[v.lat, v.lon]}
                  icon={vehicleIcon(v)}
                  zIndexOffset={1000 - STATE_PRIORITY[v.risk_state] * 100}
                >
                  <Popup>
                    <VehiclePopup v={v} data={data} />
                  </Popup>
                </Marker>
              ))}
            </MapContainer>
          </div>
        </Card>

        <div className="grid min-w-0 content-start gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Vehicles</CardTitle>
              <p className="text-xs text-muted-foreground">Most urgent first. Click to locate.</p>
            </CardHeader>
            <CardContent className="grid gap-1.5">
              {vehicles.length === 0 && (
                <p className="text-sm text-muted-foreground">No positions yet. The simulator publishes every 2 s.</p>
              )}
              {vehicles.map((v) => (
                <button
                  key={v.vehicle_id}
                  type="button"
                  onClick={() => setTarget([v.lat, v.lon])}
                  className={cn(
                    'flex items-center gap-2 rounded-md border px-2.5 py-2 text-left text-sm hover:bg-muted',
                    v.risk_state === 'CRITICAL' && 'border-[var(--status-critical-bg)]',
                  )}
                >
                  <span className="font-semibold">{v.vehicle_id}</span>
                  <StateBadge state={v.risk_state} />
                  <span className="ml-auto truncate text-xs text-muted-foreground">
                    {v.mode === 'riding' ? `${num(v.speed_kmh, 0)} km/h` : v.mode}
                  </span>
                  <Crosshair className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                </button>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardContent className="grid gap-2 p-4 text-xs text-muted-foreground">
              <div className="flex flex-wrap gap-2">
                {(['CRITICAL', 'WATCH', 'SENSOR_FAULT', 'RECOVERING', 'NORMAL'] as RiskState[]).map((s) => (
                  <span key={s} className="inline-flex items-center gap-1">
                    <span className="size-2.5 rounded-full" style={{ background: DOT[s] }} /> {STATE_META[s].label}
                  </span>
                ))}
              </div>
              <span className="inline-flex items-center gap-1">
                <Zap className="size-3.5 text-sky-700" /> Charging station ({data.stations.length})
              </span>
              <p className="flex items-start gap-1">
                <MapPin className="mt-0.5 size-3 shrink-0" aria-hidden="true" /> {data.note}
              </p>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
