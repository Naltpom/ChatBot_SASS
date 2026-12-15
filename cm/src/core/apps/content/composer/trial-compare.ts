// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/trial-compare.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Comparaison des versions d'essai d'un Reel Instagram (fiche de publication du site et de l'app) : réponse de
// GET /api/cm/posts/{id}/variants/stats, ordre des lignes, meilleure valeur et mise en forme, sans interface.
// Contrat de la route : docs/CM_ROUTINES.md §11.
import type { Fmt } from '../../../socle/stats.ts'

/** Derniers chiffres relevés d'une version. `null` : Instagram ne l'a pas donné (différent de 0). */
export interface TrialStats {
  views: number | null
  reach: number | null
  avg_watch_ms: number | null
  likes: number | null
  shares: number | null
  saves: number | null
  comments: number | null
}

/** Statut de la cible Instagram de la version (celui du planning) ; une version annulée n'est pas rendue. */
export type TrialTargetStatus =
  | 'DRAFT' | 'SCHEDULED' | 'DISPATCHING' | 'PUBLISHING' | 'AWAITING_ROUTINE' | 'ROUTINE_CLAIMED' | 'MANUAL' | 'PAUSED'
  | 'PUBLISHED' | 'FAILED'

/** Une colonne : V1 est la publication principale, puis les versions par id de publication. */
export interface TrialVersion {
  n: number
  post_id: number
  target_id: number
  is_main: boolean
  account_id: number
  account_name: string | null
  status: TrialTargetStatus
  scheduled_at: string | null
  published_at: string | null
  url: string | null
  external_id: string | null
  video_id: number | null
  thumbnail_url: string | null
  stats_updated_at: string | null
  /** `null` : version pas encore partie, ou publiée sans chiffres relevés. */
  stats: TrialStats | null
}

export interface TrialComparison {
  main_id: number
  versions: TrialVersion[]
}

export type TrialMetric = keyof TrialStats

/** Même réponse avec l'id de la principale ou d'une version. */
export const trialStatsPath = (postId: number) => `/api/cm/posts/${postId}/variants/stats`

/** Lignes du tableau, dans cet ordre ; libellés : clés françaises passées au `t` de chaque projet. Meta ne donne aucune
 *  métrique de vues jusqu'au bout pour un Reel : le temps moyen regardé en tient lieu. */
export const TRIAL_ROWS: readonly { key: TrialMetric; label: string }[] = [
  { key: 'views', label: 'Vues' },
  { key: 'reach', label: 'Portée' },
  { key: 'avg_watch_ms', label: 'Temps moyen regardé' },
  { key: 'likes', label: 'J’aime' },
  { key: 'shares', label: 'Partages' },
  { key: 'saves', label: 'Enregistrements' },
  { key: 'comments', label: 'Commentaires' },
]

/** Libellé accessible ajouté à une meilleure valeur (clé française). */
export const BEST_LABEL = 'meilleure'

/** L'encart n'a de sens qu'à partir de deux versions. */
export const showTrialCompare = (data: TrialComparison | null | undefined): boolean => (data?.versions.length ?? 0) >= 2

/** En-tête de colonne : V1…Vn. */
export const versionLabel = (v: Pick<TrialVersion, 'n'>): string => `V${v.n}`

/** Version affichée, par id de publication : celle choisie si elle est dans la liste, sinon la publication ouverte
 *  (donc V1 quand la fiche est ouverte depuis le planning), sinon `null`. */
export function shownVersion(
  versions: readonly Pick<TrialVersion, 'post_id'>[], selected: number | null, opened: number | null,
): number | null {
  const listed = (id: number | null) => id !== null && versions.some(v => v.post_id === id)
  if (listed(selected)) return selected
  return listed(opened) ? opened : null
}

/** Nom du compte sous chaque colonne seulement si les versions sont sur plusieurs comptes. */
export const severalAccounts = (versions: readonly Pick<TrialVersion, 'account_id'>[]): boolean =>
  new Set(versions.map(v => v.account_id)).size > 1

/** Pour chaque valeur : est-ce la meilleure de sa ligne ? Les `null` sont ignorés ; rien n'est mis en avant tant que
 *  moins de deux versions ont un chiffre ou que le maximum vaut 0 ; à égalité, toutes celles au maximum. */
export function bestOf(values: readonly (number | null)[]): boolean[] {
  const known = values.filter((v): v is number => v !== null)
  const max = known.length >= 2 ? Math.max(...known) : 0
  return values.map(v => max > 0 && v === max)
}

/** Temps regardé en secondes arrondi au dixième : ce qui est affiché, donc aussi ce qui est comparé. */
const watchSeconds = (ms: number | null): number | null => (ms === null ? null : Math.round(ms / 100) / 10)

/** Temps regardé en secondes, une décimale au plus ; `null` → tiret. `num` : formateur de nombres du projet. */
export function formatWatch(ms: number | null, num: Fmt): string {
  const s = watchSeconds(ms)
  return s === null ? '—' : `${num(s)} s`
}

/** Texte d'une cellule ; `null` → tiret, 0 reste 0. */
export function cellText(key: TrialMetric, value: number | null, num: Fmt): string {
  if (key === 'avg_watch_ms') return formatWatch(value, num)
  return value === null ? '—' : num(value)
}

export interface TrialCell { value: number | null; text: string; best: boolean }

/** Tableau prêt à afficher : une ligne par chiffre, une cellule par version (dans l'ordre des versions). */
export function trialGrid(versions: readonly Pick<TrialVersion, 'stats'>[], num: Fmt):
  { key: TrialMetric; label: string; cells: TrialCell[] }[] {
  return TRIAL_ROWS.map(({ key, label }) => {
    const values = versions.map(v => v.stats?.[key] ?? null)
    const best = bestOf(key === 'avg_watch_ms' ? values.map(watchSeconds) : values)
    return { key, label, cells: values.map((value, i) => ({ value, text: cellText(key, value, num), best: best[i] })) }
  })
}
