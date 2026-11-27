import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { CheckCheck, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/overlays'
import { Alert, Label, Textarea } from '@/components/ui/primitives'
import { api } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { useAuth } from '@/stores/auth'
import { useLive } from '@/stores/live'
import type { Incident } from '@/types/contracts'

const schema = z.object({ note: z.string().max(500, 'At most 500 characters') })

/** Operator acknowledgement. Recorded against the signed-in user; never clears the fault. */
export function AckDialog({ incident, size = 'sm' }: { incident: Incident; size?: 'sm' | 'default' }) {
  const [open, setOpen] = useState(false)
  const me = useAuth((s) => s.me)
  const upsert = useLive((s) => s.upsertIncident)
  const qc = useQueryClient()
  const form = useForm<{ note: string }>({ resolver: zodResolver(schema), defaultValues: { note: '' } })
  const ack = useMutation({
    mutationFn: (note: string) => api.acknowledge(incident.incident_id, note),
    onSuccess: (inc) => {
      upsert(inc)
      void qc.invalidateQueries({ queryKey: ['incidents'] })
      void qc.invalidateQueries({ queryKey: ['incident', inc.incident_id] })
      toast.success(`Acknowledged ${inc.vehicle_id}`, {
        description: 'Recorded in the audit trail. The fault stays active until the evidence clears.',
      })
      setOpen(false)
      form.reset()
    },
  })

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size={size}>
          <CheckCheck /> Acknowledge
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Acknowledge incident · {incident.vehicle_id}</DialogTitle>
          <DialogDescription>
            Recorded as <strong>{me?.display_name}</strong> ({me?.email}). Acknowledging does not
            clear the fault or change the risk state.
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-4"
          onSubmit={form.handleSubmit((v) => ack.mutate(v.note))}
          noValidate
        >
          {ack.error && (
            <Alert variant="destructive">
              {ack.error instanceof ApiError ? ack.error.message : 'Acknowledgement failed.'}
            </Alert>
          )}
          <div className="grid gap-1.5">
            <Label htmlFor="ack-note">Note (optional)</Label>
            <Textarea id="ack-note" placeholder="e.g. Rider contacted and advised to stop safely" {...form.register('note')} />
            {form.formState.errors.note && (
              <p className="text-xs text-destructive">{form.formState.errors.note.message}</p>
            )}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={ack.isPending}>
              {ack.isPending ? <Loader2 className="animate-spin" /> : <CheckCheck />}
              Acknowledge
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
