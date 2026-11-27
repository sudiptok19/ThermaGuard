// What the connected backend supports. The dashboard adapts instead of breaking when a
// backend (e.g. one built under time pressure) implements only part of the API.
//
// Discovery: GET /api/capabilities if the backend declares it (preferred), otherwise probe
// the individual endpoints. 404 / 405 / 501 => not available. 401 / 403 => exists.
import { create } from 'zustand'

export interface Capabilities {
  auth: boolean // /api/auth/* (if false: no login, local operator)
  userAdmin: boolean // /api/users
  apiKeys: boolean // /api/api-keys
  simulation: boolean // /api/scenarios (fault injection)
  incidents: boolean // /api/incidents (+ ack)
  history: boolean // /api/vehicles/{id}/history
  config: boolean // /api/config (chart reference lines)
}

export type DiscoverySource = 'pending' | 'declared' | 'probed' | 'demo'

export const ALL_CAPABILITIES: Capabilities = {
  auth: true,
  userAdmin: true,
  apiKeys: true,
  simulation: true,
  incidents: true,
  history: true,
  config: true,
}

interface CapState {
  caps: Capabilities
  source: DiscoverySource
  streamMode: string | null
  set: (caps: Partial<Capabilities>, source: DiscoverySource, streamMode?: string | null) => void
}

export const useCapabilities = create<CapState>((set) => ({
  // Optimistic default: a full backend. Discovery narrows it.
  caps: ALL_CAPABILITIES,
  source: 'pending',
  streamMode: null,
  set: (caps, source, streamMode = null) =>
    set((s) => ({ caps: { ...s.caps, ...caps }, source, streamMode: streamMode ?? s.streamMode })),
}))

/** Maps a probe's HTTP status to "endpoint exists". */
export function exists(status: number): boolean {
  if (status === 404 || status === 405 || status === 501) return false
  if (status >= 500) return false // unreachable proxy target / broken feature: treat as absent
  return true // 2xx, 401, 403, 409, 422 ... the route is there
}

/** Normalizes a backend-declared capabilities document (snake_case, extra keys ignored). */
export function fromDeclared(doc: Record<string, unknown>): Partial<Capabilities> {
  const pick = (k: string) => (typeof doc[k] === 'boolean' ? (doc[k] as boolean) : undefined)
  const out: Partial<Capabilities> = {
    auth: pick('auth'),
    userAdmin: pick('user_admin'),
    apiKeys: pick('api_keys'),
    simulation: pick('simulation'),
    incidents: pick('incidents'),
    history: pick('history'),
    config: pick('config'),
  }
  return Object.fromEntries(Object.entries(out).filter(([, v]) => v !== undefined))
}

async function status(path: string): Promise<number> {
  try {
    const res = await fetch(path, { credentials: 'same-origin' })
    return res.status
  } catch {
    return 0
  }
}

/** Discover before sign-in: only whether authentication exists. */
export async function discoverAuth(): Promise<boolean> {
  const st = useCapabilities.getState()
  if (st.source === 'demo') return st.caps.auth
  try {
    const res = await fetch('/api/capabilities', { credentials: 'same-origin' })
    if (res.ok) {
      const doc = (await res.json()) as Record<string, unknown>
      const declared = fromDeclared(doc)
      useCapabilities.getState().set(declared, 'declared', (doc.stream_mode as string) ?? null)
      return declared.auth ?? true
    }
  } catch {
    /* fall through to probing */
  }
  const s = await status('/api/auth/me')
  // Unreachable or erroring backend (0 / 5xx, e.g. a dev proxy's 502) tells us nothing:
  // keep sign-in rather than dropping into the no-auth local mode.
  const auth = s === 0 || s >= 500 ? true : exists(s)
  useCapabilities.getState().set({ auth }, 'probed')
  return auth
}

/** Discover the rest once a session (or no-auth mode) is established. */
export async function discoverFeatures(isAdmin: boolean): Promise<void> {
  const st = useCapabilities.getState()
  if (st.source === 'declared' || st.source === 'demo') return
  const [inc, cfg, sim, users, keys] = await Promise.all([
    status('/api/incidents?limit=1'),
    status('/api/config'),
    isAdmin ? status('/api/scenarios') : Promise.resolve(403),
    isAdmin ? status('/api/users') : Promise.resolve(403),
    isAdmin ? status('/api/api-keys') : Promise.resolve(403),
  ])
  st.set(
    {
      incidents: exists(inc),
      config: exists(cfg),
      simulation: exists(sim),
      userAdmin: exists(users),
      apiKeys: exists(keys),
    },
    'probed',
  )
}
