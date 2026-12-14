// Notifications du navigateur (Web Push), même onglet fermé. Le service worker public/sw-push.js les affiche
// et ouvre la bonne page au clic. Abonnement : clé publique du serveur (null = désactivé sur Chapote). Ce qui
// prévient (par type, par compte) se règle pour la personne, page Réglages → Notifications ; ici, seulement
// l'abonnement de ce navigateur (« Recevoir ici »). La langue du réglage (« Automatique » comprise) part avec
// l'enregistrement (api/notifications.ts) : notifications et e-mails la reprennent.
import { deleteWebPush, getWebPushKey, putWebPush } from './api/notifications'
import { t } from './lib/i18n'
import { APP_BASE } from './app-base'

const SW_URL = `/sw-push.js?app=${encodeURIComponent(APP_BASE)}`

export const pushSupported = () =>
  typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

export const pushPermission = (): NotificationPermission => (pushSupported() ? Notification.permission : 'denied')

function keyBytes(b64: string): Uint8Array {
  const pad = '='.repeat((4 - (b64.length % 4)) % 4)
  const raw = atob((b64 + pad).replaceAll('-', '+').replaceAll('_', '/'))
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

/** Ce navigateur côté serveur : `id` (sa ligne dans les réglages), `receive` (« Recevoir ici »), `endpoint`. */
export type PushHere = { id: number; receive: boolean; endpoint: string }

/** Active les notifications (demande la permission) et enregistre ce navigateur. */
export async function enablePush(key: string): Promise<PushHere> {
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') throw new Error(perm === 'denied'
    ? t('Notifications bloquées : autorisez-les pour ce site dans les réglages du navigateur.')
    : t('Le navigateur n’a pas eu votre accord : réessayez et choisissez « Autoriser ».'))
  const reg = await pushWorker()
  if (!reg) throw new Error(t('Impossible d’activer les notifications sur ce navigateur.'))
  await navigator.serviceWorker.ready
  const bytes = keyBytes(key)
  let sub = await reg.pushManager.getSubscription()
  if (sub && !sameKey(sub, bytes)) { await sub.unsubscribe().catch(() => {}); sub = null }
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes as BufferSource })
  const r = await putWebPush(sub.toJSON())
  return { id: r.id, receive: r.receive, endpoint: sub.endpoint }
}

/** Abonnement de ce navigateur rafraîchi côté serveur (clés, langue), ou null s'il n'est pas abonné. */
export async function syncPush(): Promise<PushHere | null> {
  const sub = await currentSubscription()
  if (!sub || pushPermission() !== 'granted') return null
  const r = await putWebPush(sub.toJSON())
  return { id: r.id, receive: r.receive, endpoint: sub.endpoint }
}

/** Ce navigateur ne reçoit plus rien (abonnement supprimé ici et sur le serveur ; aussi à la déconnexion). */
export async function disablePush(): Promise<void> {
  const sub = await currentSubscription()
  if (!sub) return
  await deleteWebPush(sub.endpoint).catch(() => {})
  await sub.unsubscribe().catch(() => {})
}
