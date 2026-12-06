// Règles de la sécurité et de la connexion, sans React (testées dans securite.test.ts) : quelles réponses 401
// veulent dire « session perdue », quand l'API demande une re-vérification, où affichée une connexion.

/** Étapes de connexion : un 401 y veut dire « mauvais identifiants / code », pas « session perdue ».
 *  /api/auth/me : relu au chargement de la page (personne n'est encore connecté, rien à interrompre).
 *  verify-email/confirm : 401 = lien de confirmation invalide ou expiré, la session reste valable. */
const AUTH_FLOW = /^\/api\/auth\/(?:(?:login|register|google|apple|logout|logout-all|me|dev-login|password\/forgot|password\/reset|verify-email\/confirm)(?:\?|$)|2fa\/(?:login|passkey)\/)/

export const isAuthFlow = (path: string) => AUTH_FLOW.test(path)

/** Un 401 en cours d'usage annonce « session expirée » seulement à une personne connectée qui ne part pas d'elle-même :
 *  pendant une déconnexion ou après la suppression du compte, les appels de fond reçoivent 401 eux aussi. */
export const sessionExpired = (signedIn: boolean, leaving: boolean) => signedIn && !leaving

/** L'API refuse tant que la session n'a pas franchi le second facteur (session ouverte par un appareil de confiance :
 *  administration, ajout d'une méthode de vérification). La re-vérification (StepUp) la débloque. */
export function needsStepUp(e: unknown): boolean {
  const x = e as { status?: number; message?: string } | null
  return !!x && x.status === 403 && x.message === 'twofa_session_required'
}

/** Service d'où vient une connexion (colonne `app` des sessions), en clair. */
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
