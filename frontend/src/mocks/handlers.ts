// MSW request handlers for offline demo playback. They answer only what the UI needs and
// declare a reduced capability set (no auth, no admin, no simulation).
import { http, HttpResponse, ws } from 'msw'
import type { Player } from './playback'

export const DEMO_CAPABILITIES = {
  auth: false,
  user_admin: false,
  api_keys: false,
  simulation: false,
  incidents: true,
  history: true,
  config: true,
  stream_mode: 'demo',
}

export function createHandlers(player: Player) {
  const fleetSocket = ws.link(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/fleet`)

  return [
    http.get('/api/capabilities', () => HttpResponse.json(DEMO_CAPABILITIES)),
    http.get('/api/config', () => HttpResponse.json(player.fixture.config)),
    http.get('/api/vehicles/:id/history', ({ params, request }) => {
      const seconds = Number(new URL(request.url).searchParams.get('seconds') ?? 300)
      const all = player.history[String(params.id)]
      if (!all) return HttpResponse.json({ detail: 'unknown vehicle' }, { status: 404 })
      const cutoff = all.length ? Date.parse(all[all.length - 1].t) - seconds * 1000 : 0
      return HttpResponse.json(all.filter((p) => Date.parse(p.t) >= cutoff))
    }),
    http.get('/api/incidents', ({ request }) => {
      const q = new URL(request.url).searchParams
      let list = Object.values(player.incidents)
      const vid = q.get('vehicle_id')
      if (vid) list = list.filter((i) => i.vehicle_id === vid)
      if (q.get('open') === 'true') list = list.filter((i) => i.closed_at === null)
      if (q.get('open') === 'false') list = list.filter((i) => i.closed_at !== null)
      list.sort((a, b) => b.opened_at.localeCompare(a.opened_at))
      return HttpResponse.json(list.slice(0, Number(q.get('limit') ?? 200)))
    }),
    http.get('/api/incidents/:id', ({ params }) => {
      const id = String(params.id)
      const incident = player.incidents[id]
      if (!incident) return HttpResponse.json({ detail: 'unknown incident' }, { status: 404 })
      return HttpResponse.json({ incident, events: player.events[id] ?? [] })
    }),
    http.post('/api/incidents/:id/ack', async ({ params, request }) => {
      const body = (await request.json().catch(() => ({}))) as { note?: string | null }
      const inc = player.acknowledge(String(params.id), body.note ?? null)
      return inc
        ? HttpResponse.json(inc)
        : HttpResponse.json({ detail: 'unknown or closed incident' }, { status: 404 })
    }),
    // Anything else under /api is "not provided" in demo mode.
    http.all('/api/*', () => HttpResponse.json({ detail: 'not available in demo playback' }, { status: 404 })),

    fleetSocket.addEventListener('connection', ({ client }) => {
      for (const msg of player.snapshot()) client.send(JSON.stringify(msg))
      const unsubscribe = player.subscribe((msg) => client.send(JSON.stringify(msg)))
      client.addEventListener('close', unsubscribe)
    }),
  ]
}
