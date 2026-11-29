// Règles de la coque, sans React (testées : nav.test.ts) : titre de la page dans la barre du haut, retour
// sur téléphone, pastille de l'avatar. Les libellés sont en français ; la coque les traduit avec t().
import { SECTIONS } from './pages/settings/sections.ts'

const TITLES: [string, string][] = [
  ['/nouvelle', 'Nouvelle publication'],
  ...SECTIONS.map(s => [`/reglages/${s.id}`, s.short ?? s.label] as [string, string]),
  ['/reglages', 'Réglages'], ['/planning', 'Planning'], ['/stats', 'Stats'], ['/videos', 'Stats'],
  ['/commentaires', 'Commentaires'], ['/a-valider', 'À valider'], ['/comptes', 'Comptes'], ['/partage', 'Partage'],
  ['/bibliotheque', 'Bibliothèque'], ['/brouillon', 'Programmation'], ['/quoi-de-neuf', 'Quoi de neuf'],
  ['/admin/notifications', 'Niveaux des notifications'], ['/admin/legal', 'Textes légaux'], ['/admin/nouveautes', 'Nouveautés'],
  ['/admin', 'Administration'],
]
const under = (path: string, p: string) => path === p || path.startsWith(`${p}/`)

const isAdmin = (path: string) => under(path, '/admin')

/** Titre de la page (en français), ou null pour une adresse inconnue. L'administration, pour qui n'est pas
 *  superadmin (`superadmin` faux), est une adresse inconnue : ni titre ni retour (la page dit « Page introuvable »). */
export function pageTitle(path: string, superadmin = true): string | null {
  if (!superadmin && isAdmin(path)) return null
  return TITLES.find(([p]) => under(path, p))?.[1] ?? null
}

/** Page « dans » une autre sur téléphone : la flèche de retour remplace le logo. */
export function backTo(path: string, superadmin = true): string | null {
  if (path === '/nouvelle') return '/planning'
  if (path.startsWith('/reglages/')) return '/reglages'
  if (path.startsWith('/admin/')) return superadmin ? '/admin' : null
  return null
}

/** Ce qui attend, par ligne du menu « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; drafts: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar (téléphone) : le nombre d'invitations, qui attendent une réponse ; sinon un point si un
 *  compte est à reconnecter, si des vidéos sont à valider ou si une nouveauté n'est pas lue (priorité la plus
 *  basse). Jamais une somme de choses sans rapport. */
export function avatarBadge(w: Waiting): Badge {
  if (w.invitations > 0) return { kind: 'count', n: w.invitations }
  return w.reconnect > 0 || w.drafts > 0 || (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Pastille de l'avatar sur ordinateur : la barre latérale montre déjà invitations, comptes et vidéos à valider ;
 *  « Quoi de neuf » n'est que dans le menu de l'avatar, d'où un point quand une nouveauté attend. */
export function desktopAvatarBadge(w: Waiting): Badge {
  return (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Ce que la pastille couvre (libellé accessible de l'avatar), selon l'appareil. */
export function badgeKeys(desktop: boolean): (keyof Waiting)[] {
  return desktop ? ['news'] : ['invitations', 'reconnect', 'drafts', 'news']
}
