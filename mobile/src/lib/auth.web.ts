// Connexion de l'app sur le web (essai v2.cm.chapote.fr) : comme le site, le cookie de session httpOnly posé par
// /api/auth/login (puis le second facteur) suffit. Pas de jeton d'appareil, pas de connexion par navigateur intégré
// (PKCE chapotecm://), pas de Google natif ni d'empreinte du téléphone : ces voies restent dans ./auth.ts (Android,
// iOS). Google et les clés d'accès : sur cm.chapote.fr (même cookie, domaine chapote.fr), voir login.tsx.
// Mêmes exports que ./auth.ts.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { isChallenge } from './session-logic'
import { call, callPublic, forgetDevice } from './http'
import { JUST_SIGNED_IN } from './auth-flag'
export { JUST_SIGNED_IN }
import type { Me, TwoFAChallenge } from './api'

/** Le cookie vient d'être posé : le compte relu avec lui. */
async function signedInWithCookie(): Promise<Me> {
  const me = await call<Me>('/api/auth/me')
  await AsyncStorage.setItem(JUST_SIGNED_IN, String(Date.now())).catch(() => {})
  return me
}

/** Pas de navigateur intégré sur le web. */
export async function loginWithBrowser(): Promise<Me | null> { return null }
/** Écran de connexion ouvert ou onglet revenu devant : connecté entre-temps sur cm.chapote.fr (Google, clé
 *  d'accès) ? Le cookie vaut aussi ici (domaine chapote.fr) : on entre sans rien redemander. */
export async function resumeBrowserLogin(): Promise<Me | null> {
  try { return await call<Me>('/api/auth/me') } catch { return null }
}

/** Google natif : absent du web (le bouton y renvoie vers cm.chapote.fr). */
export async function loginWithGoogle(): Promise<Me | TwoFAChallenge | null> { return null }

export async function loginWithPassword(email: string, password: string): Promise<Me | TwoFAChallenge> {
  const r = await callPublic<Me | TwoFAChallenge>('/api/auth/login', { email, password })
  if (isChallenge(r)) return r
  return signedInWithCookie()
}

export async function signUpWithPassword(email: string, password: string): Promise<Me> {
  await callPublic<Me>('/api/auth/register', { name: email.split('@')[0].slice(0, 60) || 'Nouveau compte', email, password, account_type: 'perso', invites: [] })
  return signedInWithCookie()
}

export async function sendPasswordLink(email: string): Promise<void> {
  await callPublic('/api/auth/password/forgot', { email })
}

/** Empreinte du téléphone : pas sur le web. */
export async function loginWithPasskey(_challenge: string): Promise<Me> { throw new Error('NoKey') }

export async function loginWithCode(challenge: string, code: string, recovery = false): Promise<Me> {
  await callPublic<Me>(recovery ? '/api/auth/2fa/login/recovery' : '/api/auth/2fa/login/totp', { challenge, code })
  return signedInWithCookie()
}

/** Déconnexion : l'API efface le cookie (chapote.fr et ses sous-domaines : le site aussi est déconnecté). */
export async function logout(): Promise<void> {
  await callPublic('/api/auth/logout', {}).catch(() => {})
  await forgetDevice()
}
