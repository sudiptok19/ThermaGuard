import { PageHeader } from '@/components/common'
import { AlertsPanel } from '@/components/fleet/AlertsPanel'
import { FleetSummary } from '@/components/fleet/FleetSummary'
import { FleetTable } from '@/components/fleet/FleetTable'
import { ScenarioBar } from '@/components/fleet/ScenarioBar'
import { SystemHealthCard } from '@/components/fleet/SystemHealthCard'
import { hasRole, useAuth } from '@/stores/auth'
import { useCapabilities } from '@/stores/capabilities'

export function FleetPage() {
  const me = useAuth((s) => s.me)!
  const caps = useCapabilities((s) => s.caps)
  return (
    <>
      <PageHeader
        title="Fleet overview"
        description={`${me.org_name} · live battery thermal-risk monitoring`}
      />
      <div className="grid grid-cols-1 min-w-0 gap-4 [&>*]:min-w-0">
        <FleetSummary />
        {hasRole(me, 'admin') && caps.simulation && <ScenarioBar />}
        <div className="grid grid-cols-1 min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px] [&>*]:min-w-0">
          <FleetTable />
          <div className="grid grid-cols-1 min-w-0 gap-4 [&>*]:min-w-0">
            <AlertsPanel />
            <SystemHealthCard />
          </div>
        </div>
      </div>
    </>
  )
}
