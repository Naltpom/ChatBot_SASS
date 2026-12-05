// Notifications : permission, jeton Expo envoyé à l'API (PUT /api/cm/mobile/push) avec « Recevoir ici »
// (`receive`) et la langue de l'app (« Automatique » comprise : notifications et e-mails la reprennent),
// ouverture du bon écran quand on touche une notification. Ce qui prévient (types, comptes) se règle pour la
// personne, page Réglages → Notifications. Android dans Expo Go : pas de notifications distantes (build de
// développement nécessaire), l'app le dit dans Réglages.
import Constants, { ExecutionEnvironment } from 'expo-constants'
import * as Device from 'expo-device'
import * as Notifications from 'expo-notifications'
import { useRouter, useSegments } from 'expo-router'
import { useEffect, useRef } from 'react'
import { Platform } from 'react-native'
import { API_URL, ApiError, currentDevice } from './http'
import { errorInfo } from './session-logic'
import { PLATFORMS_HEADER, PLATFORMS_HEADER_VALUE } from '../core/platforms.ts'
import { FEATURES } from './features'
import { getLang, t } from './i18n'
import { notificationOuverte } from './analytics'
import { chainNotifPath, clipNotifPath, notifTarget } from './web-route'
import { notifMove } from './nav-logic'

export type PushPrefs = { published: boolean; failed: boolean; draft: boolean; comments: boolean; storage?: boolean; messages?: boolean
  /** Par compte : « instagram:9:messages » = false (coupé sur ce téléphone). */
  [account: `${string}:${number}:${'comments' | 'messages'}`]: boolean | undefined }
/** `enabled` : jeton enregistré (notifications autorisées) ; `receive` : « Recevoir ici » ; `device_id` : ce
 *  téléphone dans les réglages (en-tête X-Chapote-Device). `receive` / `device_id` absents : API d'avant. */
export interface PushState { enabled: boolean; prefs: PushPrefs; receive?: boolean; device_id?: number }
/** Ce téléphone reçoit-il vraiment les notifications ? */
export const pushOn = (p: PushState | null | undefined) => !!p?.enabled && p.receive !== false

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
})

export const pushUnsupported = (): string | null => {
  if (!Device.isDevice) return t('Les notifications ne marchent que sur un vrai téléphone.')
  if (Platform.OS === 'android' && Constants.executionEnvironment === ExecutionEnvironment.StoreClient)
    return t('Sur Android, Expo Go ne reçoit pas les notifications : il faudra l’app installée (build de développement).')
  return null
}

async function api<T>(method: 'GET' | 'PUT', body?: Record<string, unknown>): Promise<T> {
  const token = currentDevice()
  if (!token) throw new ApiError(401, t('Connectez-vous.'))
  const url = `${API_URL}/api/cm/mobile/push` + (method === 'GET' ? `?refresh_token=${encodeURIComponent(token)}` : '')
  const res = await fetch(url, {
    // Plateformes annoncées à chaque enregistrement : le téléphone ne reçoit que les notifications qu'il sait ouvrir.
    method, credentials: 'omit', headers: { 'Content-Type': 'application/json', 'X-Chapote-Lang': getLang(), [PLATFORMS_HEADER]: PLATFORMS_HEADER_VALUE },
    body: method === 'PUT' ? JSON.stringify({ refresh_token: token, locale: getLang(), ...body }) : undefined,
  })
  if (!res.ok) throw new ApiError(res.status, t('Réglage des notifications impossible'))
  return await res.json() as T
}

export const getPush = () => api<PushState>('GET')
export const setPushPrefs = (prefs: Partial<PushPrefs>) => api<PushState>('PUT', { prefs })
export const disablePush = () => api<PushState>('PUT', { push_token: '' })
/** « Recevoir ici » sans toucher au jeton : un téléphone coupé reste réactivable depuis le site. */
export const setReceive = (receive: boolean) => api<PushState>('PUT', { receive })

/** Permission du téléphone : accordée, à demander, ou refusée (il faut alors passer par les réglages Android). */
export async function pushPermission(): Promise<'granted' | 'undetermined' | 'denied'> {
  const { status, canAskAgain } = await Notifications.getPermissionsAsync().catch(() => ({ status: 'undetermined', canAskAgain: true }) as const)
  return status === 'granted' ? 'granted' : status === 'denied' && !canAskAgain ? 'denied' : 'undetermined'
}

/** Demande la permission et enregistre le jeton. Renvoie un message si c'est impossible. */
export async function enablePush(): Promise<PushState | string> {
  const why = pushUnsupported()
  if (why) return why
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('default', { name: t('Publications et commentaires'), importance: Notifications.AndroidImportance.DEFAULT })
  }
  let { status } = await Notifications.getPermissionsAsync()
  if (status !== 'granted') status = (await Notifications.requestPermissionsAsync()).status
  if (status !== 'granted') return t('Notifications refusées : autorisez-les dans les réglages du téléphone.')
  const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId
  try {
    const token = (await Notifications.getExpoPushTokenAsync(projectId ? { projectId } : undefined)).data
    return await api<PushState>('PUT', { push_token: token, receive: true })
  } catch (e) {
    const { message } = errorInfo(e)
    return t('Impossible d’obtenir le jeton de notifications pour ce téléphone{detail}.', { detail: message ? ` (${message.slice(0, 160)})` : '' })
  }
}

/** Connexion d'un compte : si le téléphone a déjà autorisé les notifications (autre compte avant), elles sont
 *  activées pour ce compte aussi, sans rien demander. */
export async function autoEnablePush(): Promise<void> {
  if (pushUnsupported()) return
  const { status } = await Notifications.getPermissionsAsync().catch(() => ({ status: 'undetermined' as const }))
  if (status !== 'granted') return
  try {
    const cur = await getPush()
    if (!cur.enabled) await enablePush()     // « Recevoir ici » coupé exprès (jeton gardé) : respecté
  } catch { /* sans réseau : ce sera au prochain essai */ }
}

/** Toucher une notification ouvre l'écran de son type, sinon celui de `notifTarget`, sinon sa publication. */
export function usePushRouting() {
  const router = useRouter()
  const last = Notifications.useLastNotificationResponse()
  const segments = useSegments()
  // Écran affiché lu par une ref : en dépendance, chaque navigation rouvrirait la dernière notification touchée.
  const shown = useRef<readonly string[]>([])
  useEffect(() => { shown.current = segments }, [segments])
  useEffect(() => {
    const open = (path: string) => router[notifMove(path, shown.current)](path as never)
    const data = last?.notification.request.content.data as Record<string, unknown> | undefined
    if (!data) return
    // Mesure d'audience : type de la notification touchée (une fois par notification), jamais son texte.
    notificationOuverte(`${last?.notification.request.identifier}:${last?.actionIdentifier}`,
      typeof data.type === 'string' ? data.type : data.post_id ? 'post' : 'autre')
    const linked = notifTarget(data.type, data)
    if (data.type === 'comment' || data.type === 'dm') { if (FEATURES.comments) open('/comments') }
    else if (data.type === 'storage') router.push('/storage')
    else if (data.type === 'invitation') router.push(data.share_id ? `/people?invitation=${Number(data.share_id)}` : '/people')
    else if (data.type === 'new_login') router.push('/settings/security?bloc=appareils')
    else if (data.type === 'drafts_ready') open('/drafts')
    else if (data.type === 'protocut') open(clipNotifPath(data))
    else if (data.type === 'chain') open(chainNotifPath(data))
    else if (data.type === 'reconnect') {
      // Fenêtre « Reconnecter / Activer » de ce compte sur la page Comptes.
      if (data.platform && data.account_id) router.push({ pathname: '/accounts', params: { reconnect: `${data.platform}:${data.account_id}` } })
      else router.push('/accounts')
    }
    else if (linked) open(linked)
    else if (data.post_id) router.push({ pathname: '/post/[id]', params: { id: String(data.post_id) } })
  }, [last, router])
}

/** Une notification arrive pendant que l'app est ouverte (compteurs à relire). */
export const onNotification = (fn: () => void) => Notifications.addNotificationReceivedListener(() => fn())
