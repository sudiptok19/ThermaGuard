/** Only allow same-app relative redirects after login (no open redirects). */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith('/') || next.startsWith('//')) return '/fleet'
  return next
}
