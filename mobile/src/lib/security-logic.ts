// Règles de Réglages → Sécurité et connexion, sans React (testées dans security-logic.test.ts) : où une connexion a
// été ouverte, combien de lignes d'une liste d'appareils montrer. Mêmes règles que le site (cm/src/lib/security-logic.ts).

/** Service d'où vient une connexion (colonne `app` des sessions), en clair (texte français, passé à t()). */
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

/** L'API demande la re-vérification (session sans second facteur) ou un second facteur pas encore activé. */
export const needsStepUp = (e: unknown) => (e as { status?: number; message?: string })?.status === 403 && (e as Error).message === 'twofa_session_required'
export const needsSetup = (e: unknown) => (e as Error)?.message === 'twofa_setup_required'
