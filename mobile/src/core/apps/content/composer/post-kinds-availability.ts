// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/post-kinds-availability.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Types de publication que la personne peut choisir avec ses comptes, sans le référentiel des types (post-kinds.ts) :
// le motif d'un type grisé ne dépend que du registre des réseaux.
import { canPost, type PostRight } from '../../../socle/networks.ts'
import { PLATFORMS, isPlatform, platformDef, type PostKind } from '../../../socle/platforms.ts'

/** Identifiants de réseaux dans l'ordre du registre ; un réseau inconnu de ce front vient après, ordre gardé. */
export function registryOrder(ids: readonly string[]): string[] {
  const rank = (p: string) => (isPlatform(p) ? PLATFORMS.findIndex(d => d.id === p) : PLATFORMS.length)
  return ids.map((p, i) => ({ p, i })).sort((a, b) => rank(a.p) - rank(b.p) || a.i - b.i).map(({ p }) => p)
}

/** Nom d'un réseau ; un réseau inconnu de ce front garde son identifiant. */
export const platformLabel = (p: string): string => (isPlatform(p) ? platformDef(p).label : p)

/** Motif d'un type que la personne ne peut pas choisir : un compte à connecter (un réseau, ou plusieurs dont le
 *  dernier après « ou »), Instagram géré par la routine (Reel seulement), ou aucun réseau ouvert. */
export const KIND_OFF_TEXTS = {
  one: 'Connectez un compte {platform}',
  several: 'Connectez un compte {platforms} ou {last}',
  routine: 'Reel seulement : compte géré par la routine',
  closed: 'Aucune plateforme ne propose ce type pour l’instant.',
} as const

/** Motif à traduire : `text` (clé i18n) et ses variables, noms de réseaux jamais traduits. */
export interface KindReason { text: string; values: Readonly<Record<string, string>> }
export interface KindAvailability { available: boolean; reason: KindReason | null }
export interface KindAccount extends PostRight { platform: string; mode?: string | null; can_publish: boolean; role?: string | null }

/** Le type peut-il être choisi avec ces comptes ? Seuls comptent ceux où la personne peut publier. Réseaux du type :
 *  `postKinds` (GET /config → post_kinds), sinon les natures du registre. La vidéo, type par défaut, reste toujours
 *  disponible. */
export function kindAvailability(kind: PostKind, accounts: readonly KindAccount[],
  postKinds: Partial<Record<string, readonly string[]>> | null | undefined): KindAvailability {
  if (kind === 'video') return { available: true, reason: null }
  const platforms = postKinds?.[kind] ?? PLATFORMS.filter(d => d.kinds.includes(kind)).map(d => d.id as string)
  const mine = accounts.filter(a => a.can_publish && a.role !== 'viewer' && canPost(a) && platforms.includes(a.platform))
  if (mine.some(a => !(a.platform === 'instagram' && a.mode === 'routine'))) return { available: true, reason: null }
  if (mine.length) return { available: false, reason: { text: KIND_OFF_TEXTS.routine, values: {} } }
  const labels = registryOrder([...new Set(platforms)]).map(platformLabel)
  const last = labels.at(-1)
  if (last === undefined) return { available: false, reason: { text: KIND_OFF_TEXTS.closed, values: {} } }
  if (labels.length === 1) return { available: false, reason: { text: KIND_OFF_TEXTS.one, values: { platform: last } } }
  return { available: false, reason: { text: KIND_OFF_TEXTS.several, values: { platforms: labels.slice(0, -1).join(', '), last } } }
}
