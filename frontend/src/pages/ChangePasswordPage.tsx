import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import type { z } from 'zod'
import { passwordSchema } from '@/lib/schemas'
import { KeyRound, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { Brand } from '@/components/Brand'
import { Button } from '@/components/ui/button'
import { Alert, Card, Input, Label } from '@/components/ui/primitives'
import { api } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { useAuth } from '@/stores/auth'

type FormValues = z.infer<typeof passwordSchema>

export function ChangePasswordPage() {
  const { me, setMe } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const form = useForm<FormValues>({
    resolver: zodResolver(passwordSchema),
    defaultValues: { current: '', next: '', confirm: '' },
  })
  const pending = me?.must_change_password

  const onSubmit = form.handleSubmit(async (v) => {
    setError(null)
    try {
      await api.changePassword(v.current, v.next)
      setMe(await api.me())
      toast.success('Password updated. Other sessions were signed out.')
      navigate('/fleet', { replace: true })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not update the password.')
    }
  })

  const field = (name: keyof FormValues, label: string, autoComplete: string) => (
    <div className="grid gap-1.5">
      <Label htmlFor={name}>{label}</Label>
      <Input
        id={name}
        type="password"
        autoComplete={autoComplete}
        aria-invalid={!!form.formState.errors[name]}
        {...form.register(name)}
      />
      {form.formState.errors[name] && (
        <p className="text-xs text-destructive">{form.formState.errors[name]?.message}</p>
      )}
    </div>
  )

  return (
    <div className="grid min-h-screen place-items-center bg-muted p-6">
      <Card className="w-full max-w-md p-8">
        <Brand />
        <h1 className="mt-6 text-xl font-semibold">
          {pending ? 'Set a new password' : 'Change password'}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {pending
            ? 'Your account uses a temporary password. Choose your own to continue.'
            : 'Changing your password signs out your other sessions.'}
        </p>
        <form className="mt-6 grid gap-4" onSubmit={onSubmit} noValidate>
          {error && <Alert variant="destructive">{error}</Alert>}
          {field('current', pending ? 'Temporary password' : 'Current password', 'current-password')}
          {field('next', 'New password (12+ characters)', 'new-password')}
          {field('confirm', 'Confirm new password', 'new-password')}
          <div className="flex gap-2">
            <Button type="submit" disabled={form.formState.isSubmitting} className="flex-1">
              {form.formState.isSubmitting ? <Loader2 className="animate-spin" /> : <KeyRound />}
              Update password
            </Button>
            {!pending && (
              <Button type="button" variant="outline" onClick={() => navigate(-1)}>
                Cancel
              </Button>
            )}
          </div>
        </form>
      </Card>
    </div>
  )
}
