import { describe, expect, it } from 'vitest'
import { safeNext } from './redirect'
import { passwordSchema } from './schemas'
import { fleetRows } from './fleetRows'
import { evidenceValue } from './format'
import { hasRole } from '@/stores/auth'
import type { Incident, Me, RiskDecision, RiskState } from '@/types/contracts'

describe('safeNext (post-login redirect)', () => {
  it.each([
    [null, '/fleet'],
    ['', '/fleet'],
    ['/vehicles/EV-002', '/vehicles/EV-002'],
    ['/incidents?open=true', '/incidents?open=true'],
    ['//evil.example/phish', '/fleet'], // protocol-relative => open redirect
    ['https://evil.example', '/fleet'],
    ['javascript:alert(1)', '/fleet'],
  ])('%s -> %s', (input, expected) => {
    expect(safeNext(input)).toBe(expected)
  })
})

describe('password schema mirrors the backend policy', () => {
  const ok = { current: 'old-temporary-1', next: 'A-new-passphrase-9', confirm: 'A-new-passphrase-9' }
  it('accepts a good password', () => {
    expect(passwordSchema.safeParse(ok).success).toBe(true)
  })
  it.each([
    [{ ...ok, next: 'short', confirm: 'short' }, 'next'],
    [{ ...ok, next: 'aaaaaaaaaaaaaaaa', confirm: 'aaaaaaaaaaaaaaaa' }, 'next'],
    [{ ...ok, confirm: 'different-passphrase' }, 'confirm'],
    [{ ...ok, next: ok.current, confirm: ok.current }, 'next'],
  ])('rejects %o on %s', (value, field) => {
    const r = passwordSchema.safeParse(value)
    expect(r.success).toBe(false)
    expect(r.error!.issues.some((i) => i.path[0] === field)).toBe(true)
  })
})

describe('roles', () => {
  const me = (role: Me['role']) => ({ role }) as Me
  it('ranks admin > operator > viewer', () => {
    expect(hasRole(me('admin'), 'operator')).toBe(true)
    expect(hasRole(me('operator'), 'operator')).toBe(true)
    expect(hasRole(me('viewer'), 'operator')).toBe(false)
    expect(hasRole(null, 'viewer')).toBe(false)
  })
})

describe('fleetRows ordering', () => {
  const d = (vid: string, state: RiskState, score: number) =>
    ({ vehicle_id: vid, risk_state: state, risk_score: score, features: null, event_timestamp: null }) as unknown as RiskDecision
  it('orders Critical > Watch > Unknown > Recovering > Normal, then by score', () => {
    const rows = fleetRows(
      {
        a: d('EV-A', 'NORMAL', 0),
        b: d('EV-B', 'WATCH', 25),
        c: d('EV-C', 'CRITICAL', 50),
        e: d('EV-E', 'CRITICAL', 65),
        f: d('EV-F', 'SENSOR_FAULT', 0),
      },
      {},
    )
    expect(rows.map((r) => r.vehicleId)).toEqual(['EV-E', 'EV-C', 'EV-B', 'EV-F', 'EV-A'])
  })
  it('attaches only open incidents', () => {
    const inc = (closed: string | null) => ({ incident_id: closed ? 'x' : 'y', vehicle_id: 'EV-A', closed_at: closed }) as Incident
    const rows = fleetRows({ a: d('EV-A', 'WATCH', 25) }, { x: inc('2026-01-01T00:00:00Z'), y: inc(null) })
    expect(rows[0].incident?.incident_id).toBe('y')
  })
})

describe('evidence formatting', () => {
  it('shows volts as millivolts and rounds slopes', () => {
    expect(evidenceValue(0.3636, 'V')).toBe('364 mV')
    expect(evidenceValue(3.269, 'C/min')).toBe('3.27 °C/min')
    expect(evidenceValue(11.84, 'C')).toBe('11.8 °C')
    expect(evidenceValue(null, 'V')).toBe('—')
  })
})
