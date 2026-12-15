// Connexion de l'app : par le navigateur intégré (même compte que le site : Google, double
// authentification…), par Google ou Apple natifs, ou par le formulaire e-mail / mot de passe. Toutes finissent
// par un jeton d'appareil gardé dans le coffre du téléphone (voir api/src/cm/apps/espace/mobile/router.py).
import { errorInfo, isChallenge } from './session-logic'
import AsyncStorage from '@react-native-async-storage/async-storage'
import * as Application from 'expo-application'
import * as Crypto from 'expo-crypto'
import * as Device from 'expo-device'
import { getCalendars, getLocales } from 'expo-localization'
import * as SecureStore from 'expo-secure-store'
import * as WebBrowser from 'expo-web-browser'
import { Platform } from 'react-native'
import { API_URL, callPublic, currentDevice, forgetDevice, saveDevice } from './http'
import { appReturnUrl, base64url, normalizePair, pairCodeAsked, parseReturn } from './session-logic'
import { JUST_SIGNED_IN } from './auth-flag'
import { appleSignIn, type AppleModule } from './apple'
import { APPLE_LOGIN_PATH, signupContext, ssoExtras, type SignupContext, type SignupGuard } from '../core/socle/sso.ts'
import { t } from './i18n'
export { JUST_SIGNED_IN }
import type { Me, TwoFAChallenge } from './api'

interface DeviceOut { refresh_token: string; session: string; expires_in: number; user: Me }

const deviceInfo = () => ({
  name: Device.deviceName || Device.modelName || (Platform.OS === 'ios' ? 'iPhone' : 'Android'),
  platform: Platform.OS === 'ios' || Platform.OS === 'android' ? Platform.OS : null,
})

async function store(out: DeviceOut): Promise<Me> {
  await saveDevice(out.refresh_token, out.session, out.expires_in)
  // Connexion qui vient d'avoir lieu : l'app propose ensuite l'empreinte (voir offerPasskey).
  await AsyncStorage.setItem(JUST_SIGNED_IN, String(Date.now())).catch(() => {})
  return out.user
}

/** Contexte d'inscription (relevé anti-fraude de l'API, lu seulement à la création du compte) : fuseau et langues du
 *  téléphone. Un appel natif qui échoue laisse le champ vide, jamais la connexion. */
function deviceContext(): SignupContext {
  let tz: string | null = null
  let langs: string[] = []
  try { tz = getCalendars()[0]?.timeZone ?? null } catch { /* fuseau du téléphone illisible */ }
  if (!tz) try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone } catch { /* fuseau inconnu */ }
  try { langs = getLocales().map(l => l.languageTag) } catch { /* langues du téléphone illisibles */ }
  return signupContext('mobile', { tz, langs })
}

/** Connexion par le navigateur qui attend le code affiché par la page (retour automatique raté). */
export const PAIR_NEEDED = 'pair' as const

/** Navigateur intégré → page « Autoriser » de l'API → retour dans l'app avec un code (PKCE). Retour raté :
 *  PAIR_NEEDED une fois la page autorisée, à finir par finishBrowserLogin avec le code qu'elle affiche. */
export async function loginWithBrowser(): Promise<Me | typeof PAIR_NEEDED | null> {
  const verifier = base64url(Crypto.getRandomBytes(48))
  const digest = await Crypto.digest(Crypto.CryptoDigestAlgorithm.SHA256, new TextEncoder().encode(verifier))
  const challenge = base64url(new Uint8Array(digest))
  const state = base64url(Crypto.getRandomBytes(12))
  // Toujours le schéma de la build (chapotecm dans Expo Go, jamais exp://) : dans Expo Go, un lien exp:// recharge
  // tout le projet (page blanche). Sur iPhone, la page de connexion se ferme d'elle-même sur ce lien ; sinon l'app
  // reprend la connexion quand on revient (pickUp).
  const redirect = appReturnUrl(Application.applicationId, 'auth')
  const url = `${API_URL}/api/cm/mobile/connect?` + new URLSearchParams({ redirect_uri: redirect, challenge, state }).toString()
  // Gardé sur le téléphone : si l'app redémarre au retour (Expo Go), la connexion se termine à l'ouverture.
  await SecureStore.setItemAsync(PENDING_KEY, JSON.stringify({ verifier, at: Date.now() })).catch(() => {})
  const result = await WebBrowser.openAuthSessionAsync(url, redirect)
  if (result.type === 'success') {
    const back = parseReturn(result.url)
    if (back.code && back.state === state) {
      await SecureStore.deleteItemAsync(PENDING_KEY).catch(() => {})
      return store(await callPublic<DeviceOut>('/api/cm/mobile/token', { code: back.code, verifier, ...deviceInfo() }))
    }
  }
  // Retour automatique raté (Expo Go…) ou page fermée à la main : une fois la page autorisée, l'app demande le
  // code qu'elle affiche.
  return pickUp(verifier, 4)
}

const PENDING_KEY = 'cm.pending-login'

async function pickUp(verifier: string, tries: number): Promise<Me | typeof PAIR_NEEDED | null> {
  for (let i = 0; i < tries; i++) {
    try {
      await callPublic<DeviceOut>('/api/cm/mobile/token/pending', { verifier })
    } catch (e) {
      if (pairCodeAsked(e)) return PAIR_NEEDED
      if (errorInfo(e).status !== 404) throw e
    }
    if (i < tries - 1) await new Promise(r => setTimeout(r, 1000))
  }
  return null
}

/** Fin de la connexion par le navigateur avec le code de liaison affiché par la page. */
export async function finishBrowserLogin(pair: string): Promise<Me> {
  const raw = await SecureStore.getItemAsync(PENDING_KEY).catch(() => null)
  const verifier = raw ? (JSON.parse(raw) as { verifier: string }).verifier : null
  if (!verifier) throw new Error(t('Connexion expirée : recommencez.'))
  const out = await callPublic<DeviceOut>('/api/cm/mobile/token/pending', { verifier, pair: normalizePair(pair), ...deviceInfo() })
  await SecureStore.deleteItemAsync(PENDING_KEY).catch(() => {})
  return store(out)
}

/** À l'ouverture de l'écran de connexion : une connexion commencée il y a moins de 3 minutes et autorisée sur la page
 *  attend son code (PAIR_NEEDED). */
export async function resumeBrowserLogin(): Promise<Me | typeof PAIR_NEEDED | null> {
  const raw = await SecureStore.getItemAsync(PENDING_KEY).catch(() => null)
  if (!raw) return null
  try {
    const { verifier, at } = JSON.parse(raw) as { verifier: string; at: number }
    if (Date.now() - at > 180_000) { await SecureStore.deleteItemAsync(PENDING_KEY).catch(() => {}); return null }
    return await pickUp(verifier, 2)
  } catch {
    return null
  }
}

/** Google natif (app installée) : jeton d'identité envoyé à /api/auth/google, comme le bouton du site. */
export async function loginWithGoogle(): Promise<Me | TwoFAChallenge | null> {
  const { googleIdToken } = await import('./google')
  const credential = await googleIdToken()
  if (!credential) return null
  const r = await callPublic<Me | TwoFAChallenge>('/api/auth/google', { credential, ...ssoExtras({ context: deviceContext() }) }, true)
  if (isChallenge(r)) return r
  return finishCookieLogin()
}

/** Apple (iPhone) : jeton d'identité et nonce brut envoyés à /api/auth/apple ; null si la personne ferme la feuille. */
export async function loginWithApple(apple: AppleModule): Promise<Me | TwoFAChallenge | null> {
  const body = await appleSignIn(apple, {
    randomBytes: Crypto.getRandomBytes,
    sha256: data => Crypto.digest(Crypto.CryptoDigestAlgorithm.SHA256, data),
  }, t('Apple n’a pas confirmé votre identité. Réessayez.'))
  if (!body) return null
  const r = await callPublic<Me | TwoFAChallenge>(APPLE_LOGIN_PATH, { ...body, ...ssoExtras({ context: deviceContext() }) }, true)
  if (isChallenge(r)) return r
  return finishCookieLogin()
}

/** Formulaire : mot de passe, puis éventuellement le code de double authentification. */
export async function loginWithPassword(email: string, password: string): Promise<Me | TwoFAChallenge> {
  const r = await callPublic<Me | TwoFAChallenge>('/api/auth/login', { email, password }, true)
  if (isChallenge(r)) return r
  return finishCookieLogin()
}

/** Création du compte dans l'app (le nom est complété à l'étape « Vos informations »). Anti-robot : jeton Turnstile
 *  s'il est prêt, champ piège vide, temps passé depuis l'affichage du formulaire ; jamais attendu. */
export async function signUpWithPassword(email: string, password: string,
  guard: { turnstileToken: string | null; elapsedMs: number }): Promise<Me> {
  const anti: SignupGuard = {
    turnstile_token: guard.turnstileToken, website: '', elapsed_ms: Math.max(0, Math.round(guard.elapsedMs)), context: deviceContext(),
  }
  await callPublic<Me>('/api/auth/register', { name: email.split('@')[0].slice(0, 60) || 'Nouveau compte', email, password, account_type: 'perso', invites: [], ...anti }, true)
  return finishCookieLogin()
}

/** Lien de réinitialisation du mot de passe envoyé par e-mail. */
export async function sendPasswordLink(email: string): Promise<void> {
  await callPublic('/api/auth/password/forgot', { email }, false)
}

/** Second facteur par l'empreinte (clé de ce téléphone, lue après l'empreinte), à la place du code. */
export async function loginWithPasskey(challenge: string): Promise<Me> {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- sans effet sur le chargement : app/_layout importe déjà lib/passkey au démarrage, sur toutes les plateformes ; un import statique ferait de même
  const { challengeUser, readPasskey } = require('./passkey') as typeof import('./passkey')
  const uid = challengeUser(challenge)
  if (!uid) throw new Error('NoKey')
  const key = await readPasskey(uid)
  await callPublic<Me>('/api/cm/mobile/biometric/login', { challenge, key_id: key.id, secret: key.secret }, true)
  return finishCookieLogin()
}

export async function loginWithCode(challenge: string, code: string, recovery = false): Promise<Me> {
  await callPublic<Me>(recovery ? '/api/auth/2fa/login/recovery' : '/api/auth/2fa/login/totp', { challenge, code }, true)
  return finishCookieLogin()
}

/** Le cookie posé par /api/auth/login (gardé par le téléphone) sert une fois : créer l'appareil, puis il est effacé. */
async function finishCookieLogin(): Promise<Me> {
  try {
    return await store(await callPublic<DeviceOut>('/api/cm/mobile/devices', deviceInfo(), true))
  } finally {
    await callPublic('/api/auth/logout', {}, true).catch(() => {})
  }
}

export async function logout(): Promise<void> {
  const token = currentDevice()
  if (token) await callPublic('/api/cm/mobile/logout', { refresh_token: token }).catch(() => {})
  await forgetDevice()
}
