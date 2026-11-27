import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { KeyRound, Loader2, MoreHorizontal, ShieldCheck, UserPlus, UserX, UserCheck } from 'lucide-react'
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
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/overlays'
import { Alert, Badge, Card, CardContent, Input, Label } from '@/components/ui/primitives'
import { useAuth } from '@/stores/auth'
import type { Role, UserOut } from '@/types/contracts'

const ROLES: { value: Role; label: string; hint: string }[] = [
  { value: 'viewer', label: 'Viewer', hint: 'Read-only access to fleet and incidents' },
  { value: 'operator', label: 'Operator', hint: 'Can acknowledge incidents' },
  { value: 'admin', label: 'Admin', hint: 'Manages users, API keys and simulations' },
]

const inviteSchema = z.object({
  email: z.email('Enter a valid e-mail'),
  display_name: z.string().trim().min(1, 'Enter a name').max(120),
  role: z.enum(['viewer', 'operator', 'admin']),
})
type InviteValues = z.infer<typeof inviteSchema>

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : 'Never')

function InviteDialog() {
  const [open, setOpen] = useState(false)
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null)
  const qc = useQueryClient()
  const form = useForm<InviteValues>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { email: '', display_name: '', role: 'viewer' },
  })
  const create = useMutation({
    mutationFn: api.createUser,
    onSuccess: (u) => {
      setSecret({ email: u.email, password: u.initial_password })
      void qc.invalidateQueries({ queryKey: ['users'] })
    },
  })
  const close = (o: boolean) => {
    setOpen(o)
    if (!o) {
      setSecret(null)
      form.reset()
      create.reset()
    }
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <Button onClick={() => setOpen(true)}>
        <UserPlus /> Invite user
      </Button>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{secret ? 'User created' : 'Invite user'}</DialogTitle>
          <DialogDescription>
            {secret
              ? `Share this temporary password with ${secret.email} through a secure channel. They must change it at first sign-in.`
              : 'The user receives a temporary password and must set their own at first sign-in.'}
          </DialogDescription>
        </DialogHeader>
        {secret ? (
          <>
            <SecretOnce label="Temporary password" value={secret.password} />
            <DialogFooter>
              <Button onClick={() => close(false)}>Done</Button>
            </DialogFooter>
          </>
        ) : (
          <form className="grid gap-4" onSubmit={form.handleSubmit((v) => create.mutate(v))} noValidate>
            {create.error && (
              <Alert variant="destructive">
                {create.error instanceof ApiError ? create.error.message : 'Could not create the user.'}
              </Alert>
            )}
            <div className="grid gap-1.5">
              <Label htmlFor="inv-email">Work e-mail</Label>
              <Input id="inv-email" type="email" autoComplete="off" {...form.register('email')} aria-invalid={!!form.formState.errors.email} />
              {form.formState.errors.email && <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>}
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="inv-name">Full name</Label>
              <Input id="inv-name" autoComplete="off" {...form.register('display_name')} aria-invalid={!!form.formState.errors.display_name} />
              {form.formState.errors.display_name && <p className="text-xs text-destructive">{form.formState.errors.display_name.message}</p>}
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="inv-role">Role</Label>
              <Controller
                control={form.control}
                name="role"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="inv-role">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {ROLES.map((r) => (
                        <SelectItem key={r.value} value={r.value}>
                          {r.label} — {r.hint}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => close(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? <Loader2 className="animate-spin" /> : <UserPlus />}
                Create user
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

function RowActions({ user, self }: { user: UserOut; self: boolean }) {
  const qc = useQueryClient()
  const [temp, setTemp] = useState<string | null>(null)
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : 'Action failed')
  const update = useMutation({
    mutationFn: (body: { role?: Role; is_active?: boolean }) => api.updateUser(user.user_id, body),
    onSuccess: () => {
      toast.success(`Updated ${user.email}`)
      void qc.invalidateQueries({ queryKey: ['users'] })
    },
    onError,
  })
  const reset = useMutation({
    mutationFn: () => api.resetPassword(user.user_id),
    onSuccess: (r) => {
      setTemp(r.temporary_password)
      void qc.invalidateQueries({ queryKey: ['users'] })
    },
    onError,
  })
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" aria-label={`Actions for ${user.email}`} onClick={(e) => e.stopPropagation()}>
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuLabel>Change role</DropdownMenuLabel>
          {ROLES.filter((r) => r.value !== user.role).map((r) => (
            <DropdownMenuItem key={r.value} disabled={self} onSelect={() => update.mutate({ role: r.value })}>
              <ShieldCheck /> Make {r.label.toLowerCase()}
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => reset.mutate()}>
            <KeyRound /> Reset password
          </DropdownMenuItem>
          {user.is_active ? (
            <DropdownMenuItem disabled={self} onSelect={() => update.mutate({ is_active: false })} className="text-destructive">
              <UserX /> Deactivate (signs out now)
            </DropdownMenuItem>
          ) : (
            <DropdownMenuItem onSelect={() => update.mutate({ is_active: true })}>
              <UserCheck /> Reactivate
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <Dialog open={!!temp} onOpenChange={(o) => !o && setTemp(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Password reset</DialogTitle>
            <DialogDescription>
              {user.email}'s sessions were signed out. They must change this temporary password at
              next sign-in.
            </DialogDescription>
          </DialogHeader>
          {temp && <SecretOnce label="Temporary password" value={temp} />}
          <DialogFooter>
            <Button onClick={() => setTemp(null)}>Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

export function UsersPage() {
  const me = useAuth((s) => s.me)!
  const users = useQuery({ queryKey: ['users'], queryFn: api.users })
  const h = columnHelper<UserOut>()
  const columns = h.columns([
    h.accessor('display_name', {
      header: 'Name',
      cell: (c) => (
        <div>
          <div className="font-medium">
            {c.getValue()} {c.row.original.user_id === me.user_id && <Badge variant="outline">You</Badge>}
          </div>
          <div className="text-xs text-muted-foreground">{c.row.original.email}</div>
        </div>
      ),
      sortFn: 'text',
    }),
    h.accessor('role', {
      header: 'Role',
      cell: (c) => <Badge variant={c.getValue() === 'admin' ? 'default' : 'secondary'} className="capitalize">{c.getValue()}</Badge>,
      sortFn: 'text',
    }),
    h.accessor((r) => (r.is_active ? (r.must_change_password ? 'Pending first sign-in' : 'Active') : 'Deactivated'), {
      id: 'status',
      header: 'Status',
      cell: (c) => <span className={c.row.original.is_active ? '' : 'text-muted-foreground'}>{c.getValue()}</span>,
    }),
    h.accessor('last_login_at', { header: 'Last sign-in', cell: (c) => fmt(c.getValue()), sortFn: 'text' }),
    h.display({
      id: 'actions',
      header: () => <span className="sr-only">Actions</span>,
      cell: (c) => <RowActions user={c.row.original} self={c.row.original.user_id === me.user_id} />,
    }),
  ])

  return (
    <>
      <PageHeader
        title="Users & roles"
        description={`People in ${me.org_name}. Admins manage users and keys; operators acknowledge incidents; viewers are read-only.`}
        actions={<InviteDialog />}
      />
      <Card>
        <CardContent className="pt-4">
          {users.isLoading ? (
            <Spinner />
          ) : (
            <DataTable
              ariaLabel="Users"
              columns={columns}
              data={users.data ?? []}
              getRowId={(u) => u.user_id}
              searchPlaceholder="Search users…"
              initialSorting={[{ id: 'display_name', desc: false }]}
            />
          )}
        </CardContent>
      </Card>
    </>
  )
}
