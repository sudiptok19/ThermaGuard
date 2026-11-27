import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useLive } from './live'
import { ApiError, request, setCsrfToken, setUnauthorizedHandler } from '@/api/http'
import type { Incident, IncidentEvent, RiskDecision, WsMessage } from '@/types/contracts'

const T0 = Date.parse('2026-11-21T08:00:00Z')
const iso = (s: number) => new Date(T0 + s * 1000).toISOString()

function decision(vid: string, s: number, state: RiskDecision['risk_state'] = 'NORMAL'): RiskDecision {
  return {
    vehicle_id: vid,
    risk_state: state,
    risk_score: state === 'NORMAL' ? 0 : 50,
    state_changed: false,
    features: {
      computed_at: iso(s),
      group_temps_c: [35, 35, 35, 35],
      voltage_residuals_v: [0, 0, 0, 0],
      max_cell_temp_c: 35,
    },
  } as unknown as RiskDecision
}

describe('live store', () => {
  beforeEach(() => useLive.getState().reset())

  it('stores the latest decision per vehicle', () => {
    useLive.getState().apply({ type: 'vehicle_state', decision: decision('EV-1', 1), sent_at: iso(1) })
    useLive.getState().apply({ type: 'vehicle_state', decision: decision('EV-1', 2, 'WATCH'), sent_at: iso(2) })
    expect(useLive.getState().decisions['EV-1'].risk_state).toBe('WATCH')
  })

  it('appends live chart points only after history was loaded, in order, trimmed', () => {
    const { apply, setHistory } = useLive.getState()
    apply({ type: 'vehicle_state', decision: decision('EV-1', 1), sent_at: iso(1) })
    expect(useLive.getState().history['EV-1']).toBeUndefined()
    setHistory('EV-1', [])
    for (let s = 0; s <= 400; s++) apply({ type: 'vehicle_state', decision: decision('EV-1', s), sent_at: iso(s) })
    apply({ type: 'vehicle_state', decision: decision('EV-1', 10), sent_at: iso(10) }) // out of order: ignored
    const h = useLive.getState().history['EV-1']
    expect(h.at(-1)!.t).toBe(iso(400))
    expect(Date.parse(h[0].t)).toBeGreaterThanOrEqual(T0 + 100 * 1000) // 300 s window
  })

  it('records incident events as alerts once and keeps the latest incident', () => {
    const inc = { incident_id: 'INC-1', vehicle_id: 'EV-1', closed_at: null } as Incident
    const ev = { event_id: 'EVT-1', at: iso(5), kind: 'opened' } as IncidentEvent
    const msg: WsMessage = { type: 'incident_opened', incident: inc, event: ev, sent_at: iso(5) }
    useLive.getState().apply(msg)
    useLive.getState().apply(msg) // duplicate delivery
    useLive.getState().apply({ type: 'incident_updated', incident: inc, event: null, sent_at: iso(6) })
    expect(useLive.getState().alerts).toHaveLength(1)
    expect(useLive.getState().incidents['INC-1']).toBeDefined()
  })
})

describe('http client', () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock)
    fetchMock.mockReset()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setCsrfToken(null)
    setUnauthorizedHandler(null)
  })
  const json = (status: number, body: unknown) =>
    new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

  it('sends the CSRF header on writes only, with same-origin cookies', async () => {
    setCsrfToken('csrf-123')
    fetchMock.mockImplementation(() => Promise.resolve(json(200, {})))
    await request('/api/fleet')
    await request('/api/incidents/X/ack', { json: {} })
    const [, getInit] = fetchMock.mock.calls[0]
    const [, postInit] = fetchMock.mock.calls[1]
    expect(new Headers(getInit.headers).get('x-csrf-token')).toBeNull()
    expect(new Headers(postInit.headers).get('x-csrf-token')).toBe('csrf-123')
    expect(postInit.credentials).toBe('same-origin')
    expect(postInit.method).toBe('POST')
  })

  it('signals session end on 401 and surfaces the API error message', async () => {
    const onUnauth = vi.fn()
    setUnauthorizedHandler(onUnauth)
    fetchMock.mockResolvedValue(json(401, { detail: 'not authenticated' }))
    await expect(request('/api/fleet')).rejects.toMatchObject({ status: 401, message: 'not authenticated' })
    expect(onUnauth).toHaveBeenCalledOnce()
  })

  it('does not treat a failed login as a session end', async () => {
    const onUnauth = vi.fn()
    setUnauthorizedHandler(onUnauth)
    fetchMock.mockResolvedValue(json(401, { detail: 'invalid e-mail or password' }))
    await expect(request('/api/auth/login', { json: {}, skipAuthRedirect: true })).rejects.toBeInstanceOf(ApiError)
    expect(onUnauth).not.toHaveBeenCalled()
  })

  it('joins validation errors', async () => {
    fetchMock.mockResolvedValue(json(422, { detail: [{ msg: 'a' }, { msg: 'b' }] }))
    await expect(request('/api/users', { json: {} })).rejects.toMatchObject({ message: 'a; b' })
  })
})
