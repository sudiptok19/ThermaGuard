import { describe, expect, it } from 'vitest'
import { riderScreen, riderStatusInfo, secondsToEscalation } from './rider'
import { mergeRider } from '@/stores/live'
import type { RiderAlertView } from '@/types/contracts'

function view(over: Partial<RiderAlertView> = {}, alert: Partial<RiderAlertView['alert']> = {}): RiderAlertView {
  return {
    alert: {
      alert_id: 'RA-1',
      vehicle_id: 'EV-002',
      level: 'critical',
      title: 'Battery overheating risk: stop safely',
      message: 'm',
      steps: ['s'],
      requires_ack: true,
      risk_state: 'CRITICAL',
      risk_score: 80,
      group_id: 'G4',
      decision_created_at: '2026-11-28T10:00:00.000Z',
      created_at: '2026-11-28T10:00:00.000Z',
      simulated: true,
      synthetic: true,
      ...alert,
    },
    delivered_at: '2026-11-28T10:00:00.000Z',
    acknowledged_at: null,
    acknowledged_by: null,
    unresponsive_at: null,
    superseded_at: null,
    incident_id: 'INC-1',
    ...over,
  }
}

describe('rider app', () => {
  it('shows the full-screen warning until the rider acknowledges', () => {
    expect(riderScreen(null)).toBe('quiet')
    expect(riderScreen(view())).toBe('critical')
    expect(riderScreen(view({ acknowledged_at: '2026-11-28T10:00:20.000Z' }))).toBe('critical_acked')
    expect(riderScreen(view({}, { level: 'advisory', requires_ack: false }))).toBe('advisory')
    expect(riderScreen(view({}, { level: 'monitoring_unavailable' }))).toBe('monitoring')
    expect(riderScreen(view({ superseded_at: '2026-11-28T10:01:00.000Z' }))).toBe('quiet')
  })

  it('counts down to escalation and never goes negative', () => {
    const t0 = Date.parse('2026-11-28T10:00:00.000Z')
    expect(secondsToEscalation(view(), 60, t0 + 15_000)).toBe(45)
    expect(secondsToEscalation(view(), 60, t0 + 90_000)).toBe(0)
  })

  it('describes the rider side of an incident for operators', () => {
    expect(riderStatusInfo({ rider_status: null })).toBeNull()
    expect(riderStatusInfo({ rider_status: 'unresponsive' })).toMatchObject({ tone: 'critical' })
    expect(riderStatusInfo({ rider_status: 'acknowledged' })?.label).toMatch(/acknowledged/)
  })

  it('keeps the newest alert per vehicle', () => {
    const old = view()
    const next = view({}, { alert_id: 'RA-2', level: 'cleared', created_at: '2026-11-28T10:05:00.000Z' })
    let s = mergeRider({}, old)
    s = mergeRider(s, { ...old, superseded_at: '2026-11-28T10:05:00.000Z' })
    s = mergeRider(s, next)
    expect(s['EV-002'].alert.alert_id).toBe('RA-2')
    // a late update to the old alert does not replace the newer one
    s = mergeRider(s, { ...old, acknowledged_at: '2026-11-28T10:05:01.000Z' })
    expect(s['EV-002'].alert.alert_id).toBe('RA-2')
  })
})

describe('web push key', () => {
  it('decodes a base64url VAPID key to the 65-byte public point', async () => {
    const { urlBase64ToUint8Array } = await import('./push')
    const bytes = new Uint8Array(65).map((_, i) => (i === 0 ? 4 : i))
    const b64 = btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
    expect(Array.from(urlBase64ToUint8Array(b64))).toEqual(Array.from(bytes))
  })
})
