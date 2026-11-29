import { useEffect, useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Eye, KeyRound, Loader2, Lock } from 'lucide-react'
import { api } from '@/api/endpoints'
import { Brand } from '@/components/Brand'
import { Button } from '@/components/ui/button'
import { Alert, Card, Input, Label } from '@/components/ui/primitives'
import { ApiError } from '@/api/http'
import { safeNext } from '@/lib/redirect'
import { useAuth } from '@/stores/auth'

const schema = z.object({
  email: z.email('Enter a valid work e-mail'),
  password: z.string().min(1, 'Enter your password'),
})
type FormValues = z.infer<typeof schema>

export function LoginPage() {
  const { status, me, login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [error, setError] = useState<string | null>(null)
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { email: '', password: '' } })
  const [demoAvailable, setDemoAvailable] = useState(false)
  const [demoAdmin, setDemoAdmin] = useState<{ email: string; password: string } | null>(null)
  useEffect(() => {
    let alive = true
    api
      .demoAccess()
      .then((a) => {
        if (!alive) return
        setDemoAvailable(a.viewer)
        setDemoAdmin(a.admin)
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [])
  const [demoBusy, setDemoBusy] = useState(false)
  const enterDemo = async () => {
    setError(null)
    setDemoBusy(true)
    try {
      useAuth.getState().setMe(await api.demoLogin())
      navigate(safeNext(params.get('next')), { replace: true })
    } catch {
      setError('The demo viewer is not available right now.')
    } finally {
      setDemoBusy(false)
    }
  }

  if (status === 'authenticated' && me) {
    return <Navigate to={me.must_change_password ? '/change-password' : safeNext(params.get('next'))} replace />
  }

  const onSubmit = form.handleSubmit(async (v) => {
    setError(null)
    try {
      const m = await login(v.email, v.password)
      navigate(m.must_change_password ? '/change-password' : safeNext(params.get('next')), { replace: true })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach the server. Try again.')
    }
  })

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-[#064e3b] p-10 text-emerald-50 lg:flex">
        <div className="flex items-center gap-2 text-white">
          <Brand compact />
          <span className="font-semibold">ThermaGuard</span>
        </div>
        <div>
          <h2 className="text-3xl font-semibold leading-tight text-white">
            Explainable thermal-safety intelligence for EV fleets.
          </h2>
          <p className="mt-3 max-w-md text-emerald-100/90">
            Early-warning signals from battery telemetry, with the evidence behind every alert and a
            clear next step for your operators.
          </p>
        </div>
        <p className="text-xs text-emerald-100/70">
          Advisory decision support only. Not a certified safety system; the vehicle BMS retains
          authority. Demo telemetry is synthetic.
        </p>
      </div>

      <div className="flex items-center justify-center bg-background p-6">
        <Card className="w-full max-w-sm border-0 p-0 shadow-none sm:border sm:p-8 sm:shadow-xs">
          <div className="mb-6 lg:hidden">
            <Brand />
          </div>
          <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-1 text-sm text-muted-foreground">Use your organization account.</p>
          {demoAdmin && (
            <div className="mt-5 grid gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm" aria-label="Jury demo login">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-900">
                <KeyRound className="size-4" aria-hidden="true" /> Jury demo login (full admin)
              </div>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                <dt className="text-muted-foreground">E-mail</dt>
                <dd className="font-mono break-all select-all">{demoAdmin.email}</dd>
                <dt className="text-muted-foreground">Password</dt>
                <dd className="font-mono break-all select-all">{demoAdmin.password}</dd>
              </dl>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  form.setValue('email', demoAdmin.email, { shouldValidate: true })
                  form.setValue('password', demoAdmin.password, { shouldValidate: true })
                }}
              >
                Fill in the admin login
              </Button>
              <p className="text-[11px] text-muted-foreground">
                Demo account with synthetic data only. Please do not change its password.
              </p>
            </div>
          )}
          <form className="mt-6 grid gap-4" onSubmit={onSubmit} noValidate>
            {error && <Alert variant="destructive">{error}</Alert>}
            <div className="grid gap-1.5">
              <Label htmlFor="email">Work e-mail</Label>
              <Input
                id="email"
                type="email"
                autoComplete="username"
                autoFocus
                aria-invalid={!!form.formState.errors.email}
                {...form.register('email')}
              />
              {form.formState.errors.email && (
                <p className="text-xs text-destructive">{form.formState.errors.email.message}</p>
              )}
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                aria-invalid={!!form.formState.errors.password}
                {...form.register('password')}
              />
              {form.formState.errors.password && (
                <p className="text-xs text-destructive">{form.formState.errors.password.message}</p>
              )}
            </div>
            <Button type="submit" disabled={form.formState.isSubmitting} className="mt-1">
              {form.formState.isSubmitting ? <Loader2 className="animate-spin" /> : <Lock />}
              Sign in
            </Button>
          </form>
          {demoAvailable && (
            <div className="mt-5 grid gap-2 border-t pt-5">
              <Button type="button" variant="outline" onClick={enterDemo} disabled={demoBusy}>
                {demoBusy ? <Loader2 className="animate-spin" /> : <Eye />}
                Explore as demo viewer (read-only)
              </Button>
              <p className="text-center text-xs text-muted-foreground">
                No password needed. Look around the live demo; changes are disabled.
              </p>
            </div>
          )}
          {import.meta.env.DEV && (
            <p className="mt-6 rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
              Local demo: accounts are in <code>data/demo_credentials.md</code>.
            </p>
          )}
        </Card>
      </div>
    </div>
  )
}
