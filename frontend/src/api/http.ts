// Fetch wrapper: same-origin cookies (HttpOnly session), CSRF header on writes,
// typed errors, and a global "session ended" hook for 401s.
export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let csrfToken: string | null = null
let onUnauthorized: (() => void) | null = null

export function setCsrfToken(token: string | null) {
  csrfToken = token
}
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn
}

const WRITE = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export async function request<T>(
  path: string,
  init: RequestInit & { json?: unknown; skipAuthRedirect?: boolean } = {},
): Promise<T> {
  const method = (init.method ?? (init.json !== undefined ? 'POST' : 'GET')).toUpperCase()
  const headers = new Headers(init.headers)
  if (init.json !== undefined) headers.set('content-type', 'application/json')
  if (WRITE.has(method) && csrfToken) headers.set('x-csrf-token', csrfToken)
  const res = await fetch(path, {
    ...init,
    method,
    headers,
    credentials: 'same-origin',
    body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
  })
  if (res.status === 401 && !init.skipAuthRedirect) onUnauthorized?.()
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}
