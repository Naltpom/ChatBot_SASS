// Version web : pas de notifications du téléphone (expo-notifications). Mêmes exports que ./push.ts.
// - Démo (?demo=…, captures d'écran) : on fait comme si elles marchaient.
// - Essai v2.cm.chapote.fr : bouchon. Les notifications du navigateur (Web Push) sont liées à l'origine qui les a
//   activées : celles de cm.chapote.fr (cm/src/webpush.ts + /sw-push.js) marchent déjà dans ce navigateur et
//   ouvrent le site. Les reprendre sur la v2 demandera son propre service worker (/sw-push.js servi par la v2), un
//   renvoi des liens du site vers les écrans (lib/web-route.ts) et la ligne « ce navigateur » dans Réglages →
//   Notifications (paramètre `endpoint` de l'API) : étape suivante si la v2 est gardée.
import { t } from './i18n'

export type PushPrefs = { published: boolean; failed: boolean; draft: boolean; comments: boolean; storage?: boolean; messages?: boolean
  /** Par compte : « instagram:9:messages » = false (coupé sur ce téléphone). */
  [account: `${string}:${number}:${'comments' | 'messages'}`]: boolean | undefined }
export interface PushState { enabled: boolean; prefs: PushPrefs; receive?: boolean; device_id?: number }
export const pushOn = (p: PushState | null | undefined) => !!p?.enabled && p.receive !== false
const prefs: PushPrefs = { published: true, failed: true, draft: true, comments: true, storage: true }
const demo = () => !!(globalThis as { __CM_DEMO__?: unknown }).__CM_DEMO__
const off: PushState = { enabled: false, prefs }

export const pushUnsupported = (): string | null =>
  demo() ? null : t('Sur le web, activez les notifications du navigateur sur cm.chapote.fr (Réglages → Notifications) : elles arrivent même cet onglet fermé.')
export const getPush = async (): Promise<PushState> => (demo() ? { enabled: false, prefs } : off)
export const setPushPrefs = async (p: Partial<PushPrefs>): Promise<PushState> => (demo() ? { enabled: true, prefs: { ...prefs, ...p } } : off)
export const disablePush = async (): Promise<PushState> => off
export const setReceive = async (receive: boolean): Promise<PushState> => (demo() ? { enabled: true, prefs, receive } : off)
export const pushPermission = async (): Promise<'granted' | 'undetermined' | 'denied'> => 'undetermined'
/** Web : rien à demander (fin de l'inscription : on continue sans message d'erreur). */
export async function enablePush(): Promise<PushState | string> { return demo() ? { enabled: true, prefs } : off }
export async function autoEnablePush(): Promise<void> {}
export function usePushRouting() {}

/** Web : pas de notification du téléphone. */
export const onNotification = (_fn: () => void) => ({ remove: () => {} })
