// Opens /ws/fleet while signed in. The HttpOnly session cookie authenticates the handshake.
// Reconnects with capped back-off; on close code 4401 (session gone) it signs the UI out.
import { useEffect } from 'react'
import { toast } from 'sonner'
import { useAuth } from '@/stores/auth'
import { useLive } from '@/stores/live'
import type { WsMessage } from '@/types/contracts'

const WS_UNAUTHORIZED = 4401

export function useLiveSocket({ toasts = true, enabled = true }: { toasts?: boolean; enabled?: boolean } = {}) {
  const authenticated =
    useAuth((s) => s.status === 'authenticated' && !s.me?.must_change_password) && enabled

  useEffect(() => {
    if (!authenticated) return
    const { apply, setSocket, reset } = useLive.getState()
    let ws: WebSocket | null = null
    let retry = 0
    let timer: number | undefined
    let stopped = false

    const connect = () => {
      setSocket('connecting')
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${window.location.host}/ws/fleet`)
      ws.onopen = () => {
        retry = 0
        setSocket('open')
      }
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as WsMessage
          const before = msg.type === 'vehicle_state' ? useLive.getState().decisions[msg.decision.vehicle_id] : null
          apply(msg)
          if (!toasts) return
          if (
            (msg.type === 'incident_updated' || msg.type === 'ack') &&
            msg.event?.kind === 'rider_unresponsive'
          ) {
            toast.error(`Rider unresponsive: ${msg.incident.vehicle_id}`, {
              description: 'The Critical warning was not acknowledged in time. Contact the rider.',
              duration: 15_000,
            })
          }
          if (
            msg.type === 'vehicle_state' &&
            msg.decision.state_changed &&
            msg.decision.risk_state === 'CRITICAL' &&
            before?.risk_state !== 'CRITICAL'
          ) {
            toast.error(`Critical: ${msg.decision.vehicle_id}`, {
              description: msg.decision.localization.group_id
                ? `Localized to ${msg.decision.localization.group_id}. Open the vehicle for the recommended action.`
                : 'Open the vehicle for the recommended action.',
              duration: 12_000,
            })
          }
        } catch (err) {
          console.error('bad websocket message', err)
        }
      }
      ws.onclose = (ev) => {
        setSocket('closed')
        if (stopped) return
        if (ev.code === WS_UNAUTHORIZED) {
          useAuth.getState().sessionEnded()
          return
        }
        timer = window.setTimeout(connect, Math.min(10_000, 500 * 2 ** retry++))
      }
      ws.onerror = () => ws?.close()
    }

    connect()
    return () => {
      stopped = true
      window.clearTimeout(timer)
      ws?.close()
      reset()
    }
  }, [authenticated, toasts])
}
