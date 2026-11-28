import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { PackCells } from './PackCells'
import { packCells, packSummary } from '@/lib/pack'
import type { RiskDecision } from '@/types/contracts'

function decision(over: Partial<RiskDecision> & { temps?: (number | null)[] | null } = {}): RiskDecision {
  const { temps = [31, 31.2, 30.9, 31.1], ...rest } = over
  return {
    vehicle_id: 'EV-1',
    risk_state: 'NORMAL',
    risk_score: 0,
    localization: { group_id: null, basis: 'no anomaly localized' },
    features: temps === null ? null : { group_temps_c: temps },
    ...rest,
  } as unknown as RiskDecision
}

const statuses = (d: RiskDecision) => packCells(d).map((c) => c.status)

describe('packCells', () => {
  it('healthy pack: all cells normal', () => {
    expect(statuses(decision())).toEqual(['normal', 'normal', 'normal', 'normal'])
  })

  it('localized alert colors only the affected group', () => {
    const d = decision({ risk_state: 'CRITICAL', localization: { group_id: 'G4', basis: 'G4: …' } })
    expect(statuses(d)).toEqual(['normal', 'normal', 'normal', 'critical'])
    expect(packSummary(packCells(d))).toBe('Battery pack: G4 Critical; G1, G2, G3 normal')
  })

  it('unlocalized alert is never drawn all-green', () => {
    const d = decision({ risk_state: 'WATCH' })
    expect(statuses(d)).toEqual(['watch', 'watch', 'watch', 'watch'])
  })

  it('missing data is never shown as safe', () => {
    expect(statuses(decision({ risk_state: 'SENSOR_FAULT' }))).toEqual(Array(4).fill('unknown'))
    expect(statuses(decision({ temps: null }))).toEqual(Array(4).fill('unknown'))
    expect(statuses(decision({ temps: [31, null, 31, 31] }))).toEqual(['normal', 'unknown', 'normal', 'normal'])
  })

  it('follows the number of groups the pack reports', () => {
    expect(packCells(decision({ temps: [30, 30, 30, 30, 30, 30] }))).toHaveLength(6)
  })
})

describe('PackCells', () => {
  it('renders one cell per group with an accessible summary', () => {
    render(<PackCells decision={decision({ risk_state: 'RECOVERING', localization: { group_id: 'G3', basis: '' } })} />)
    const img = screen.getByRole('img', { name: 'Battery pack: G3 Recovering; G1, G2, G4 normal' })
    expect(img.querySelectorAll('[data-status]')).toHaveLength(4)
    expect(img.querySelector('[data-status="recovering"]')).not.toBeNull()
  })
})
