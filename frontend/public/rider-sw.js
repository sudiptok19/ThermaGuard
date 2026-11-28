// ThermaGuard rider alerts (SIMULATED rider app): shows Web Push warnings as system
// notifications, on top of whatever app is open (e.g. navigation), even when this page is closed.
// Advisory only: it tells the rider to pull over WHEN SAFE and never asks for input while riding.
/* eslint-disable no-restricted-globals */

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let p = {}
  try {
    p = event.data ? event.data.json() : {}
  } catch {
    p = { title: 'ThermaGuard', body: event.data ? event.data.text() : '' }
  }
  const critical = p.level === 'critical'
  event.waitUntil(
    self.registration.showNotification(p.title || 'ThermaGuard battery alert', {
      body: p.body || '',
      tag: p.tag || 'thermaguard',
      renotify: Boolean(p.renotify),
      requireInteraction: Boolean(p.require_interaction),
      vibrate: critical ? [600, 200, 600, 200, 600] : [200],
      silent: false,
      timestamp: Date.now(),
      data: { url: p.url || '/', level: p.level },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data?.url || '/', self.location.origin).href
  event.waitUntil(
    (async () => {
      const all = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      for (const c of all) {
        if (c.url === url && 'focus' in c) return c.focus()
      }
      return self.clients.openWindow(url)
    })(),
  )
})
