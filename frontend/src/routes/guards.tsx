import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { PlugZap, ServerOff, ShieldAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { FullPageSpinner } from '@/components/common'
import { hasRole, useAuth } from '@/stores/auth'
import { useCapabilities, type Capabilities } from '@/stores/capabilities'
import type { Role } from '@/types/contracts'

/** Signed-in users only; a pending temporary password forces /change-password first. */
export function RequireAuth({
  children,
  allowPendingPassword = false,
}: {
  children: ReactNode
  allowPendingPassword?: boolean
}) {
  const { status, me } = useAuth()
  const location = useLocation()
  if (status === 'unknown') return <FullPageSpinner />
  if (status === 'unreachable') return <BackendUnreachable />
  if (status === 'anonymous' || !me) {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  if (me.must_change_password && !allowPendingPassword) {
    return <Navigate to="/change-password" replace />
  }
  return <>{children}</>
}

function BackendUnreachable() {
  return (
    <div className="mx-auto mt-24 max-w-md px-4 text-center">
      <ServerOff className="mx-auto size-8 text-muted-foreground" />
      <h1 className="mt-3 text-lg font-semibold">Can't reach the ThermaGuard backend</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        The dashboard is running, but its API isn't answering. Check that the backend is started, then retry.
      </p>
      <div className="mt-5 flex justify-center gap-2">
        <Button onClick={() => void useAuth.getState().bootstrap()}>Retry</Button>
        <Button variant="outline" asChild>
          <a href="/?demo=1">Open offline demo</a>
        </Button>
      </div>
    </div>
  )
}

/** Riders have their own pages; the staff dashboard sends them there. */
export function RequireStaff({ children }: { children: ReactNode }) {
  const me = useAuth((s) => s.me)
  if (me?.role === 'rider') return <Navigate to="/my" replace />
  return <>{children}</>
}

/** UI-level role gate. The backend enforces the same rule; this only avoids dead ends. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const me = useAuth((s) => s.me)
  if (!hasRole(me, role)) {
    return (
      <div className="mx-auto mt-16 max-w-md text-center">
        <ShieldAlert className="mx-auto size-8 text-muted-foreground" />
        <h1 className="mt-3 text-lg font-semibold">You don't have access to this page</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          It requires the <strong>{role}</strong> role. Ask an administrator in your organization.
        </p>
      </div>
    )
  }
  return <>{children}</>
}

/** Hide pages for features the connected backend doesn't provide (no broken screens). */
export function RequireCapability({
  feature,
  label,
  children,
}: {
  feature: keyof Capabilities
  label: string
  children: ReactNode
}) {
  const available = useCapabilities((s) => s.caps[feature])
  if (!available) {
    return (
      <div className="mx-auto mt-16 max-w-md text-center">
        <PlugZap className="mx-auto size-8 text-muted-foreground" />
        <h1 className="mt-3 text-lg font-semibold">{label} isn't available</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          The connected backend doesn't provide this feature yet.
        </p>
      </div>
    )
  }
  return <>{children}</>
}
