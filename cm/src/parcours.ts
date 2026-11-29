// Parcours d'inscription cachés (docs/CM.md « Parcours d'inscription ») : leurs adresses, à un seul endroit.
// Le product owner envoie ces liens lui-même ; ils ne sont liés nulle part et les pages sont en noindex.
// Renommer un parcours = changer son adresse ici (la clé, elle, est celle de l'API : /api/cm/journeys/<clé>/…).
export type Journey = 'classique' | 'planifier' | 'discussion'

export const JOURNEY_PATHS: Record<Journey, string> = {
  classique: '/parcours/classique',
  planifier: '/parcours/planifier',
  discussion: '/parcours/discussion',
}

export const JOURNEYS = Object.keys(JOURNEY_PATHS) as Journey[]

/** Parcours d'une adresse du site, ou null. */
export function journeyOfPath(pathname: string): Journey | null {
  const clean = pathname.replace(/\/+$/, '')
  return JOURNEYS.find(j => JOURNEY_PATHS[j] === clean) ?? null
}

// Parcours « classique » : l'onglet s'en souvient, pour que /inscription ne parle pas de liste d'attente (l'accès
// bêta, lui, est décidé par l'API à partir du marqueur signé : ce drapeau ne donne rien).
const CLASSIQUE_KEY = 'cm.parcours.classique'
export function markClassique() {
  try { sessionStorage.setItem(CLASSIQUE_KEY, '1') } catch { /* stockage indisponible */ }
}
export function inClassique(): boolean {
  try { return sessionStorage.getItem(CLASSIQUE_KEY) === '1' } catch { return false }
}
