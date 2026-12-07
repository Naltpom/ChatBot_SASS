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

/** Erreur d'une lecture de la session (/api/auth/me, /api/cm/config, /api/cm/spaces) qui veut dire « personne
 *  connectée » : un 401 seulement. Réseau coupé (status 0), refus ou serveur en panne laissent la session en place. */
export function sessionGone(e: unknown): boolean {
  return (e as { status?: unknown } | null)?.status === 401
}

/** Issue d'une relecture de la session : `/api/auth/me` seul quand il échoue (ou quand l'app est fermée), puis
 *  `/api/cm/config` et `/api/cm/spaces`. Un 401 sur l'une des trois : déconnecté. `/me` illisible autrement :
 *  `unknown` (on ne sait pas si une session existe). Sinon connecté ; ce qui n'a pas pu être lu est absent (l'état
 *  connu reste) et `configFailed` dit que `/config` a échoué. */
export type SessionOutcome<C, S> =
  | { status: 'signedOut' }
  | { status: 'unknown' }
  | { status: 'signedIn'; config?: C; configFailed: boolean; spaces?: S }

export function sessionOutcome<C, S>(me: PromiseSettledResult<unknown>, config?: PromiseSettledResult<C>,
  spaces?: PromiseSettledResult<S>): SessionOutcome<C, S> {
  const reads = [me, config, spaces].filter((r): r is PromiseSettledResult<unknown> => !!r)
  if (reads.some(r => r.status === 'rejected' && sessionGone(r.reason))) return { status: 'signedOut' }
  if (me.status === 'rejected') return { status: 'unknown' }
  return {
    status: 'signedIn',
    config: config?.status === 'fulfilled' ? config.value : undefined,
    configFailed: config?.status === 'rejected',
    spaces: spaces?.status === 'fulfilled' ? spaces.value : undefined,
  }
}

/** Message « configuration illisible » à la place de la page : seulement sans aucune config connue. */
export const configUnavailable = (failed: boolean, known: unknown) => failed && known == null

/** Signal X-Cm-Access (liste d'attente, maintenance) reçu pendant une relecture : il a pu partir après qu'elle a lu
 *  l'accès. Une relecture de plus s'il contredit l'accès lu, jamais depuis une relecture déjà relancée ainsi (un refus
 *  qui porte l'en-tête la relancerait sans fin). */
export function replayAccess(missed: unknown, read: string | null, replayed: boolean): boolean {
  return !replayed && typeof missed === 'string' && missed !== read
}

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
