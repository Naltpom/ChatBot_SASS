// FICHIER COPIÉ depuis shared/cm-core/security.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles de la sécurité et de la connexion communes au site et à l'app, sans interface : d'où vient une connexion,
// combien de lignes d'une liste d'appareils montrer, quel code demander, quand l'API exige une re-vérification, et
// l'encodage base64url (PKCE de l'app, clés d'accès du site). Source unique : shared/cm-core/ (voir accounts.ts).
// Restent dans chaque projet : les étapes de connexion où un 401 n'est pas une session perdue (isAuthFlow, site),
// les routes ouvertes à l'app par nginx (baseFor / CM_AUTH, app), WebAuthn du navigateur (site).

/** Service d'où vient une connexion (colonne `app` des sessions), en clair (texte français, passé à t() ; les noms
 *  de domaine se lisent pareil dans toutes les langues). */
export function appLabel(app: string | null | undefined, kind: 'web' | 'mobile'): string {
  if (kind === 'mobile' || app === 'cm-mobile') return 'Application Chapote CM'
  if (app === 'cm') return 'Site Chapote CM'
  if (app === 'music') return 'music.chapote.fr'
  if (app === 'chapote') return 'chapote.fr'
  if (app === 'emails') return 'emails.chapote.fr'
  return ''
}

/** Lignes montrées d'une liste d'appareils : toutes jusqu'à 6, sinon les 5 premières et « Afficher les autres ». */
export const shownCount = (total: number, expanded: boolean) => (expanded || total <= 6 ? total : 5)

/** À la connexion dans l'app, sans application d'authentification : le code demandé est un code de secours
 *  (clé d'accès seule : l'app ne sait pas l'utiliser, l'empreinte de l'app n'est pas encore activée). */
export const recoveryFirst = (methods: { totp: boolean; recovery: boolean }) => !methods.totp && methods.recovery

/** L'API refuse tant que la session n'a pas franchi le second facteur (session ouverte par un appareil de confiance :
 *  administration, ajout d'une méthode de vérification). La re-vérification la débloque (site : StepUp). */
export function needsStepUp(e: unknown): boolean {
  const x = e as { status?: number; message?: string } | null
  return !!x && x.status === 403 && x.message === 'twofa_session_required'
}

/** Code tapé (application d'authentification ou code de secours), sans les espaces : l'application affiche souvent
 *  « 123 456 » et le clavier en ajoute. C'est ce qui part à l'API. */
export const totpCode = (raw: string) => raw.replace(/\s/g, '')
/** Assez de caractères pour l'envoyer (6 chiffres, ou code de secours plus long) : sinon le bouton reste grisé. */
export const codeReady = (raw: string) => totpCode(raw).length >= 6

// ---- base64url : module à part (base64url.ts), réexporté ici pour les importeurs existants. Le site l'importe
// directement depuis base64url.ts : sinon tout ce module (libellés d'appareils, codes…) entrerait dans son chunk principal.
export { b64urlToBytes, b64urlToBytesStrict, bytesToB64url } from './base64url.ts'
