// « Se connecter avec Apple » dans l'app (iPhone, iPad) : bouton natif d'Apple à côté de Google, avec la même
// importance (règle 4.8 de l'App Store : une app qui propose Google doit proposer Apple). Android : rien.
// Contrat avec le serveur (nonce, nom donné une seule fois, annulation) : src/core/sso.ts, commun avec le site.
// Module natif (expo-apple-authentication) : il arrive avec un nouveau build EAS (version 1.0.3, nouvelle version
// d'exécution : app.json), pas par une mise à jour OTA ; sur un build qui ne l'a pas, isAvailableAsync répond false
// et le bouton ne s'affiche pas.
import * as AppleAuthentication from 'expo-apple-authentication'
import * as Application from 'expo-application'
import * as Crypto from 'expo-crypto'
import { Platform } from 'react-native'
import { t } from './i18n'
import { appleAppEnabled, appleCancelled, appleFullName, toHex } from '../core/sso.ts'

/** Bouton Apple montré : iOS, la vraie app (pas Expo Go) et un appareil qui sait le faire. Aucun appel au serveur :
 *  le bouton ne doit pas disparaître parce qu'une requête a échoué (règle 4.8, voir core/sso.ts). */
export async function appleAvailable(): Promise<boolean> {
  if (Platform.OS !== 'ios' || !appleAppEnabled(Application.applicationId)) return false
  try {
    return await AppleAuthentication.isAvailableAsync()
  } catch {
    return false
  }
}

/** Fenêtre d'Apple → jeton d'identité, nonce BRUT (Apple n'en reçoit que le SHA-256), nom s'il vient d'être donné
 *  (première fois seulement) et code d'autorisation (révocation à la suppression du compte). null : annulé. */
export async function appleCredential(): Promise<{ idToken: string; nonce: string; name: string | null; code: string | null } | null> {
  const nonce = toHex(Crypto.getRandomBytes(32))
  const digest = await Crypto.digest(Crypto.CryptoDigestAlgorithm.SHA256, new TextEncoder().encode(nonce))
  let r: AppleAuthentication.AppleAuthenticationCredential
  try {
    r = await AppleAuthentication.signInAsync({
      requestedScopes: [AppleAuthentication.AppleAuthenticationScope.FULL_NAME, AppleAuthentication.AppleAuthenticationScope.EMAIL],
      nonce: toHex(new Uint8Array(digest)),
    })
  } catch (e) {
    if (appleCancelled(e)) return null
    throw e
  }
  if (!r.identityToken) throw new Error(t('Apple n’a pas renvoyé de jeton : réessayez.'))
  return { idToken: r.identityToken, nonce, name: appleFullName(r.fullName?.givenName, r.fullName?.familyName), code: r.authorizationCode ?? null }
}
