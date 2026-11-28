// Auth state (Zustand). The session itself lives in an HttpOnly cookie the page can't read;
// this store only holds the profile + CSRF token returned by /api/auth/me or /login.
import { create } from 'zustand'
import { api } from '@/api/endpoints'
import { ApiError, setCsrfToken } from '@/api/http'
import { discoverAuth, useCapabilities } from '@/stores/capabilities'
import type { Me, Role } from '@/types/contracts'

type Status = 'unknown' | 'unreachable' | 'anonymous' | 'authenticated'

interface AuthState {
  status: Status
  me: Me | null
  bootstrap: () => Promise<void>
  login: (email: string, password: string) => Promise<Me>
  logout: () => Promise<void>
  setMe: (me: Me | null) => void
  sessionEnded: () => void
}

const RANK: Record<Role, number> = { rider: -1, viewer: 0, operator: 1, admin: 2 }

/** Used when the backend has no authentication: one clearly labelled local identity. */
export const LOCAL_OPERATOR: Me = {
  user_id: 'local',
  email: 'local operator (no sign-in on this backend)',
  display_name: 'Local operator',
  role: 'admin',
  org_id: 'local',
  org_name: 'Local workspace',
  must_change_password: false,
  csrf_token: '',
}

export const DEMO_OPERATOR: Me = {
  ...LOCAL_OPERATOR,
  user_id: 'demo',
  email: 'offline demo playback',
  display_name: 'Demo operator',
  org_name: 'Demo fleet · offline playback',
}

export const hasRole = (me: Me | null, role: Role) => !!me && RANK[me.role] >= RANK[role]

export const useAuth = create<AuthState>((set, get) => ({
  status: 'unknown',
  me: null,
  setMe: (me) => {
    setCsrfToken(me?.csrf_token ?? null)
    set({ me, status: me ? 'authenticated' : 'anonymous' })
  },
  bootstrap: async () => {
    set({ status: 'unknown' })
    if (!(await discoverAuth())) {
      // Backend without auth (or offline demo playback): no login screen.
      get().setMe(useCapabilities.getState().source === 'demo' ? DEMO_OPERATOR : LOCAL_OPERATOR)
      return
    }
    try {
      get().setMe(await api.me())
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) get().setMe(null)
      else set({ me: null, status: 'unreachable' }) // network error / 5xx: say so, don't spin
    }
  },
  login: async (email, password) => {
    const me = await api.login(email, password)
    get().setMe(me)
    return me
  },
  logout: async () => {
    if (!useCapabilities.getState().caps.auth) return
    try {
      await api.logout()
    } finally {
      get().setMe(null)
    }
  },
  sessionEnded: () => {
    if (!useCapabilities.getState().caps.auth) return
    if (get().status === 'authenticated') get().setMe(null)
  },
}))
