// Web Push registration for the SIMULATED rider app. The browser's push service delivers our
// warnings as system notifications even while another app (e.g. navigation) is in front.
import { api } from '@/api/endpoints'

export type PushState = 'unsupported' | 'insecure' | 'denied' | 'off' | 'on'

const SW_URL = '/rider-sw.js'
const SW_SCOPE = '/rider/'

export function pushSupport(): PushState | null {
  if (!window.isSecureContext) return 'insecure'
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    return 'unsupported'
  }
  if (Notification.permission === 'denied') return 'denied'
  return null
}

/** base64url (VAPID public key) -> bytes for applicationServerKey. */
export function urlBase64ToUint8Array(base64: string): Uint8Array<ArrayBuffer> {
  const padded = (base64 + '='.repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(padded)
  const out = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i)
  return out
}

async function registration(): Promise<ServiceWorkerRegistration> {
  const existing = await navigator.serviceWorker.getRegistration(SW_SCOPE)
  return existing ?? navigator.serviceWorker.register(SW_URL, { scope: SW_SCOPE })
}

export async function currentPushState(): Promise<PushState> {
  const blocked = pushSupport()
  if (blocked) return blocked
  const reg = await navigator.serviceWorker.getRegistration(SW_SCOPE)
  const sub = await reg?.pushManager.getSubscription()
  return sub && Notification.permission === 'granted' ? 'on' : 'off'
}

/** Ask permission (must run from a tap), register the worker, and tell the backend. */
export async function enablePush(vehicleId: string): Promise<PushState> {
  const blocked = pushSupport()
  if (blocked) return blocked
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') return permission === 'denied' ? 'denied' : 'off'
  const reg = await registration()
  await navigator.serviceWorker.ready
  const { public_key } = await api.pushConfig()
  let sub = await reg.pushManager.getSubscription()
  if (!sub) {
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(public_key),
    })
  }
  const json = sub.toJSON()
  await api.pushSubscribe(vehicleId, {
    endpoint: json.endpoint!,
    keys: { p256dh: json.keys!.p256dh, auth: json.keys!.auth },
  })
  return 'on'
}

export async function disablePush(): Promise<PushState> {
  const reg = await navigator.serviceWorker.getRegistration(SW_SCOPE)
  const sub = await reg?.pushManager.getSubscription()
  if (sub) {
    await api.pushUnsubscribe(sub.endpoint).catch(() => undefined)
    await sub.unsubscribe()
  }
  return 'off'
}
