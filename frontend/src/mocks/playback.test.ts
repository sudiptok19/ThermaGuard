import { describe, expect, it, vi } from 'vitest'
import fixtureDataUrl from '../../public/demo/playback.bin?inline'
import { loadFixture, Player, shiftTimes, type Fixture } from './playback'
import type { Incident, RiskDecision, WsMessage } from '@/types/contracts'

const BASE = '2026-01-01T00:00:00Z'
const at = (s: number) => new Date(Date.parse(BASE) + s * 1000).toISOString()

function decision(vid: string, s: number, state: RiskDecision['risk_state'] = 'NORMAL'): RiskDecision {
  return {
    vehicle_id: vid,
    risk_state: state,
    risk_score: 0,
    created_at: at(s),
    features: { computed_at: at(s), max_cell_temp_c: 30, group_temps_c: [30], voltage_residuals_v: [0] },
  } as unknown as RiskDecision
}

const incident = (s: number): Incident =>
  ({ incident_id: 'INC-1', vehicle_id: 'EV-2', opened_at: at(s), closed_at: null, state: 'CRITICAL', score: 80 }) as unknown as Incident

function fixture(): Fixture {
  const frames: Fixture['frames'] = []
  for (let t = 0; t < 10; t++) {
    const msgs: WsMessage[] = [{ type: 'vehicle_state', decision: decision('EV-1', t), sent_at: at(t) }]
    if (t === 3) msgs.push({ type: 'incident_opened', incident: incident(3), event: null, sent_at: at(3) })
    frames.push({ t, msgs })
  }
  return { version: 1, synthetic: true, note: '', base: BASE, duration_s: 10, config: {}, frames }
}

describe('demo playback', () => {
  it('shifts every ISO timestamp, leaving other strings alone', () => {
    const out = shiftTimes({ a: BASE, b: ['EV-1', BASE], n: 3, c: null }, 60_000)
    expect(out).toEqual({ a: '2026-01-01T00:01:00.000Z', b: ['EV-1', '2026-01-01T00:01:00.000Z'], n: 3, c: null })
  })

  it('emits frames on the wall clock, keeps state, and loops cleanly', () => {
    let now = Date.parse('2026-11-24T10:00:00Z')
    const p = new Player(fixture(), () => now)
    const seen: WsMessage[] = []
    p.subscribe((m) => seen.push(m))
    p.start(60_000)
    p.stop()

    now += 4_500
    p.advance()
    expect(seen.filter((m) => m.type === 'vehicle_state')).toHaveLength(5) // t = 0..4
    expect(p.decisions['EV-1'].created_at).toBe('2026-11-24T10:00:04.000Z') // "now", not 2026-01-01
    expect(p.history['EV-1']).toHaveLength(5)
    expect(p.incidents['INC-1'].opened_at).toBe('2026-11-24T10:00:03.000Z')

    const snap = p.snapshot()
    expect(snap.map((m) => m.type)).toEqual(['vehicle_state', 'incident_updated'])

    now += 7_000 // 11.5 s: second loop
    p.advance()
    expect(p.decisions['EV-1'].created_at).toBe('2026-11-24T10:00:11.000Z')
    expect(p.history['EV-1']).toHaveLength(2) // reset, then t = 0..1 of loop 2
    expect(p.incidents).toEqual({})
  })

  it('acknowledges in memory and broadcasts the ack', () => {
    let now = Date.parse('2026-11-24T10:00:00Z')
    const p = new Player(fixture(), () => now)
    p.start(60_000)
    p.stop()
    now += 5_000
    p.advance()
    const seen: WsMessage[] = []
    p.subscribe((m) => seen.push(m))
    const inc = p.acknowledge('INC-1', 'dispatching')
    expect(inc?.acknowledged_by).toBe('Demo operator')
    expect(p.events['INC-1'].map((e) => e.kind)).toEqual(['acknowledged'])
    expect(seen.at(-1)?.type).toBe('ack')
    expect(p.acknowledge('nope', null)).toBeNull()
  })

  it("keeps the viewer's ack over the recording's scripted ack", () => {
    const fx = fixture()
    const recorded = { ...incident(3), acknowledged_by: 'Recorded operator', acknowledged_at: at(6) }
    fx.frames[6].msgs.push({ type: 'ack', incident: recorded, event: {} as never, sent_at: at(6) })
    fx.frames[7].msgs.push({ type: 'incident_updated', incident: recorded, event: null, sent_at: at(7) })
    let now = Date.parse('2026-11-24T10:00:00Z')
    const p = new Player(fx, () => now)
    p.start(60_000)
    p.stop()
    now += 4_500
    p.advance()
    p.acknowledge('INC-1', null)
    const seen: WsMessage[] = []
    p.subscribe((m) => seen.push(m))
    now += 4_000
    p.advance()
    expect(seen.some((m) => m.type === 'ack')).toBe(false)
    expect(p.incidents['INC-1'].acknowledged_by).toBe('Demo operator')
  })

  it('ships a synthetic, ordered fixture that reaches Critical', async () => {
    const bytes = Uint8Array.from(atob(fixtureDataUrl.split(',')[1]), (c) => c.charCodeAt(0))
    vi.stubGlobal('fetch', vi.fn(async () => new Response(bytes)))
    const fx = await loadFixture()
    vi.unstubAllGlobals()
    expect(fx.synthetic).toBe(true)
    expect(fx.note).toMatch(/synthetic/i)
    const ts = fx.frames.map((f) => f.t)
    expect(ts).toEqual([...ts].sort((a, b) => a - b))
    expect(Math.max(...ts)).toBeLessThanOrEqual(fx.duration_s)
    const states = new Set(
      fx.frames.flatMap((f) => f.msgs).flatMap((m) => (m.type === 'vehicle_state' ? [m.decision.risk_state] : [])),
    )
    expect(states).toEqual(new Set(['NORMAL', 'WATCH', 'CRITICAL', 'RECOVERING', 'SENSOR_FAULT']))
  })

  it('resumes from an earlier start time, catching up state at once', () => {
    const now = Date.parse('2026-11-24T10:00:06Z')
    const p = new Player(fixture(), () => now)
    p.start(60_000, now - 6_000)
    p.stop()
    expect(p.decisions['EV-1'].created_at).toBe('2026-11-24T10:00:06.000Z')
    expect(p.history['EV-1']).toHaveLength(7)
    expect(p.incidents['INC-1']).toBeDefined()
  })

  it('skips whole loops after a long sleep without replaying them', () => {
    let now = 0
    const p = new Player(fixture(), () => now)
    p.start(60_000)
    p.stop()
    let count = 0
    p.subscribe(() => count++)
    now = 35_500 // 3 loops later, 5.5 s in
    p.advance()
    expect(count).toBe(7) // t = 0..5 + the incident at t = 3
  })
})
