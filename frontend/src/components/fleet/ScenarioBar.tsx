import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FlaskConical, Pause, Play } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/primitives'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/overlays'
import { api } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { cn } from '@/lib/utils'

const FAULTS = new Set(['cell_imbalance', 'rapid_heating', 'post_charge_heating'])
const INTENSITIES = [
  { value: 1, label: '×1', hint: 'Playbook-range fault (default)' },
  { value: 1.5, label: '×1.5', hint: 'Exaggerated demo setting' },
  { value: 2, label: '×2', hint: 'Exaggerated demo setting' },
]

/** Admin-only fault injection for demos. Every action is a SIMULATION on synthetic vehicles. */
export function ScenarioBar({ defaultVehicle }: { defaultVehicle?: string }) {
  const qc = useQueryClient()
  // Retry so a brief backend/simulator restart doesn't leave the panel stuck on "unavailable".
  const scenarios = useQuery({
    queryKey: ['scenarios'],
    queryFn: api.scenarios,
    staleTime: 60_000,
    retry: 3,
    refetchInterval: (q) => (q.state.status === 'error' ? 5000 : false),
  })
  const vehicles = useQuery({ queryKey: ['simVehicles'], queryFn: api.simVehicles, refetchInterval: 3000 })
  const [picked, setPicked] = useState<string | undefined>(defaultVehicle)
  const [intensity, setIntensity] = useState(1)
  const vehicleId = picked ?? vehicles.data?.[0]?.vehicle_id
  const current = vehicles.data?.find((v) => v.vehicle_id === vehicleId)

  const onError = (e: unknown) =>
    toast.error(e instanceof ApiError ? e.message : 'Simulation command failed')
  const run = useMutation({
    mutationFn: (key: string) => api.setScenario(vehicleId!, key, FAULTS.has(key) ? intensity : 1),
    onSuccess: (_d, key) => {
      const label = scenarios.data?.find((s) => s.key === key)?.label ?? key
      toast.message(`Simulation: ${vehicleId} → ${label}`, {
        description:
          FAULTS.has(key) && intensity > 1 ? `Intensity ×${intensity} (exaggerated demo setting)` : undefined,
      })
      void qc.invalidateQueries({ queryKey: ['simVehicles'] })
    },
    onError,
  })
  const toggle = useMutation({
    mutationFn: () => (current?.paused ? api.resume(vehicleId!) : api.pause(vehicleId!)),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['simVehicles'] }),
    onError,
  })

  if (scenarios.isError || vehicles.isError) {
    return (
      <Card className="border-dashed p-3 text-sm text-muted-foreground">
        <FlaskConical className="mr-2 inline size-4" />
        Simulation controls unavailable (simulator not reachable or disabled).
      </Card>
    )
  }

  return (
    <Card className="border-dashed bg-muted/40 p-3" aria-label="Simulation controls">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-md bg-background px-2 py-1 text-xs font-bold tracking-wide text-muted-foreground">
          <FlaskConical className="size-3.5" /> SIMULATION
        </span>
        <div className="w-32">
          <Select value={vehicleId} onValueChange={setPicked}>
            <SelectTrigger aria-label="Vehicle to simulate">
              <SelectValue placeholder="Vehicle" />
            </SelectTrigger>
            <SelectContent>
              {vehicles.data?.map((v) => (
                <SelectItem key={v.vehicle_id} value={v.vehicle_id}>
                  {v.vehicle_id}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex items-center gap-1" role="group" aria-label="Fault intensity">
          <span className="text-xs text-muted-foreground">Intensity</span>
          {INTENSITIES.map((i) => (
            <Button
              key={i.value}
              type="button"
              size="sm"
              variant={intensity === i.value ? 'default' : 'outline'}
              title={i.hint}
              aria-pressed={intensity === i.value}
              onClick={() => setIntensity(i.value)}
            >
              {i.label}
            </Button>
          ))}
          {intensity > 1 && <span className="text-xs text-muted-foreground">exaggerated demo setting</span>}
        </div>
        {current && (
          <Button size="sm" variant="outline" onClick={() => toggle.mutate()} disabled={toggle.isPending}>
            {current.paused ? <Play /> : <Pause />}
            {current.paused ? 'Resume stream' : 'Pause stream'}
          </Button>
        )}
        {current && (
          <span className="ml-auto text-xs text-muted-foreground">
            {current.vehicle_id}: {current.scenario_label} · {current.intensity_label}
            {current.paused && ' · PAUSED'}
          </span>
        )}
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {scenarios.data?.map((s) => (
          <Button
            key={s.key}
            size="sm"
            variant="secondary"
            className={cn(current?.scenario === s.key && 'border-primary bg-accent text-accent-foreground')}
            title={`${s.description}\nExpected: ${s.expected}`}
            disabled={!vehicleId || run.isPending}
            onClick={() => run.mutate(s.key)}
          >
            {s.label}
          </Button>
        ))}
      </div>
    </Card>
  )
}
