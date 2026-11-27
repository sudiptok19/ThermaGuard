// Offline demo playback: replays a recorded, SYNTHETIC message timeline in real time,
// shifted so it looks "live", and keeps enough state to answer the REST calls the UI
// makes (history, incidents, config). Frontend-only; no backend involved.
import { pointFromDecision, trimHistory } from '@/stores/live'
import type {
  HistoryPoint,
  Incident,
  IncidentEvent,
  RiskDecision,
  SystemHealth,
  WsMessage,
} from '@/types/contracts'

export interface Fixture {
  version: number
  synthetic: boolean
  note: string
  base: string
  duration_s: number
  config: Record<string, unknown>
  frames: { t: number; msgs: WsMessage[] }[]
}

const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/

/** Returns a deep copy with every ISO timestamp moved by `deltaMs`. */
export function shiftTimes<T>(value: T, deltaMs: number): T {
  if (typeof value === 'string') {
    return (ISO.test(value) ? new Date(Date.parse(value) + deltaMs).toISOString() : value) as T
  }
  if (Array.isArray(value)) return value.map((v) => shiftTimes(v, deltaMs)) as T
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value)) out[k] = shiftTimes(v, deltaMs)
    return out as T
  }
  return value
}

/** Loads the gzip-compressed fixture shipped in /public/demo. */
export async function loadFixture(url = '/demo/playback.bin'): Promise<Fixture> {
  const res = await fetch(url)
  if (!res.ok || !res.body) throw new Error(`demo fixture unavailable (${res.status})`)
  const stream = res.body.pipeThrough(new DecompressionStream('gzip'))
  return (await new Response(stream).json()) as Fixture
}

type Listener = (msg: WsMessage) => void

export class Player {
  readonly fixture: Fixture
  private readonly baseMs: number
  private startMs = 0
  private frameIndex = 0
  private loop = 0
  private timer: ReturnType<typeof setInterval> | null = null
  private listeners = new Set<Listener>()

  decisions: Record<string, RiskDecision> = {}
  incidents: Record<string, Incident> = {}
  events: Record<string, IncidentEvent[]> = {}
  history: Record<string, HistoryPoint[]> = {}
  health: SystemHealth | null = null
  /** Acks made by the viewer; they win over the recording's own scripted ack. */
  private localAcks: Record<string, Pick<Incident, 'acknowledged_by' | 'acknowledged_at'>> = {}

  private readonly now: () => number

  constructor(fixture: Fixture, now: () => number = Date.now) {
    this.fixture = fixture
    this.now = now
    this.baseMs = Date.parse(fixture.base)
  }

  /** Real-time offset that maps fixture time onto the wall clock for the current loop. */
  private delta(): number {
    return this.startMs + this.loop * this.fixture.duration_s * 1000 - this.baseMs
  }

  /** Starts (or resumes, given an earlier start time) and catches up immediately. */
  start(intervalMs = 1000, startMs = this.now()) {
    if (this.timer) return
    this.startMs = startMs
    this.advance()
    this.timer = setInterval(() => this.advance(), intervalMs)
  }

  stop() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }

  /** Emits every frame whose time has come; loops at the end of the recording. */
  advance() {
    const loop = Math.floor((this.now() - this.startMs) / 1000 / this.fixture.duration_s)
    if (loop !== this.loop) {
      // New pass of the recording (possibly several skipped while the tab slept): start clean.
      this.loop = loop
      this.frameIndex = 0
      this.decisions = {}
      this.incidents = {}
      this.events = {}
      this.history = {}
      this.localAcks = {}
    }
    const elapsedS = (this.now() - this.startMs) / 1000 - loop * this.fixture.duration_s
    const frames = this.fixture.frames
    while (this.frameIndex < frames.length && frames[this.frameIndex].t <= elapsedS) {
      for (const raw of frames[this.frameIndex].msgs) {
        const msg = this.overlayLocalAck(shiftTimes(raw, this.delta()))
        if (!msg) continue
        this.record(msg)
        for (const fn of this.listeners) fn(msg)
      }
      this.frameIndex += 1
    }
  }

  private overlayLocalAck(msg: WsMessage): WsMessage | null {
    if (!('incident' in msg)) return msg
    const local = this.localAcks[msg.incident.incident_id]
    if (!local) return msg
    if (msg.type === 'ack') return null // already acknowledged by the viewer
    return { ...msg, incident: { ...msg.incident, ...local } }
  }

  private record(msg: WsMessage) {
    switch (msg.type) {
      case 'vehicle_state': {
        const d = msg.decision
        this.decisions[d.vehicle_id] = d
        const pt = pointFromDecision(d)
        if (pt) this.history[d.vehicle_id] = trimHistory([...(this.history[d.vehicle_id] ?? []), pt])
        break
      }
      case 'incident_opened':
      case 'incident_updated':
      case 'ack':
        this.incidents[msg.incident.incident_id] = msg.incident
        if (msg.event) {
          const list = (this.events[msg.incident.incident_id] ??= [])
          if (!list.some((e) => e.event_id === msg.event!.event_id)) list.push(msg.event)
        }
        break
      case 'system_health':
        this.health = msg.health
    }
  }

  /** Messages a newly connected client needs to catch up. */
  snapshot(): WsMessage[] {
    const sent_at = new Date(this.now()).toISOString()
    const out: WsMessage[] = Object.values(this.decisions).map((decision) => ({
      type: 'vehicle_state' as const,
      decision,
      sent_at,
    }))
    for (const incident of Object.values(this.incidents)) {
      if (incident.closed_at === null) out.push({ type: 'incident_updated', incident, event: null, sent_at })
    }
    if (this.health) out.push({ type: 'system_health', health: this.health, sent_at })
    return out
  }

  /** In-memory acknowledgement (demo only, not persisted). */
  acknowledge(incidentId: string, note: string | null): Incident | null {
    const inc = this.incidents[incidentId]
    if (!inc || inc.closed_at) return null
    const at = new Date(this.now()).toISOString()
    this.localAcks[incidentId] = { acknowledged_by: 'Demo operator', acknowledged_at: at }
    const updated: Incident = { ...inc, ...this.localAcks[incidentId] }
    const event: IncidentEvent = {
      event_id: `EVT-demo-${Math.round(this.now())}`,
      incident_id: incidentId,
      vehicle_id: inc.vehicle_id,
      kind: 'acknowledged',
      at,
      state: inc.state,
      score: inc.score,
      actor: 'Demo operator',
      actor_user_id: 'demo',
      note,
    }
    const msg: WsMessage = { type: 'ack', incident: updated, event, sent_at: at }
    this.record(msg)
    for (const fn of this.listeners) fn(msg)
    return updated
  }
}
