// Connexion avec Apple sur iPhone. Le module natif se charge seulement sur iOS, au moment voulu : une mise à jour OTA
// peut arriver sur une build qui ne l'a pas ; Expo rend alors un module de repli dont isAvailableAsync dit non, et le
// bouton ne s'affiche pas. Le try/catch couvre un chargement ou un appel qui lèverait quand même.
import { appleAppEnabled, appleCancelled, appleFullName, appleLoginBody, toHex, type AppleConfig, type AppleLoginBody } from '../core/socle/sso.ts'

export type AppleModule = typeof import('expo-apple-authentication')

const loadNative = (): Promise<AppleModule> => import('expo-apple-authentication')

/** Module Apple prêt à servir, ou null : pas sur iOS, serveur qui n'accepte pas les jetons de cet identifiant (ou
 *  config illisible), module absent de la build, ou appareil sans Apple. */
export async function loadAppleSignIn(os: string, loadConfig: () => Promise<AppleConfig>, appId: string | null,
  load: () => Promise<AppleModule> = loadNative): Promise<AppleModule | null> {
  if (os !== 'ios') return null
  try {
    if (!appleAppEnabled(await loadConfig(), appId)) return null
    const apple = await load()
    return (await apple.isAvailableAsync()) ? apple : null
  } catch {
    return null
  }
}

export interface NonceTools {
  randomBytes: (n: number) => Uint8Array
  sha256: (data: Uint8Array<ArrayBuffer>) => Promise<ArrayBuffer | Uint8Array>
}

const NONCE_BYTES = 32

/** Nonce brut (gardé pour le serveur) et son SHA-256 (donné à Apple), en hexadécimal minuscule tous les deux. */
export async function appleNonce(tools: NonceTools): Promise<{ raw: string; hashed: string }> {
  const raw = toHex(tools.randomBytes(NONCE_BYTES))
  return { raw, hashed: toHex(new Uint8Array(await tools.sha256(new TextEncoder().encode(raw)))) }
}

/** Feuille Apple, puis corps de POST /api/auth/apple ; null si la personne ferme la feuille. Toute autre erreur de la
 *  feuille, ou une réponse sans jeton d'identité, lève `failMessage` (traduit par l'appelant : ce module tourne aussi
 *  sous node --test, sans i18n) : les messages natifs d'Expo sont en anglais et techniques. Un code « unknown » n'est
 *  pas pris pour une annulation : iOS le rend aussi pour une vraie panne (identifiant Apple absent, droits de l'app),
 *  qu'un silence cacherait. */
export async function appleSignIn(apple: AppleModule, tools: NonceTools, failMessage: string): Promise<AppleLoginBody | null> {
  const nonce = await appleNonce(tools)
  let cred
  try {
    cred = await apple.signInAsync({
      requestedScopes: [apple.AppleAuthenticationScope.FULL_NAME, apple.AppleAuthenticationScope.EMAIL],
      nonce: nonce.hashed,
    })
  } catch (e) {
    if (appleCancelled(e)) return null
    throw new Error(failMessage, { cause: e })
  }
  if (!cred.identityToken) throw new Error(failMessage)
  return appleLoginBody(cred.identityToken, nonce.raw, appleFullName(cred.fullName?.givenName, cred.fullName?.familyName),
    cred.authorizationCode)
}
