// Riders: who rides which vehicle, their phone number for SMS / WhatsApp alerts, and the outbox.
// Phone numbers are personal data: visible here to the organisation's admins/operators only.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, MessageCircle, Pencil, Send, UserPlus } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { PageHeader, SecretOnce, Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/overlays'
import {
  Alert,
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/primitives'
import { clock } from '@/lib/format'
import { hasRole, useAuth } from '@/stores/auth'
import type { CreatedRider, OutboundMessageOut, RiderOut } from '@/types/contracts'

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback)

function VehiclePicker({
  all,
  value,
  onChange,
  owners,
}: {
  all: string[]
  value: string[]
  onChange: (v: string[]) => void
  owners: Record<string, string>
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {all.map((vid) => {
        const on = value.includes(vid)
        return (
          <label
            key={vid}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-1 text-sm has-[:checked]:border-primary has-[:checked]:bg-accent"
            title={owners[vid] ? `Currently assigned to ${owners[vid]}` : 'Unassigned'}
          >
            <input
              type="checkbox"
              checked={on}
              onChange={() => onChange(on ? value.filter((x) => x !== vid) : [...value, vid])}
            />
            {vid}
            {owners[vid] && !on && <span className="text-[11px] text-muted-foreground">({owners[vid]})</span>}
          </label>
        )
      })}
    </div>
  )
}

function RiderDialog({
  rider,
  vehicles,
  owners,
  onClose,
}: {
  rider: RiderOut | null // null = new rider
  vehicles: string[]
  owners: Record<string, string>
  onClose: () => void
}) {
  const qc = useQueryClient()
  const [name, setName] = useState(rider?.display_name ?? '')
  const [email, setEmail] = useState(rider?.email ?? '')
  const [phone, setPhone] = useState(rider?.phone ?? '')
  const [assigned, setAssigned] = useState<string[]>(rider?.vehicle_ids ?? [])
  const [secret, setSecret] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () =>
      rider
        ? api.updateRider(rider.user_id, { display_name: name, phone: phone.trim() || null, vehicle_ids: assigned })
        : api.createRider({ email, display_name: name, phone: phone.trim() || null, vehicle_ids: assigned }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ['riders'] })
      if ('initial_password' in r) setSecret((r as CreatedRider).initial_password)
      else {
        toast.success('Rider updated')
        onClose()
      }
    },
  })
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{secret ? 'Rider created' : rider ? `Edit ${rider.display_name}` : 'Add rider'}</DialogTitle>
          <DialogDescription>
            {secret
              ? `Share this temporary password with ${email} through a secure channel. They set their own at first sign-in.`
              : 'Critical battery warnings for the assigned vehicles are sent to this phone (SMS or WhatsApp).'}
          </DialogDescription>
        </DialogHeader>
        {secret ? (
          <>
            <SecretOnce label="Temporary password" value={secret} />
            <DialogFooter>
              <Button onClick={onClose}>Done</Button>
            </DialogFooter>
          </>
        ) : (
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate()
            }}
          >
            {save.error && <Alert variant="destructive">{errText(save.error, 'Could not save the rider.')}</Alert>}
            <div className="grid gap-1.5">
              <Label htmlFor="r-name">Full name</Label>
              <Input id="r-name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            {!rider && (
              <div className="grid gap-1.5">
                <Label htmlFor="r-email">Sign-in e-mail</Label>
                <Input id="r-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
            )}
            <div className="grid gap-1.5">
              <Label htmlFor="r-phone">Mobile number</Label>
              <Input
                id="r-phone"
                inputMode="tel"
                autoComplete="off"
                placeholder="+91 98xxx xxxxx"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                International format (+91…). Leave empty to skip text alerts for this rider.
              </p>
            </div>
            <div className="grid gap-1.5">
              <Label>Assigned vehicles</Label>
              <VehiclePicker all={vehicles} value={assigned} onChange={setAssigned} owners={owners} />
              <p className="text-xs text-muted-foreground">A vehicle has one rider; choosing it here moves it.</p>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" disabled={save.isPending}>
                {save.isPending && <Loader2 className="animate-spin" />}
                {rider ? 'Save' : 'Create rider'}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

const STATUS_TONE: Record<OutboundMessageOut['status'], 'default' | 'secondary' | 'outline' | 'destructive'> = {
  sent: 'default',
  queued: 'secondary',
  simulated: 'outline',
  failed: 'destructive',
}

export function RidersPage() {
  const isAdmin = useAuth((s) => hasRole(s.me, 'admin'))
  const [editing, setEditing] = useState<RiderOut | 'new' | null>(null)
  const riders = useQuery({ queryKey: ['riders'], queryFn: api.riders })
  const fleet = useQuery({ queryKey: ['fleet-ids'], queryFn: api.fleet, staleTime: 60_000 })
  const outbox = useQuery({ queryKey: ['messages'], queryFn: () => api.messages(30), refetchInterval: 4000 })
  const test = useMutation({
    mutationFn: (id: string) => api.riderTestMessage(id),
    onSuccess: (m) => {
      void outbox.refetch()
      if (m.status === 'simulated') toast.message('Recorded as simulated', { description: m.error ?? 'Text alerts are not configured.' })
      else toast.success(`Test ${m.channel === 'sms' ? 'SMS' : 'WhatsApp'} queued to ${m.to_masked}`)
    },
    onError: (e) => toast.error(errText(e, 'Could not send the test message.')),
  })

  const vehicles = (fleet.data ?? []).map((v) => v.vehicle_id).sort()
  const owners: Record<string, string> = {}
  for (const r of riders.data ?? []) for (const v of r.vehicle_ids) owners[v] = r.display_name.split(' ')[0]
  const names: Record<string, string> = Object.fromEntries((riders.data ?? []).map((r) => [r.user_id, r.display_name]))
  const status = outbox.data?.status

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Riders"
        description="Who rides which vehicle, and where their Critical battery warnings are sent."
        actions={
          isAdmin ? (
            <Button onClick={() => setEditing('new')}>
              <UserPlus /> Add rider
            </Button>
          ) : undefined
        }
      />

      {status && (
        <Alert className="flex items-start gap-2">
          <MessageCircle className="mt-0.5 size-4 shrink-0" />
          {status.channel !== 'simulated' ? (
            <span>
              <strong>{status.channel === 'sms' ? 'SMS' : 'WhatsApp'} alerts are on</strong> ({status.provider}
              {status.sandbox ? ', sandbox: each rider must first send the join code to the sandbox number' : ''}).
              Sends {status.sends.toLowerCase()}.
            </span>
          ) : (
            <span>
              <strong>Text alerts are not configured</strong>: messages are recorded below as “simulated” and not sent.
              Add the Twilio keys to <code>.env</code> to send them (see README).
            </span>
          )}
        </Alert>
      )}

      <Card>
        <CardContent className="p-0">
          {riders.isPending ? (
            <div className="p-6">
              <Spinner />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Rider</TableHead>
                  <TableHead>Mobile number</TableHead>
                  <TableHead>Vehicles</TableHead>
                  <TableHead>Last sign-in</TableHead>
                  {isAdmin && <TableHead className="text-right">Actions</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {(riders.data ?? []).length === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="text-center text-sm text-muted-foreground">
                      No riders yet.
                    </TableCell>
                  </TableRow>
                )}
                {(riders.data ?? []).map((r) => (
                  <TableRow key={r.user_id}>
                    <TableCell>
                      <div className="font-medium">{r.display_name}</div>
                      <div className="text-xs text-muted-foreground">{r.email}</div>
                    </TableCell>
                    <TableCell className="tabular">
                      {r.phone ?? <span className="text-muted-foreground">Not set</span>}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {r.vehicle_ids.length ? (
                          r.vehicle_ids.map((v) => (
                            <Badge key={v} variant="secondary">
                              {v}
                            </Badge>
                          ))
                        ) : (
                          <span className="text-xs text-muted-foreground">None</span>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {r.last_login_at ? new Date(r.last_login_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : 'Never'}
                    </TableCell>
                    {isAdmin && (
                      <TableCell className="text-right whitespace-nowrap">
                        <Button size="sm" variant="outline" onClick={() => setEditing(r)}>
                          <Pencil /> Edit
                        </Button>{' '}
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={!r.phone || test.isPending}
                          title={r.phone ? 'Send a test message' : 'Add a number first'}
                          onClick={() => test.mutate(r.user_id)}
                        >
                          <Send /> Test
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Message outbox</CardTitle>
          <p className="text-xs text-muted-foreground">Every rider message, sent or simulated. Numbers are masked.</p>
        </CardHeader>
        <CardContent>
          {(outbox.data?.messages ?? []).length === 0 ? (
            <p className="text-sm text-muted-foreground">No messages yet. They appear when a vehicle with a rider turns Critical.</p>
          ) : (
            <ul className="grid gap-2">
              {outbox.data!.messages.map((m) => (
                <li key={m.message_id} className="rounded-lg border p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={STATUS_TONE[m.status]}>{m.status}</Badge>
                    <span className="font-medium">{names[m.rider_user_id] ?? 'Rider'}</span>
                    <span className="tabular text-xs text-muted-foreground">{m.to_masked}</span>
                    {m.vehicle_id && <Badge variant="outline">{m.vehicle_id}</Badge>}
                    <span className="tabular ml-auto text-xs text-muted-foreground">{clock(m.created_at)}</span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-xs whitespace-pre-line text-muted-foreground">{m.body}</p>
                  {m.error && <p className="mt-1 text-xs text-destructive">{m.error}</p>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {editing && (
        <RiderDialog
          rider={editing === 'new' ? null : editing}
          vehicles={vehicles}
          owners={owners}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  )
}
