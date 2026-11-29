// Règles de l'en-tête, sans React (testées : nav-logic.test.ts ; mêmes règles que cm/src/nav.ts).
/** Ce qui attend, par ligne de la feuille « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; drafts: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar : un simple point quand une nouveauté de « Quoi de neuf » n'est pas lue, rien d'autre.
 *  Invitations, comptes à reconnecter et vidéos à valider sont déjà dans la cloche (Activité) : les répéter sur
 *  l'avatar mettait deux pastilles rouges côte à côte. Leur détail reste sur les lignes de la feuille « Moi ». */
export function avatarBadge(w: Waiting): Badge {
  return (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Ce que la pastille couvre (libellé accessible de l'avatar). */
export const BADGE_KEYS: (keyof Waiting)[] = ['news']

/** Écrans où le Drive compte (Planning, Bibliothèque, Nouvelle publication, À valider, Comptes) : seuls à ouvrir
 *  l'écran « Connecter votre Google Drive ». Ailleurs (Réglages, Aide, Partage…), rien. Même règle que le site
 *  (cm/src/nav.ts, `driveMatters`). `segments` : ceux d'expo-router. */
export function drivePromptHere(segments: readonly string[]): boolean {
  const [a, b] = segments
  if (a === '(tabs)') return b == null || b === 'index' || b === 'library'
  return a === 'new' || a === 'drafts' || a === 'accounts'
}

/** Onglets où la puce « Afficher : … » apparaît sous le titre (les autres pages montrent tout). */
export const SCOPED_TABS = ['index', 'stats', 'comments'] as const
