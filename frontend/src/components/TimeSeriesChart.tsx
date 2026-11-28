// Generic live time-series card (dataviz method):
// 2px lines, hairline solid grid, one y-axis, crosshair tooltip listing every series
// (values lead, line keys), legend for >= 2 series + direct end labels, labelled
// illustrative reference lines, and a table view so nothing is hover-gated.
import { useState } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Table2, LineChart as LineIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/primitives'
import { clock } from '@/lib/format'

// Validated light palette (dataviz skill); SVG attributes need literal colors.
const C = {
  '--series-1': '#2a78d6',
  '--series-2': '#eb6834',
  '--series-3': '#1baf7a',
  '--series-4': '#eda100',
  '--ink-line': '#52514e',
  '--text-primary': '#0f1f17',
  '--text-secondary': '#52514e',
  '--text-muted': '#898781',
  '--grid': '#e1e0d9',
  '--axis': '#c3c2b7',
  '--surface-1': '#ffffff',
} as const
export type ThemeToken = keyof typeof C

export interface Series {
  key: string
  label: string
  color: ThemeToken
  width?: number
}

export interface RefLine {
  y: number
  label: string
}

export type Row = { t: number } & Record<string, number | null>

interface Props {
  title: string
  subtitle?: string
  data: Row[]
  series: Series[]
  unit: string
  digits?: number
  refLines?: RefLine[]
  yDomain?: [number | 'auto' | 'dataMin' | 'dataMax', number | 'auto' | 'dataMin' | 'dataMax']
  /** Smallest y range to show (in data units), so sensor noise on a steady signal isn't
   * stretched over the whole chart. Ignored when yDomain is set explicitly. */
  minSpan?: number
  height?: number
}

/** Auto y-range with a minimum span, centred on the data, rounded outwards to whole units. */
export function spanDomain(values: number[], minSpan: number): [number, number] | null {
  if (!values.length) return null
  let lo = Math.min(...values)
  let hi = Math.max(...values)
  const pad = (hi - lo) * 0.08
  lo -= pad
  hi += pad
  if (hi - lo < minSpan) {
    const mid = (hi + lo) / 2
    lo = mid - minSpan / 2
    hi = mid + minSpan / 2
  }
  return [Math.floor(lo), Math.ceil(hi)]
}

export function TimeSeriesChart({
  title,
  subtitle,
  data,
  series,
  unit,
  digits = 1,
  refLines = [],
  yDomain,
  minSpan,
  height = 190,
}: Props) {
  const c = C
  const [showTable, setShowTable] = useState(false)
  const lastIndex = data.length - 1
  // Direct end labels only when the series end far enough apart; colliding labels are
  // dropped (legend + tooltip carry identity) rather than stacked away from their lines.
  const endLabels = (() => {
    if (series.length < 2 || data.length < 2) return false
    const all = data.flatMap((r) => series.map((s) => r[s.key])).filter((v): v is number => v != null)
    const span = Math.max(...all) - Math.min(...all) || 1
    const last = series
      .map((s) => data[lastIndex][s.key])
      .filter((v): v is number => v != null)
      .sort((a, b) => a - b)
    return last.every((v, i) => i === 0 || (v - last[i - 1]) / span > 0.07)
  })()
  const fmt = (v: number | null | undefined) =>
    v === null || v === undefined ? '—' : `${v.toFixed(digits)} ${unit}`

  return (
    <Card className="p-4">
      <div className="mb-1 flex items-start gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{title}</h3>
          {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
        </div>
        <Button
          variant="ghost"
          size="sm"
          className="ml-auto"
          onClick={() => setShowTable((v) => !v)}
          aria-pressed={showTable}
        >
          {showTable ? <LineIcon /> : <Table2 />}
          {showTable ? 'Chart' : 'Table'}
        </Button>
      </div>
      {series.length >= 2 && (
        <div className="mb-1 flex flex-wrap gap-3 text-xs text-muted-foreground" aria-label="Legend">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-3.5 rounded" style={{ background: c[s.color] }} />
              {s.label}
            </span>
          ))}
        </div>
      )}
      {showTable ? (
        <div className="mt-1 max-h-56 overflow-auto text-xs">
          <table className="w-full">
            <thead>
              <tr>
                <th className="px-2 py-1 text-left font-medium text-muted-foreground">Time</th>
                {series.map((s) => (
                  <th key={s.key} className="px-2 py-1 text-right font-medium text-muted-foreground">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data
                .slice(-30)
                .reverse()
                .map((r) => (
                  <tr key={r.t} className="border-t">
                    <td className="tabular px-2 py-1">{clock(r.t)}</td>
                    {series.map((s) => (
                      <td key={s.key} className="tabular px-2 py-1 text-right">
                        {fmt(r[s.key])}
                      </td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      ) : data.length < 2 ? (
        <p className="grid place-items-center text-sm text-muted-foreground" style={{ height }}>
          Collecting data…
        </p>
      ) : (
        <ResponsiveContainer width="100%" height={height}>
          <LineChart data={data} margin={{ top: 8, right: 34, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={c['--grid']} strokeWidth={1} />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={['dataMin', 'dataMax']}
              tickFormatter={(v) => clock(v)}
              tick={{ fill: c['--text-muted'], fontSize: 11 }}
              stroke={c['--axis']}
              minTickGap={48}
            />
            <YAxis
              domain={
                yDomain ??
                (minSpan !== undefined
                  ? (spanDomain(
                      data.flatMap((r) => series.map((s) => r[s.key])).filter((v): v is number => v != null),
                      minSpan,
                    ) ?? ['auto', 'auto'])
                  : ['auto', 'auto'])
              }
              width={44}
              tick={{ fill: c['--text-muted'], fontSize: 11 }}
              stroke={c['--axis']}
              tickFormatter={(v: number) => v.toFixed(Math.abs(v) < 10 && digits > 0 ? 1 : 0)}
              allowDecimals
            />
            {refLines.map((r) => (
              <ReferenceLine
                key={r.label}
                y={r.y}
                stroke={c['--text-muted']}
                strokeWidth={1}
                ifOverflow="extendDomain"
                label={{
                  value: r.label,
                  position: 'insideTopLeft',
                  fill: c['--text-secondary'],
                  fontSize: 11,
                }}
              />
            ))}
            <Tooltip
              isAnimationActive={false}
              cursor={{ stroke: c['--axis'], strokeWidth: 1 }}
              content={({ active, label, payload }) => {
                if (!active || !payload?.length) return null
                return (
                  <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-md" role="status">
                    <div className="mb-1 text-muted-foreground">
                      {clock(Number(label))}
                    </div>
                    {series.map((s) => {
                      const p = payload.find((x) => x.dataKey === s.key)
                      return (
                        <div className="flex items-center gap-2" key={s.key}>
                          <span className="inline-block h-0.5 w-3 rounded" style={{ background: c[s.color] }} />
                          <span className="tabular min-w-14 text-right font-bold text-foreground">
                            {fmt(p?.value as number | null)}
                          </span>
                          <span className="text-muted-foreground">{s.label}</span>
                        </div>
                      )
                    })}
                  </div>
                )
              }}
            />
            {series.map((s) => (
              <Line
                key={s.key}
                dataKey={s.key}
                name={s.label}
                type="monotone"
                stroke={c[s.color]}
                strokeWidth={s.width ?? 2}
                strokeLinecap="round"
                strokeLinejoin="round"
                dot={false}
                activeDot={{ r: 4, stroke: c['--surface-1'], strokeWidth: 2 }}
                isAnimationActive={false}
                connectNulls={false}
                label={
                  endLabels
                    ? (props: { x?: number | string; y?: number | string; index?: number }) =>
                        props.index === lastIndex && props.x !== undefined && props.y !== undefined ? (
                          <text
                            x={Number(props.x) + 5}
                            y={Number(props.y) + 4}
                            fontSize={11}
                            fill={c['--text-secondary']}
                          >
                            {s.label}
                          </text>
                        ) : (
                          <g />
                        )
                    : undefined
                }
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
    </Card>
  )
}
