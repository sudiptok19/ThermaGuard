import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ALL_CAPABILITIES,
  discoverAuth,
  discoverFeatures,
  exists,
  fromDeclared,
  useCapabilities,
} from './capabilities'

function mockFetch(routes: Record<string, number | object>) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input).split('?')[0]
      const r = routes[path] ?? 404
      return typeof r === 'number'
        ? new Response(null, { status: r })
        : new Response(JSON.stringify(r), { status: 200, headers: { 'content-type': 'application/json' } })
    }),
  )
}

describe('capabilities', () => {
  beforeEach(() => useCapabilities.setState({ caps: ALL_CAPABILITIES, source: 'pending', streamMode: null }))
  afterEach(() => vi.unstubAllGlobals())

  it('treats 404/405/501/5xx as absent and auth errors as present', () => {
    for (const s of [404, 405, 501, 502, 503]) expect(exists(s)).toBe(false)
    for (const s of [200, 401, 403, 422]) expect(exists(s)).toBe(true)
  })

  it('normalizes a declared document, ignoring unknown and non-boolean keys', () => {
    expect(fromDeclared({ auth: false, user_admin: true, api_keys: 'yes', extra: true })).toEqual({
      auth: false,
      userAdmin: true,
    })
  })

  it('uses a declared /api/capabilities document when the backend has one', async () => {
    mockFetch({ '/api/capabilities': { auth: false, simulation: false, stream_mode: 'condense' } })
    expect(await discoverAuth()).toBe(false)
    const st = useCapabilities.getState()
    expect(st.source).toBe('declared')
    expect(st.streamMode).toBe('condense')
    expect(st.caps.simulation).toBe(false)
    expect(st.caps.incidents).toBe(true) // not declared: stays optimistic
    await discoverFeatures(true) // declared: no probing
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('probes when nothing is declared: no auth route means no login', async () => {
    mockFetch({})
    expect(await discoverAuth()).toBe(false)
    expect(useCapabilities.getState().source).toBe('probed')
  })

  it('probes auth: 401 on /api/auth/me means sign-in exists', async () => {
    mockFetch({ '/api/auth/me': 401 })
    expect(await discoverAuth()).toBe(true)
  })

  it('keeps sign-in when a proxy answers 502 for a down backend', async () => {
    mockFetch({ '/api/capabilities': 502, '/api/auth/me': 502 })
    expect(await discoverAuth()).toBe(true)
  })

  it('assumes auth when the backend is unreachable (never silently drops sign-in)', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('offline'))))
    expect(await discoverAuth()).toBe(true)
  })

  it('hides features whose endpoints are missing', async () => {
    mockFetch({ '/api/incidents': 200, '/api/config': 404, '/api/scenarios': 404, '/api/users': 403, '/api/api-keys': 404 })
    useCapabilities.getState().set({}, 'probed')
    await discoverFeatures(true)
    const c = useCapabilities.getState().caps
    expect(c).toMatchObject({ incidents: true, config: false, simulation: false, userAdmin: true, apiKeys: false })
  })

  it('does not probe in demo playback', async () => {
    mockFetch({})
    useCapabilities.getState().set({ auth: false }, 'demo', 'demo')
    expect(await discoverAuth()).toBe(false)
    await discoverFeatures(true)
    expect(fetch).not.toHaveBeenCalled()
  })
})
