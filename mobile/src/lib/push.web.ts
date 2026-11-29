// Version web (captures d'écran de démonstration) : pas de notifications.
export type PushPrefs = { published: boolean; failed: boolean; draft: boolean; comments: boolean; storage?: boolean; messages?: boolean
  /** Par compte : « instagram:9:messages » = false (coupé sur ce téléphone). */
  [account: `${string}:${number}:${'comments' | 'messages'}`]: boolean | undefined }
export interface PushState { enabled: boolean; prefs: PushPrefs; receive?: boolean; device_id?: number }
export const pushOn = (p: PushState | null | undefined) => !!p?.enabled && p.receive !== false
const prefs: PushPrefs = { published: true, failed: true, draft: true, comments: true, storage: true }
export const pushUnsupported = (): string | null => null
export const getPush = async (): Promise<PushState> => ({ enabled: false, prefs })
export const setPushPrefs = async (p: Partial<PushPrefs>): Promise<PushState> => ({ enabled: true, prefs: { ...prefs, ...p } })
export const disablePush = async (): Promise<PushState> => ({ enabled: false, prefs })
export const setReceive = async (receive: boolean): Promise<PushState> => ({ enabled: true, prefs, receive })
export const pushPermission = async (): Promise<'granted' | 'undetermined' | 'denied'> => 'undetermined'
export async function enablePush(): Promise<PushState | string> { return { enabled: true, prefs } }
export async function autoEnablePush(): Promise<void> {}
export function usePushRouting() {}

/** Web : pas de notification du téléphone. */
export const onNotification = (_fn: () => void) => ({ remove: () => {} })
