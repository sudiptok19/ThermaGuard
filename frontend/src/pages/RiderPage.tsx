// SIMULATED rider app: what the rider of one vehicle would see on their phone.
// Advisory only: it tells the rider to get to safety. It never commands the vehicle or the BMS.
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, BellOff, BellRing, CircleCheck, CircleHelp, Eye, PhoneCall, Smartphone } from 'lucide-react'
import { api } from '@/api/endpoints'
import { Spinner } from '@/components/common'
import { useLiveSocket } from '@/hooks/useLiveSocket'
import { clock } from '@/lib/format'
import { currentPushState, disablePush, enablePush, type PushState } from '@/lib/push'
import { riderScreen, secondsToEscalation, type RiderScreen } from '@/lib/rider'
import { useNow } from '@/lib/useNow'
import { cn } from '@/lib/utils'
import { useAuth } from '@/stores/auth'
import { useLive } from '@/stores/live'
import type { RiderAlertView } from '@/types/contracts'

/** Repeating two-tone alarm while a Critical warning is unacknowledged (after the user enables sound). */
function useAlarm(active: boolean, enabled: boolean) {
  const ctx = useRef<AudioContext | null>(null)
  useEffect(() => {
    if (!active) return
    const beep = () => {
      navigator.vibrate?.([300, 150, 300])
      if (!enabled) return
      const ac = (ctx.current ??= new AudioContext())
      for (const [i, f] of [880, 660].entries()) {
        const o = ac.createOscillator()
        const g = ac.createGain()
        o.frequency.value = f
        g.gain.value = 0.08
        o.connect(g).connect(ac.destination)
        const t = ac.currentTime + i * 0.22
        o.start(t)
        o.stop(t + 0.18)
      }
    }
    beep()
    const id = window.setInterval(beep, 2500)
    return () => window.clearInterval(id)
  }, [active, enabled])
}

function Steps({ steps, light = false }: { steps: string[]; light?: boolean }) {
  return (
    <ol className="mt-4 grid gap-2">
      {steps.map((s, i) => (
        <li key={i} className="flex gap-3 text-[15px] leading-snug">
          <span
            className={cn(
              'tabular mt-px flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-bold',
              light ? 'bg-white/20 text-white' : 'bg-muted text-foreground',
            )}
          >
            {i + 1}
          </span>
          <span>{s}</span>
        </li>
      ))}
    </ol>
  )
}

function CriticalScreen({
  view,
  timeoutS,
  onAck,
  acking,
}: {
  view: RiderAlertView
  timeoutS: number
  onAck: () => void
  acking: boolean
}) {
  const now = useNow(1000)
  const left = secondsToEscalation(view, timeoutS, now)
  return (
    <div
      role="alertdialog"
      aria-labelledby="rider-title"
      className="flex flex-1 flex-col bg-[var(--status-critical-bg)] px-5 py-6 text-[var(--status-critical-fg)]"
    >
      <AlertTriangle className="size-12 animate-pulse" aria-hidden="true" />
      <h2 id="rider-title" className="mt-3 text-2xl leading-tight font-bold">
        {view.alert.title}
      </h2>
      <p className="mt-2 text-[15px] text-white/90">{view.alert.message}</p>
      <Steps steps={view.alert.steps} light />
      <div className="mt-auto pt-6">
        <button
          type="button"
          onClick={onAck}
          disabled={acking}
          className="w-full rounded-xl bg-white px-4 py-4 text-base font-bold text-[var(--status-critical-bg)] shadow-sm disabled:opacity-60"
        >
          I have stopped and moved away
        </button>
        <p className="mt-2 text-center text-xs text-white/85" aria-live="polite">
          {view.unresponsive_at
            ? 'No response yet: fleet support has been alerted and will contact you.'
            : `Fleet support will be alerted if you don't respond in ${left} s.`}
        </p>
      </div>
    </div>
  )
}

function Notice({
  icon: Icon,
  tone,
  view,
  extra,
}: {
  icon: typeof Eye
  tone: string
  view: RiderAlertView
  extra?: string
}) {
  return (
    <div className="px-5 py-6">
      <div className={cn('rounded-2xl border border-l-4 bg-card p-4', tone)}>
        <div className="flex items-center gap-2">
          <Icon className="size-5" aria-hidden="true" />
          <h2 className="text-lg font-semibold">{view.alert.title}</h2>
        </div>
        <p className="mt-1 text-sm text-muted-foreground">{view.alert.message}</p>
        {extra && <p className="mt-2 text-sm font-medium">{extra}</p>}
        <Steps steps={view.alert.steps} />
        <p className="mt-3 text-xs text-muted-foreground tabular">Received {clock(view.delivered_at)}</p>
      </div>
    </div>
  )
}

function Body({
  screen,
  view,
  timeoutS,
  onAck,
  acking,
}: {
  screen: RiderScreen
  view: RiderAlertView | null
  timeoutS: number
  onAck: () => void
  acking: boolean
}) {
  if (screen === 'critical' && view)
    return <CriticalScreen view={view} timeoutS={timeoutS} onAck={onAck} acking={acking} />
  if (screen === 'critical_acked' && view)
    return (
      <Notice
        icon={AlertTriangle}
        tone="border-l-[var(--status-critical-bg)] [&_h2]:text-[var(--status-critical-bg)] [&_svg]:text-[var(--status-critical-bg)]"
        view={view}
        extra={`You confirmed at ${clock(view.acknowledged_at!)}. Stay away from the vehicle until fleet support tells you otherwise.`}
      />
    )
  if (screen === 'advisory' && view)
    return <Notice icon={Eye} tone="border-l-[var(--status-watch-bg)]" view={view} />
  if (screen === 'monitoring' && view)
    return <Notice icon={CircleHelp} tone="border-l-[var(--status-unknown-bg)]" view={view} />
  if (screen === 'cleared' && view)
    return <Notice icon={CircleCheck} tone="border-l-green-600" view={view} />
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
      <CircleCheck className="size-10 text-green-700" aria-hidden="true" />
      <h2 className="mt-3 text-lg font-semibold">No battery warnings</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        ThermaGuard is monitoring your battery. You will be warned here if anything needs attention.
      </p>
    </div>
  )
}

const PUSH_TEXT: Record<PushState, string> = {
  on: 'Alerts on this phone: on. Warnings appear even while you use navigation.',
  off: 'Get warnings on top of your navigation app.',
  denied: 'Notifications are blocked for this site. Allow them in the browser settings.',
  unsupported: 'This browser cannot show background alerts. Use Chrome on Android.',
  insecure: 'Background alerts need a secure (https) page. See the README for phone setup.',
}

/** Plain reason when the browser refuses to create a push subscription. */
function pushErrorText(err: unknown): string {
  const brave = 'brave' in navigator
  if (brave) {
    return 'Brave blocks web push by default: turn on brave://settings/privacy → "Use Google services for push messaging", relaunch, and try again.'
  }
  const msg = err instanceof Error ? err.message : ''
  if (/push service|AbortError|registration failed/i.test(msg)) {
    return 'This browser could not reach its push service. Try Chrome, or check that push messaging is allowed.'
  }
  return `Could not turn on alerts${msg ? ` (${msg})` : ''}. Try again.`
}

/** Register this phone for Web Push so warnings show over other apps (e.g. navigation). */
function PhoneAlerts({ vehicleId }: { vehicleId: string }) {
  const [state, setState] = useState<PushState | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    void currentPushState().then(setState).catch(() => setState('unsupported'))
  }, [])
  if (state === null) return null
  const toggle = async () => {
    setBusy(true)
    setError(null)
    try {
      setState(state === 'on' ? await disablePush() : await enablePush(vehicleId))
    } catch (err) {
      setError(pushErrorText(err))
    } finally {
      setBusy(false)
    }
  }
  const canToggle = state === 'on' || state === 'off'
  return (
    <div className={cn('flex items-center gap-2 border-b px-4 py-2 text-xs', state === 'on' ? 'bg-accent' : 'bg-muted/60')}>
      <Smartphone className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="min-w-0 flex-1 text-muted-foreground" aria-live="polite">
        {error ?? PUSH_TEXT[state]}
      </span>
      {canToggle && (
        <button
          type="button"
          onClick={toggle}
          disabled={busy}
          className={cn(
            'shrink-0 rounded-md px-2.5 py-1 font-semibold disabled:opacity-60',
            state === 'on' ? 'border bg-background text-foreground' : 'bg-primary text-primary-foreground',
          )}
        >
          {state === 'on' ? 'Turn off' : 'Enable alerts'}
        </button>
      )}
    </div>
  )
}

export function RiderPage() {
  const isRider = useAuth((s) => s.me?.role === 'rider')
  // Staff get live updates over the fleet socket; riders (no fleet access) poll their own inbox.
  useLiveSocket({ toasts: false, enabled: !isRider })
  const { vehicleId = '' } = useParams()
  const upsert = useLive((s) => s.upsertRider)
  const view = useLive((s) => s.rider[vehicleId] ?? null)
  const socket = useLive((s) => s.socket)
  const connected = isRider ? true : socket === 'open'
  const [sound, setSound] = useState(false)

  const inbox = useQuery({
    queryKey: ['rider', vehicleId],
    queryFn: () => api.riderInbox(vehicleId),
    retry: false,
    refetchInterval: isRider ? 3000 : false,
  })
  useEffect(() => {
    if (inbox.data?.current) upsert(inbox.data.current)
  }, [inbox.data, upsert])

  const ack = useMutation({
    mutationFn: (id: string) => api.riderAck(id),
    onSuccess: (v) => upsert(v),
  })

  const screen = riderScreen(view)
  useAlarm(screen === 'critical', sound)
  const timeoutS = inbox.data?.ack_timeout_s ?? 60

  return (
    <div className="min-h-screen bg-muted px-4 py-6">
      <p className="mx-auto mb-3 max-w-[390px] text-center text-xs text-muted-foreground">
        <strong className="text-foreground">Simulated rider app</strong> · {vehicleId} · synthetic data ·
        advisory only, never controls the vehicle
      </p>
      <div className="mx-auto flex min-h-[720px] max-w-[390px] flex-col overflow-hidden rounded-[2rem] border-8 border-foreground/90 bg-background shadow-xl">
        <header className="flex items-center gap-2 border-b px-4 py-3">
          {isRider && (
            <Link to="/my" className="rounded-md p-1 text-muted-foreground hover:bg-muted" aria-label="My vehicles">
              <ArrowLeft className="size-4" />
            </Link>
          )}
          <span className="text-sm font-semibold">ThermaGuard Rider</span>
          <span className="text-xs text-muted-foreground">{vehicleId}</span>
          <span
            className={cn(
              'ml-auto size-2 rounded-full',
              connected && !inbox.isError ? 'bg-green-600' : 'bg-[var(--status-unknown-bg)]',
            )}
            title={connected ? 'Connected' : 'Reconnecting…'}
            aria-label={connected ? 'Connected' : 'Reconnecting'}
          />
          <button
            type="button"
            onClick={() => setSound((s) => !s)}
            className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-pressed={sound}
            aria-label={sound ? 'Mute alarm sound' : 'Enable alarm sound'}
            title={sound ? 'Alarm sound on' : 'Tap to enable alarm sound'}
          >
            {sound ? <BellRing className="size-4" /> : <BellOff className="size-4" />}
          </button>
        </header>
        {!inbox.isError && <PhoneAlerts vehicleId={vehicleId} />}
        {inbox.isPending ? (
          <div className="flex flex-1 items-center justify-center">
            <Spinner />
          </div>
        ) : inbox.isError ? (
          <p className="p-6 text-sm text-muted-foreground">This vehicle is not available to your account.</p>
        ) : (
          <Body
            screen={screen}
            view={view}
            timeoutS={timeoutS}
            onAck={() => view && ack.mutate(view.alert.alert_id)}
            acking={ack.isPending}
          />
        )}
        {ack.isError && (
          <p className="px-5 pb-3 text-xs text-[var(--status-critical-bg)]">
            Could not send your confirmation. Try again, or call fleet support.
          </p>
        )}
        <footer className="mt-auto flex items-center gap-2 border-t px-4 py-3 text-xs text-muted-foreground">
          <PhoneCall className="size-3.5" aria-hidden="true" />
          Smoke or fire? Move away and call emergency services (112).
        </footer>
      </div>
    </div>
  )
}
