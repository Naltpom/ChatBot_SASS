// Où s'ouvre la fenêtre d'accord des cookies de mesure (components/ConsentBanner.tsx, docs/ANALYTICS.md).
// Pas sur les pages légales : elles doivent rester lisibles avant de choisir, et /privacy#cookies porte le même choix.
// Pas sur un retour de connexion (la page repart aussitôt) ni en maintenance.
import { isLegalPath, LEGAL_ROOT } from './legal/platform-legal.ts'
import { EN_PAGES } from './public-pages.ts'

const LEGAL_PAGES = new Set(['/privacy', '/terms', '/cgv', '/mentions-legales', '/politique-ia', EN_PAGES.privacy, EN_PAGES.terms, EN_PAGES.aiPolicy])

/** Vrai si la fenêtre d'accord a sa place sur cette adresse. */
export function consentWindowAllowed(pathname: string, maintenance: boolean): boolean {
  if (maintenance) return false
  const path = pathname.replace(/\/+$/, '') || '/'
  if (LEGAL_PAGES.has(path) || path === LEGAL_ROOT || isLegalPath(path)) return false
  return !path.endsWith('/callback')
}

/** Classe de la feuille d'accord, pour la reconnaître parmi les fenêtres ouvertes. */
export const CONSENT_CLASS = 'consent'

type DialogLike = { querySelector: (selector: string) => unknown }

/** Vrai si une autre fenêtre modale que celle de l'accord est ouverte : tant qu'elle l'est, le reste de la page est
 *  inerte et l'accord attend qu'elle se ferme. */
export function otherModalOpen(openDialogs: Iterable<DialogLike>): boolean {
  for (const d of openDialogs) if (!d.querySelector(`:scope > .${CONSENT_CLASS}`)) return true
  return false
}
