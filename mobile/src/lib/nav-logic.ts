// Règles de l'en-tête, sans React (testées : nav-logic.test.ts ; mêmes règles que cm/src/nav.ts).
/** Ce qui attend, par ligne de la feuille « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; drafts: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar : le nombre d'invitations, qui attendent une réponse ; sinon un point si un compte est à
 *  reconnecter ou si des vidéos sont à valider. Jamais une somme de choses sans rapport. Les nouveautés ne
 *  comptent pas : rien à faire, leur point reste sur la ligne « Quoi de neuf ». */
export function avatarBadge(w: Waiting): Badge {
  if (w.invitations > 0) return { kind: 'count', n: w.invitations }
  return w.reconnect > 0 || w.drafts > 0 ? { kind: 'dot' } : null
}

/** Onglets où la puce « Afficher : … » apparaît sous le titre (les autres pages montrent tout). */
export const SCOPED_TABS = ['index', 'stats', 'comments'] as const
