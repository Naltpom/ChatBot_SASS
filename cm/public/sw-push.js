// Notifications du navigateur (Web Push) de cm.chapote.fr, même onglet fermé.
// Affiche la notification envoyée par l'API ; au clic, ouvre (ou remet devant) l'onglet sur la bonne page.
// Pas de cache ni d'interception des requêtes : ce service worker ne sert qu'aux notifications.
// Préfixe des pages de l'app (src/app-base.ts), passé dans l'adresse du service worker : seul un onglet de l'app
// sait ouvrir une page au clic ; un onglet de la vitrine ne la remplace pas.
const APP_BASE = new URL(self.location.href).searchParams.get('app') || ''
const inApp = url => url.origin === self.location.origin
  && (!APP_BASE || url.pathname === APP_BASE || url.pathname.startsWith(APP_BASE + '/'))
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()))

self.addEventListener('push', event => {
  let d = {}
  try { d = event.data ? event.data.json() : {} } catch (e) { d = { body: event.data ? event.data.text() : '' } }
  event.waitUntil((async () => {
    await self.registration.showNotification(d.title || 'Chapote CM', {
      body: d.body || '',
      tag: d.tag || undefined,
      renotify: !!d.tag,
      icon: '/logo-800.png',
      data: { url: typeof d.url === 'string' ? d.url : '/' },
    })
    // Onglets ouverts : la cloche se met à jour tout de suite.
    const tabs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    tabs.forEach(c => c.postMessage({ type: 'cm-notification' }))
  })())
})

self.addEventListener('notificationclick', event => {
  event.notification.close()
  const path = (event.notification.data && event.notification.data.url) || '/'
  const url = new URL(path, self.location.origin)
  if (url.origin !== self.location.origin) return       // jamais vers un autre site
  event.waitUntil((async () => {
    const tabs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const tab = tabs.find(c => inApp(new URL(c.url)))
    if (tab) {
      await tab.focus()
      tab.postMessage({ type: 'cm-open', url: url.pathname + url.search })
      return
    }
    await self.clients.openWindow(url.pathname === '/' && APP_BASE ? APP_BASE + url.search : url.href)
  })())
})
