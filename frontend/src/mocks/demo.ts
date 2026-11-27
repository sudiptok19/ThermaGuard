// Offline demo playback switch. Enabled with `?demo=1` (remembered for the tab) or by
// building with VITE_DEMO=1. `?demo=0` turns it off again. Lazily imported, so normal
// users never download MSW or the recording.
import { useCapabilities } from '@/stores/capabilities'

const KEY = 'thermaguard.demo'
const START_KEY = 'thermaguard.demo.start'

/** Same start time for the whole tab, so a page reload resumes instead of restarting. */
function playbackStart(): number {
  try {
    const saved = Number(sessionStorage.getItem(START_KEY))
    if (saved > 0 && saved <= Date.now()) return saved
    sessionStorage.setItem(START_KEY, String(Date.now()))
  } catch {
    /* storage blocked: start fresh */
  }
  return Date.now()
}

export function demoRequested(): boolean {
  const q = new URLSearchParams(window.location.search).get('demo')
  try {
    if (q === '1') sessionStorage.setItem(KEY, '1')
    if (q === '0') {
      sessionStorage.removeItem(KEY)
      sessionStorage.removeItem(START_KEY)
    }
    if (sessionStorage.getItem(KEY) === '1') return true
  } catch {
    if (q === '1') return true
  }
  return import.meta.env.VITE_DEMO === '1'
}

/**
 * Intercepts fetch and WebSocket in the page itself (no Service Worker: nothing is left
 * registered in the viewer's browser, and it works where workers are blocked).
 */
export async function startDemo(): Promise<void> {
  const [
    { defineNetwork, InterceptorSource },
    { FetchInterceptor },
    { WebSocketInterceptor },
    { loadFixture, Player },
    { createHandlers, DEMO_CAPABILITIES },
    { fromDeclared },
  ] = await Promise.all([
    import('msw/experimental'),
    import('@mswjs/interceptors/fetch'),
    import('@mswjs/interceptors/WebSocket'),
    import('./playback'),
    import('./handlers'),
    import('@/stores/capabilities'),
  ])
  const player = new Player(await loadFixture())
  const network = defineNetwork({
    sources: [
      new InterceptorSource({ interceptors: [new FetchInterceptor()] }),
      new InterceptorSource({ interceptors: [new WebSocketInterceptor()] }),
    ],
    handlers: createHandlers(player),
    onUnhandledFrame: 'bypass',
    context: { quiet: true },
  })
  await network.enable()
  useCapabilities.getState().set(fromDeclared(DEMO_CAPABILITIES), 'demo', 'demo')
  player.start(1000, playbackStart())
}
