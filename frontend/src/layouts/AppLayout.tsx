import { useEffect } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import {
  Bike,
  ChevronDown,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Map as MapIcon,
  Siren,
  UserCog,
  Users,
  Workflow,
} from 'lucide-react'
import { Brand } from '@/components/Brand'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/primitives'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/overlays'
import { useLiveSocket } from '@/hooks/useLiveSocket'
import { hasRole, useAuth } from '@/stores/auth'
import { discoverFeatures, useCapabilities } from '@/stores/capabilities'
import { useLive } from '@/stores/live'
import { cn } from '@/lib/utils'

function NavItem({
  to,
  icon: Icon,
  label,
  count,
}: {
  to: string
  icon: typeof LayoutDashboard
  label: string
  count?: number
}) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          'flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors',
          isActive
            ? 'bg-accent text-accent-foreground'
            : 'text-muted-foreground hover:bg-muted hover:text-foreground',
        )
      }
    >
      <Icon className="size-4" aria-hidden="true" />
      <span className="flex-1">{label}</span>
      {!!count && (
        <span className="rounded-full bg-[var(--status-critical-bg)] px-1.5 text-[11px] font-semibold text-white">
          {count}
        </span>
      )}
    </NavLink>
  )
}

function LiveIndicator() {
  const socket = useLive((s) => s.socket)
  const map = {
    open: ['bg-green-600', 'Live'],
    connecting: ['bg-amber-500', 'Connecting…'],
    closed: ['bg-red-600', 'Reconnecting…'],
    idle: ['bg-gray-400', 'Offline'],
  } as const
  const [dot, label] = map[socket]
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs text-muted-foreground" aria-live="polite">
      <span className={cn('size-2 rounded-full', dot)} aria-hidden="true" />
      {label}
    </span>
  )
}

export function AppLayout() {
  useLiveSocket()
  const location = useLocation()
  const me = useAuth((s) => s.me)!
  const logout = useAuth((s) => s.logout)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const openIncidents = useLive(
    (s) => Object.values(s.incidents).filter((i) => i.closed_at === null).length,
  )
  const isAdmin = hasRole(me, 'admin')
  const caps = useCapabilities((s) => s.caps)
  const source = useCapabilities((s) => s.source)
  useEffect(() => {
    void discoverFeatures(isAdmin)
  }, [isAdmin])
  const showAdmin = isAdmin && (caps.userAdmin || caps.apiKeys)

  const signOut = async () => {
    await logout()
    qc.clear()
    navigate('/login', { replace: true })
  }

  const nav = (
    <>
      <NavItem to="/fleet" icon={LayoutDashboard} label="Fleet overview" />
      {caps.incidents && (
        <NavItem to="/incidents" icon={Siren} label="Incidents" count={openIncidents} />
      )}
      {caps.auth && <NavItem to="/map" icon={MapIcon} label="Fleet map" />}
      {caps.auth && <NavItem to="/pipeline" icon={Workflow} label="Live pipeline" />}
      {hasRole(me, 'operator') && caps.auth && <NavItem to="/riders" icon={Bike} label="Riders" />}
      {showAdmin && (
        <>
          <div className="mt-4 mb-1 hidden px-3 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase md:block">
            Administration
          </div>
          {caps.userAdmin && <NavItem to="/admin/users" icon={Users} label="Users & roles" />}
          {caps.apiKeys && <NavItem to="/admin/api-keys" icon={KeyRound} label="API keys" />}
        </>
      )}
    </>
  )

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r bg-background p-4 md:flex">
        <Brand />
        <div className="mt-5 rounded-lg border bg-muted px-3 py-2">
          <div className="text-[11px] text-muted-foreground">Organization</div>
          <div className="truncate text-sm font-medium" title={me.org_name}>
            {me.org_name}
          </div>
        </div>
        <nav className="mt-4 flex flex-col gap-1" aria-label="Main">
          {nav}
        </nav>
        <p className="mt-auto text-[11px] leading-snug text-muted-foreground">
          Advisory decision support. Not a certified safety system — the vehicle BMS retains
          authority.
        </p>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b bg-background/95 px-4 py-2.5 backdrop-blur md:px-6">
          <div className="md:hidden">
            <Brand compact />
          </div>
          <div className="hidden text-xs text-muted-foreground sm:block">
            Synthetic demo data · illustrative thresholds
          </div>
          <div className="ml-auto flex items-center gap-2">
            <LiveIndicator />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="sm" className="gap-2">
                  <span className="grid size-7 place-items-center rounded-full bg-accent text-xs font-semibold text-accent-foreground">
                    {me.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <span className="hidden max-w-40 truncate sm:inline">{me.display_name}</span>
                  <ChevronDown className="opacity-60" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60">
                <DropdownMenuLabel>
                  <div className="truncate text-sm font-medium text-foreground">{me.display_name}</div>
                  <div className="truncate">{me.email}</div>
                  <Badge variant="secondary" className="mt-1.5 capitalize">
                    {me.role}
                  </Badge>
                </DropdownMenuLabel>
                {caps.auth ? (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem onSelect={() => navigate('/change-password')}>
                      <UserCog /> Change password
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => void signOut()}>
                      <LogOut /> Sign out
                    </DropdownMenuItem>
                  </>
                ) : (
                  <p className="px-2 pb-1.5 text-xs text-muted-foreground">
                    This backend has no sign-in; everyone shares this local view.
                  </p>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        <nav className="flex gap-1 overflow-x-auto border-b bg-background px-3 py-2 md:hidden" aria-label="Main">
          {nav}
        </nav>
        {source === 'demo' && (
          <div
            role="note"
            className="border-b border-amber-300 bg-amber-50 px-4 py-2 text-xs text-amber-950 md:px-6"
          >
            <strong>Offline demo playback.</strong> Recorded synthetic telemetry and decisions are
            replayed in the browser. No backend or Condense pipeline is connected; actions here
            are not saved.
          </div>
        )}
        <main className="mx-auto w-full max-w-[1400px] min-w-0 flex-1 p-4 md:p-6">
          {/* keyed on the path so each page fades in on navigation */}
          <div key={location.pathname} className="tg-page">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
