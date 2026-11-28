// Rider home: only the vehicles assigned to the signed-in rider, with their live condition.
// Advisory only: shows the risk engine's published state; it never controls the vehicle.
import { Link, useNavigate } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronRight, LogOut, Thermometer, BatteryMedium } from 'lucide-react'
import { api } from '@/api/endpoints'
import { Brand } from '@/components/Brand'
import { Spinner } from '@/components/common'
import { PackCells } from '@/components/fleet/PackCells'
import { StateBadge } from '@/components/StateBadge'
import { Card } from '@/components/ui/primitives'
import { age, clock, num } from '@/lib/format'
import { riderScreen } from '@/lib/rider'
import { cn } from '@/lib/utils'
import { useAuth } from '@/stores/auth'
import type { MyVehicle } from '@/types/contracts'

const RIDER_LINE: Record<string, string> = {
  critical: 'Stop safely and move away from the vehicle. Tap to confirm once stopped.',
  critical_acked: 'You confirmed you have stopped. Stay away until fleet support says otherwise.',
  advisory: 'Battery check recommended. Ride gently.',
  monitoring: 'Battery monitoring unavailable. Have the vehicle checked soon.',
  cleared: 'Earlier warning cleared.',
}

function VehicleCard({ v }: { v: MyVehicle }) {
  const s = v.summary
  const screen = riderScreen(v.rider_alert)
  const urgent = screen === 'critical'
  return (
    <Link to={`/rider/${encodeURIComponent(s.vehicle_id)}`} className="block focus-visible:outline-2 focus-visible:outline-ring">
      <Card
        className={cn(
          'p-4 transition-colors hover:bg-muted/40',
          urgent && 'border-[var(--status-critical-bg)] border-l-4',
        )}
      >
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">{s.vehicle_id}</h2>
          <StateBadge state={s.risk_state} />
          <ChevronRight className="ml-auto size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        {v.decision && (
          <div className="mt-3 flex items-center gap-3">
            <PackCells decision={v.decision} />
            <span className="text-xs text-muted-foreground">
              {s.localization.group_id ? `Problem area: ${s.localization.group_id}` : 'All cell groups'}
            </span>
          </div>
        )}
        <dl className="mt-3 grid grid-cols-3 gap-2 text-sm">
          <div>
            <dt className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <Thermometer className="size-3" aria-hidden="true" /> Hottest cell
            </dt>
            <dd className="tabular font-semibold">{num(s.max_cell_temp_c)} °C</dd>
          </div>
          <div>
            <dt className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <BatteryMedium className="size-3" aria-hidden="true" /> Charge
            </dt>
            <dd className="tabular font-semibold">{num(s.soc_pct, 0)}%</dd>
          </div>
          <div>
            <dt className="text-[11px] text-muted-foreground">Last update</dt>
            <dd className="tabular font-semibold">{age(s.last_packet_age_s)} ago</dd>
          </div>
        </dl>
        {screen !== 'quiet' && v.rider_alert && (
          <p
            className={cn(
              'mt-3 flex items-start gap-1.5 rounded-md px-2.5 py-2 text-sm',
              urgent
                ? 'bg-[var(--status-critical-bg)] font-semibold text-[var(--status-critical-fg)]'
                : 'bg-muted text-foreground',
            )}
          >
            {urgent && <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />}
            <span>
              {RIDER_LINE[screen]}
              <span className="ml-1 text-xs font-normal opacity-80">({clock(v.rider_alert.delivered_at)})</span>
            </span>
          </p>
        )}
      </Card>
    </Link>
  )
}

export function MyVehiclesPage() {
  const me = useAuth((s) => s.me)!
  const logout = useAuth((s) => s.logout)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['my-vehicles'], queryFn: api.myVehicles, refetchInterval: 3000 })

  const signOut = async () => {
    await logout()
    qc.clear()
    navigate('/login', { replace: true })
  }

  return (
    <div className="min-h-screen bg-muted">
      <header className="flex items-center gap-3 border-b bg-background px-4 py-3">
        <Brand compact />
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold">{me.display_name}</p>
          <p className="text-xs text-muted-foreground">Rider · {me.org_name}</p>
        </div>
        <button
          type="button"
          onClick={signOut}
          className="ml-auto inline-flex items-center gap-1 rounded-md px-2 py-1 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <LogOut className="size-4" aria-hidden="true" /> Sign out
        </button>
      </header>
      <main className="mx-auto grid max-w-xl gap-3 px-4 py-5">
        <div>
          <h1 className="text-lg font-semibold">My vehicles</h1>
          <p className="text-xs text-muted-foreground">
            Live battery condition of the vehicles assigned to you · synthetic data · advisory only
          </p>
        </div>
        {q.isPending ? (
          <Spinner />
        ) : q.isError ? (
          <p className="text-sm text-muted-foreground">Could not load your vehicles. Retrying…</p>
        ) : q.data.length === 0 ? (
          <Card className="p-6 text-center text-sm text-muted-foreground">
            No vehicle is assigned to you yet. Ask your fleet admin.
          </Card>
        ) : (
          q.data.map((v) => <VehicleCard key={v.summary.vehicle_id} v={v} />)
        )}
        <p className="text-center text-xs text-muted-foreground">
          Critical battery warnings also arrive by text message and as phone notifications. Smoke or fire? Move away and call 112.
        </p>
      </main>
    </div>
  )
}
