import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from './auth'
import { ALL_CAPABILITIES, useCapabilities } from './capabilities'

const stub = (status: number) =>
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status })))

describe('auth bootstrap', () => {
  beforeEach(() => {
    useCapabilities.setState({ caps: ALL_CAPABILITIES, source: 'pending', streamMode: null })
    useAuth.setState({ status: 'unknown', me: null })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('reports an unreachable backend instead of spinning or dropping sign-in', async () => {
    stub(502)
    await useAuth.getState().bootstrap()
    expect(useAuth.getState().status).toBe('unreachable')
    expect(useAuth.getState().me).toBeNull()
  })

  it('goes to sign-in on 401', async () => {
    stub(401)
    await useAuth.getState().bootstrap()
    expect(useAuth.getState().status).toBe('anonymous')
  })

  it('uses the labelled demo identity in offline playback', async () => {
    useCapabilities.getState().set({ auth: false }, 'demo', 'demo')
    await useAuth.getState().bootstrap()
    expect(useAuth.getState().me?.display_name).toBe('Demo operator')
  })
})
