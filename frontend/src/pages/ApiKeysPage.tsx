import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { KeyRound, Loader2, Plus, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { DataTable } from '@/components/DataTable'
import { columnHelper } from '@/lib/table'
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
import { Alert, Badge, Card, CardContent, Input, Label } from '@/components/ui/primitives'
import type { ApiKeyOut } from '@/types/contracts'

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—')

const schema = z.object({ name: z.string().trim().min(1, 'Name the key (e.g. "Depot gateway")').max(120) })

function CreateKeyDialog() {
  const [open, setOpen] = useState(false)
  const [created, setCreated] = useState<string | null>(null)
  const qc = useQueryClient()
  const form = useForm<{ name: string }>({ resolver: zodResolver(schema), defaultValues: { name: '' } })
  const create = useMutation({
    mutationFn: (name: string) => api.createApiKey(name),
    onSuccess: (k) => {
      setCreated(k.api_key)
      void qc.invalidateQueries({ queryKey: ['apiKeys'] })
    },
  })
  const close = (o: boolean) => {
    setOpen(o)
    if (!o) {
      setCreated(null)
      form.reset()
      create.reset()
    }
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <Button onClick={() => setOpen(true)}>
        <Plus /> Create API key
      </Button>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{created ? 'API key created' : 'Create API key'}</DialogTitle>
          <DialogDescription>
            Keys let devices and gateways send telemetry for your organization's vehicles
            (<code>X-API-Key</code> header).
          </DialogDescription>
        </DialogHeader>
        {created ? (
          <>
            <SecretOnce label="API key" value={created} />
            <DialogFooter>
              <Button onClick={() => close(false)}>Done</Button>
            </DialogFooter>
          </>
        ) : (
          <form className="grid gap-4" onSubmit={form.handleSubmit((v) => create.mutate(v.name))} noValidate>
            {create.error && (
              <Alert variant="destructive">
                {create.error instanceof ApiError ? create.error.message : 'Could not create the key.'}
              </Alert>
            )}
            <div className="grid gap-1.5">
              <Label htmlFor="key-name">Name</Label>
              <Input id="key-name" placeholder="e.g. Depot gateway" {...form.register('name')} aria-invalid={!!form.formState.errors.name} />
              {form.formState.errors.name && <p className="text-xs text-destructive">{form.formState.errors.name.message}</p>}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => close(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? <Loader2 className="animate-spin" /> : <KeyRound />}
                Create key
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

function RevokeButton({ k }: { k: ApiKeyOut }) {
  const [open, setOpen] = useState(false)
  const qc = useQueryClient()
  const revoke = useMutation({
    mutationFn: () => api.revokeApiKey(k.key_id),
    onSuccess: () => {
      toast.success(`Revoked ${k.name}`)
      void qc.invalidateQueries({ queryKey: ['apiKeys'] })
      setOpen(false)
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not revoke'),
  })
  if (k.revoked_at) return <span className="text-xs text-muted-foreground">Revoked {fmt(k.revoked_at)}</span>
  return (
    <>
      <Button variant="ghost" size="sm" className="text-destructive" onClick={() => setOpen(true)}>
        <Trash2 /> Revoke
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Revoke “{k.name}”?</DialogTitle>
            <DialogDescription>
              Devices using <code>{k.prefix}…</code> will be rejected immediately. This cannot be undone;
              you can create a new key instead.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
              {revoke.isPending ? <Loader2 className="animate-spin" /> : <Trash2 />} Revoke key
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

const h = columnHelper<ApiKeyOut>()
const columns = h.columns([
  h.accessor('name', { header: 'Name', cell: (c) => <span className="font-medium">{c.getValue()}</span>, sortFn: 'text' }),
  h.accessor('prefix', { header: 'Key', cell: (c) => <code className="text-xs">{c.getValue()}…</code> }),
  h.accessor((r) => r.scopes.join(', '), {
    id: 'scopes',
    header: 'Scopes',
    cell: (c) => <Badge variant="secondary">{c.getValue()}</Badge>,
  }),
  h.accessor('created_at', { header: 'Created', cell: (c) => fmt(c.getValue()), sortFn: 'text' }),
  h.accessor('last_used_at', { header: 'Last used', cell: (c) => fmt(c.getValue()), sortFn: 'text' }),
  h.display({ id: 'actions', header: () => <span className="sr-only">Actions</span>, cell: (c) => <RevokeButton k={c.row.original} /> }),
])

export function ApiKeysPage() {
  const keys = useQuery({ queryKey: ['apiKeys'], queryFn: api.apiKeys })
  return (
    <>
      <PageHeader
        title="API keys"
        description="Machine credentials for telematics gateways and integrations. Each key can only send telemetry for this organization's vehicles."
        actions={<CreateKeyDialog />}
      />
      <Card>
        <CardContent className="pt-4">
          {keys.isLoading ? (
            <Spinner />
          ) : (
            <DataTable
              ariaLabel="API keys"
              columns={columns}
              data={keys.data ?? []}
              getRowId={(k) => k.key_id}
              initialSorting={[{ id: 'created_at', desc: true }]}
              emptyText="No API keys yet."
            />
          )}
        </CardContent>
      </Card>
    </>
  )
}
