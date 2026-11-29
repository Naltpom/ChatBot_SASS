// Notifications du navigateur (Web Push), même onglet fermé. Le service worker public/sw-push.js les affiche
// et ouvre la bonne page au clic. Abonnement : clé publique du serveur (null = désactivé sur Chapote).
import { deleteWebPush, getWebPushKey, putWebPush, type WebPushPrefs } from './api'
import { t } from './i18n'

const SW_URL = '/sw-push.js'

export const pushSupported = () =>
  typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

export const pushPermission = (): NotificationPermission => (pushSupported() ? Notification.permission : 'denied')

function keyBytes(b64: string): Uint8Array {
  const pad = '='.repeat((4 - (b64.length % 4)) % 4)
  const raw = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(raw, c => c.charCodeAt(0))
}

function sameKey(sub: PushSubscription, key: Uint8Array): boolean {
  const cur = sub.options?.applicationServerKey
  if (!cur) return true          // navigateur qui ne la donne pas : on garde l'abonnement
  const a = new Uint8Array(cur)
  return a.length === key.length && a.every((v, i) => v === key[i])
}

/** Le service worker (enregistré une fois ; le navigateur le met à jour tout seul). */
export async function pushWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!pushSupported()) return null
  try { return await navigator.serviceWorker.register(SW_URL, { scope: '/' }) } catch { return null }
}

/** Abonnement de ce navigateur, s'il existe. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null
  try {
    const reg = await navigator.serviceWorker.getRegistration('/')
    return reg ? await reg.pushManager.getSubscription() : null
  } catch { return null }
}

/** Clé publique du serveur (null : Web Push désactivé sur Chapote). */
export const serverKey = () => getWebPushKey().then(r => r.key).catch(() => null)

/** Active les notifications (demande la permission) ; rend les réglages de ce navigateur. */
export async function enablePush(key: string, prefs?: Partial<WebPushPrefs>): Promise<WebPushPrefs> {
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') throw new Error(t('Notifications refusées : autorisez-les pour ce site dans les réglages du navigateur.'))
  const reg = await pushWorker()
  if (!reg) throw new Error(t('Impossible d’activer les notifications sur ce navigateur.'))
  await navigator.serviceWorker.ready
  const bytes = keyBytes(key)
  let sub = await reg.pushManager.getSubscription()
  if (sub && !sameKey(sub, bytes)) { await sub.unsubscribe().catch(() => {}); sub = null }
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes as BufferSource })
  return (await putWebPush(sub.toJSON(), prefs)).prefs
}

/** Réglages de ce navigateur (et abonnement rafraîchi côté serveur), ou null s'il n'est pas abonné. */
export async function syncPush(prefs?: Partial<WebPushPrefs>): Promise<WebPushPrefs | null> {
  const sub = await currentSubscription()
  if (!sub || pushPermission() !== 'granted') return null
  return (await putWebPush(sub.toJSON(), prefs)).prefs
}

export async function disablePush(): Promise<void> {
  const sub = await currentSubscription()
  if (!sub) return
  await deleteWebPush(sub.endpoint).catch(() => {})
  await sub.unsubscribe().catch(() => {})
}
