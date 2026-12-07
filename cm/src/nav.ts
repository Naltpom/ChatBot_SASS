// Règles de la coque, sans React (testées : nav.test.ts) : titre de la page dans la barre du haut, retour
// sur téléphone, pastille de l'avatar. Les libellés sont en français ; la coque les traduit avec t().
import { SECTIONS } from './pages/settings/sections.ts'
import { APPS } from './core/apps.ts'

const CLIP_ROOT = APPS.clip.siteHome

const TITLES: [string, string][] = [
  ['/nouvelle', 'Nouvelle publication'],
  ...SECTIONS.map(s => [`/reglages/${s.id}`, s.short ?? s.label] as [string, string]),
  ['/reglages', 'Réglages'], ['/planning', 'Planning'], ['/stats', 'Stats'], ['/videos', 'Stats'],
  ['/commentaires/etiquettes', 'Étiquettes'], ['/commentaires', 'Commentaires'], ['/brouillons', 'Brouillons'], ['/a-valider', 'Brouillons'], ['/comptes', 'Mes réseaux'], ['/partage', 'Partage'],
  ['/bibliotheque', 'Bibliothèque'], ['/brouillon', 'Programmation'], ['/quoi-de-neuf', 'Quoi de neuf'],
  ['/apps', 'Tes apps'], ['/chain/new', 'Nouvelle automatisation'], ['/chain', 'Chain Maker'], [CLIP_ROOT, 'Clip Maker'],
  ['/admin/notifications', 'Niveaux des notifications'], ['/admin/legal', 'Textes légaux'], ['/admin/nouveautes', 'Nouveautés'],
  ['/admin/utilisateurs', 'Utilisateurs'], ['/admin/user-stories', 'User stories'],
  ['/admin/fonctionnalites', 'Fonctionnalités'], ['/admin/vision', 'Notre vision'],
  ['/admin', 'Administration'],
]
const under = (path: string, p: string) => path === p || path.startsWith(`${p}/`)

const isAdmin = (path: string) => under(path, '/admin')

/** Adresse d'une automatisation (/chain/12) : identifiant variable, hors de la table des préfixes. */
const CHAIN_ITEM = /^\/chain\/(?!new(\/|$))[^/]+/
/** Éditeur d'une automatisation (/chain/12/edit). */
const CHAIN_EDIT = /^(\/chain\/(?!new\/)[^/]+)\/edit\/?$/
const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
/** Projet de Clip Maker (/clip-maker/<id>). */
const CLIP_ITEM = new RegExp(`^${escapeRegExp(CLIP_ROOT)}/[^/]+`)

/** Titre de la page (en français), ou null pour une adresse inconnue. L'administration, pour qui n'est pas
 *  superadmin (`superadmin` faux), est une adresse inconnue : ni titre ni retour (la page dit « Page introuvable »). */
export function pageTitle(path: string, superadmin = true): string | null {
  if (!superadmin && isAdmin(path)) return null
  if (CHAIN_EDIT.test(path)) return 'Modifier l’automatisation'
  if (CHAIN_ITEM.test(path)) return 'Automatisation'
  return TITLES.find(([p]) => under(path, p))?.[1] ?? null
}

/** Adresse /admin/proto-cut[/<id>] (notifications, favoris) : la même page de Clip Maker, requête et ancre gardées. */
export function clipMakerPath(path: string, search = '', hash = ''): string {
  return `${path.replace(/^\/admin\/proto-cut(?=\/|$)/, CLIP_ROOT)}${search}${hash}`
}

/** Adresse d'une émission de podcast reçue d'un lien (/podcasts/<id>) : sa fiche dans Mes réseaux ; id illisible :
 *  la page Mes réseaux. */
export function podcastShowPath(id: string | undefined): string {
  return id && /^\d{1,10}$/.test(id) ? `/comptes?compte=podcast:${id}` : '/comptes'
}

/** Page « dans » une autre sur téléphone : la flèche de retour remplace le logo. */
export function backTo(path: string, superadmin = true): string | null {
  if (path === '/nouvelle') return '/planning'
  if (path.startsWith('/reglages/')) return '/reglages'
  if (under(path, '/commentaires/etiquettes')) return '/commentaires'
  const edit = CHAIN_EDIT.exec(path)
  if (edit) return edit[1]
  if (path.startsWith('/chain/')) return '/chain'
  // Clip Maker est une app : sa racine n'a pas de retour, un projet revient à la liste des projets.
  if (CLIP_ITEM.test(path)) return `${CLIP_ROOT}?onglet=projets`
  if (path.startsWith('/admin/')) {
    if (!superadmin) return null
    const parts = path.replace(/\/+$/, '').split('/')
    // Éditeur d'un élément (/admin/user-stories/12) : retour à sa liste ; rubrique : retour au tableau de bord.
    return parts.length > 3 ? parts.slice(0, 3).join('/') : '/admin'
  }
  return null
}

const BACK_LABELS: [string, string][] = [
  ['/planning', 'Retour au planning'], ['/reglages', 'Retour aux réglages'], ['/commentaires', 'Retour aux commentaires'],
  ['/chain', 'Retour aux automatisations'], [`${CLIP_ROOT}?onglet=projets`, 'Retour aux projets'],
  ['/admin', 'Retour à l’administration'], ['/admin/user-stories', 'Retour aux user stories'],
  ['/admin/nouveautes', 'Retour aux nouveautés'], ['/admin/legal', 'Retour aux textes légaux'],
  ['/admin/utilisateurs', 'Retour aux utilisateurs'],
]

/** Libellé accessible de la flèche de retour (en français) : il nomme la page où elle mène, ou dit seulement
 *  « Retour » pour une destination sans nom connu. */
export function backLabel(back: string): string {
  if (/^\/chain\/(?!new$)[^/]+$/.test(back)) return 'Retour à l’automatisation'
  return BACK_LABELS.find(([to]) => to === back)?.[1] ?? 'Retour'
}

/** Ce qui attend, par ligne du menu « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; drafts: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar (téléphone et ordinateur) : un point quand une nouveauté de « Quoi de neuf » n'est pas lue.
 *  Invitations et comptes à reconnecter sont dans la cloche et sur leur ligne du menu « Moi » ; les vidéos à valider
 *  sur Brouillons. Même règle dans l'app (mobile/src/lib/nav-logic.ts). */
export function avatarBadge(w: Waiting): Badge {
  return (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Ordinateur : même règle que le téléphone (gardé pour les appels existants). */
export const desktopAvatarBadge = avatarBadge

/** Ce que la pastille couvre (libellé accessible de l'avatar). */
export function badgeKeys(): (keyof Waiting)[] {
  return ['news']
}

/** Pages où le Drive compte (publier, préparer, ranger des vidéos, comptes) : seules à montrer le bandeau ou la
 *  fenêtre « Connecter votre Google Drive ». Ailleurs (Réglages, Aide, Partage, Administration…), rien. Même
 *  règle dans l'app (mobile/src/lib/nav-logic.ts, `drivePromptHere`). */
const DRIVE_PAGES = ['/planning', '/nouvelle', '/brouillon', '/brouillons', '/a-valider', '/bibliotheque', '/comptes']
export function driveMatters(path: string): boolean {
  return path === '/' || DRIVE_PAGES.some(p => under(path, p))
}
