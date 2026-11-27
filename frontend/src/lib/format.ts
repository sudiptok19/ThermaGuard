// Formatting + presentation metadata shared by components.
import type { RecommendedAction, RiskState } from '@/types/contracts'

export interface StateMeta {
  label: string
  icon: string // always shown beside the color: state is never color-alone
  tone: 'good' | 'warning' | 'critical' | 'neutral' | 'recovering'
}

export const STATE_META: Record<RiskState, StateMeta> = {
  CRITICAL: { label: 'Critical', icon: '▲', tone: 'critical' },
  WATCH: { label: 'Watch', icon: '◆', tone: 'warning' },
  SENSOR_FAULT: { label: 'Sensor fault / Unknown', icon: '?', tone: 'neutral' },
  RECOVERING: { label: 'Recovering', icon: '↘', tone: 'recovering' },
  NORMAL: { label: 'Normal', icon: '●', tone: 'good' },
}

export const ACTION_LABEL: Record<RecommendedAction, string> = {
  CONTINUE_MONITORING: 'Continue monitoring',
  INSPECT_AND_OPERATE_CONSERVATIVELY: 'Inspect · operate conservatively (OEM procedure)',
  URGENT_SAFE_STOP_AND_INSPECT: 'Urgent: advise safe stop · follow OEM / emergency guidance',
  REQUEST_STOP_CHARGING_SIMULATED: 'Urgent: stop charging via authorised interface (SIMULATED)',
  INSPECT_SENSORS_VISIBILITY_LOST: 'Visibility lost · NOT classified safe · inspect sensors',
  MONITOR_RECOVERY: 'Recovering · keep monitoring',
}

export const SIGNAL_LABEL: Record<string, string> = {
  temperature_slope: 'Fast temperature rise',
  temperature_spread: 'Cell temperature spread',
  voltage_deviation: 'Cell voltage deviation',
  idle_heating: 'Idle / post-charge heating',
  high_absolute_temperature: 'High absolute temperature',
  bms_fault: 'BMS hard fault',
  data_quality: 'Data quality',
}

export function num(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return v.toFixed(digits)
}

export function signed(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return (v > 0 ? '+' : '') + v.toFixed(digits)
}

export function clock(iso: string | number): string {
  const d = typeof iso === 'number' ? new Date(iso) : new Date(iso)
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function age(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—'
  if (seconds < 1) return '<1 s'
  if (seconds < 90) return `${Math.round(seconds)} s`
  return `${Math.round(seconds / 60)} min`
}

export const groupLabel = (i: number) => `G${i + 1}`

/** Evidence value with sensible precision and units (V shown as mV). */
export function evidenceValue(value: number | null, unit: string): string {
  if (value === null) return '—'
  switch (unit) {
    case 'V':
      return `${Math.round(value * 1000)} mV`
    case 'C/min':
      return `${value.toFixed(2)} °C/min`
    case 'C':
      return `${value.toFixed(1)} °C`
    default:
      return `${value} ${unit}`.trim()
  }
}
