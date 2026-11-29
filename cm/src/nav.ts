// Règles de la coque, sans React (testées : nav.test.ts) : titre de la page dans la barre du haut, retour
// sur téléphone, pastille de l'avatar. Les libellés sont en français ; la coque les traduit avec t().
import { SECTIONS } from './pages/settings/sections.ts'

const TITLES: [string, string][] = [
  ['/nouvelle', 'Nouvelle publication'],
  ...SECTIONS.map(s => [`/reglages/${s.id}`, s.label] as [string, string]),
  ['/reglages', 'Réglages'], ['/planning', 'Planning'], ['/stats', 'Stats'], ['/videos', 'Stats'],
  ['/commentaires', 'Commentaires'], ['/a-valider', 'À valider'], ['/comptes', 'Comptes'], ['/partage', 'Partage'],
  ['/bibliotheque', 'Bibliothèque'], ['/brouillon', 'Programmation'], ['/quoi-de-neuf', 'Quoi de neuf'], ['/admin', 'Administration'],
]
const under = (path: string, p: string) => path === p || path.startsWith(`${p}/`)

/** Titre de la page (en français), ou null pour une adresse inconnue. */
export function pageTitle(path: string): string | null {
  return TITLES.find(([p]) => under(path, p))?.[1] ?? null
}

/** Page « dans » une autre sur téléphone : la flèche de retour remplace le logo. */
export function backTo(path: string): string | null {
  if (path === '/nouvelle') return '/planning'
  if (path.startsWith('/reglages/')) return '/reglages'
  return null
}

export interface Waiting { invitations: number; reconnect: number; drafts: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar (téléphone) : le nombre d'invitations, qui attendent une réponse ; sinon un point si un
 *  compte est à reconnecter ou si des vidéos sont à valider. Jamais une somme de choses sans rapport. */
export function avatarBadge(w: Waiting): Badge {
  if (w.invitations > 0) return { kind: 'count', n: w.invitations }
  return w.reconnect > 0 || w.drafts > 0 ? { kind: 'dot' } : null
}
