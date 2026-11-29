import { PageHeader } from '@/components/common'
import { AlertsPanel } from '@/components/fleet/AlertsPanel'
import { FleetHero } from '@/components/fleet/FleetHero'
import { FleetTable } from '@/components/fleet/FleetTable'
import { ScenarioBar } from '@/components/fleet/ScenarioBar'
import { SystemHealthCard } from '@/components/fleet/SystemHealthCard'
import { VehicleCards } from '@/components/fleet/VehicleCards'
import { hasRole, useAuth } from '@/stores/auth'
import { useCapabilities } from '@/stores/capabilities'

export function FleetPage() {
  const me = useAuth((s) => s.me)!
  const caps = useCapabilities((s) => s.caps)
  return (
    <>
      <PageHeader title="Fleet overview" description={`${me.org_name} · live battery thermal-risk monitoring`} />
      <div className="grid grid-cols-1 min-w-0 gap-5 [&>*]:min-w-0">
        <FleetHero />
        {hasRole(me, 'admin') && caps.simulation && <ScenarioBar />}
        <div className="grid grid-cols-1 min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_360px] [&>*]:min-w-0">
          <section aria-labelledby="fleet-glance" className="grid min-w-0 gap-3">
            <div className="flex items-baseline justify-between">
              <h2 id="fleet-glance" className="text-sm font-semibold tracking-tight">
                Fleet at a glance · most urgent first
              </h2>
              <span className="text-xs text-muted-foreground">click a vehicle for its evidence</span>
            </div>
            <VehicleCards />
          </section>
          <div className="grid grid-cols-1 min-w-0 gap-4 [&>*]:min-w-0">
            <AlertsPanel />
            <SystemHealthCard />
          </div>
        </div>
        <FleetTable />
      </div>
    </>
  )
}
