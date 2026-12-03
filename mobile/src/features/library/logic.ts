// Logique pure de la bibliothèque, des brouillons et de la recette (testée avec Node, sans React Native).
import type { Analysis, Asset, AssetState, DatePattern, Proposal, Recipe, Source } from '../../lib/api'
import { fill, type Translate } from '../../core/i18n.ts'

export const plural = (n: number, word: string, pl = `${word}s`) => `${n} ${n > 1 ? pl : word}`

/** Traducteur passé par l'écran (t de lib/i18n) ; par défaut `fill` (core/i18n.ts) : le français avec ses {valeurs}
 *  remplies. */
type Tr = Translate

// Adresse complète d'un média (mediaUrl) et adresse de lecture d'une vidéo (assetStreamPath) : core/api-paths.ts,
// communs avec le site.

// Pastille de la carte vidéo (assetBadge), ligne d'un dossier Drive (sourceLine) et tris (ASSET_SORTS,
// assetNaturalOrder) : core/library.ts, communs avec le site.

/** Message après l'ajout d'un dossier. */
export function addedFlash(s: Pick<Source, 'name' | 'videos' | 'scan' | 'last_error'>): { kind: 'ok' | 'err'; text: string } {
  if (s.scan?.ok === false || s.last_error)
    return { kind: 'err', text: `Dossier « ${s.name} » relié, mais sa lecture a échoué : ${s.scan?.error || s.last_error}` }
  const v = s.videos > 1 ? 's' : ''
  return { kind: 'ok', text: `Dossier « ${s.name} » relié : ${s.videos} vidéo${v} trouvée${v}.` }
}

export function emptyAssetsText(q: string, state: AssetState): string {
  if (q) return `Aucune vidéo ne correspond à « ${q} ».`
  if (state === 'new') return 'Toutes les vidéos ont déjà été programmées.'
  return 'Aucune vidéo pour le moment.'
}

export function captionHint(from: Asset['caption_from']): string {
  if (from === 'txt') return 'Lue dans le fichier .txt du même nom dans le Drive. Si vous la modifiez ici, le .txt ne l’écrasera plus.'
  if (from === 'user') return 'Modifiée dans Chapote.'
  return 'Astuce : un fichier .txt du même nom que la vidéo, dans le Drive, remplit la légende tout seul.'
}

/** « Publiée 2 fois, dernière le … · 1 à venir » ; `date` met une date en forme. */
export function usageText(a: Pick<Asset, 'published' | 'scheduled' | 'last_published_at'>, date: (iso: string) => string, tr: Tr = fill): string {
  const n = a.published
  let t = !n ? tr('Jamais publiée')
    : a.last_published_at ? (n === 1 ? tr('Publiée 1 fois, dernière le {date}', { date: date(a.last_published_at) }) : tr('Publiée {n} fois, dernière le {date}', { n, date: date(a.last_published_at) }))
    : (n === 1 ? tr('Publiée 1 fois') : tr('Publiée {n} fois', { n }))
  if (a.scheduled) t += ` · ${tr('{n} à venir', { n: a.scheduled })}`
  return t
}

export const STATE_OPTIONS: [AssetState, string][] = [['new', 'À publier'], ['used', 'Programmées'], ['all', 'Toutes']]

/** Ajoute une page à la liste sans doublon (une vidéo peut glisser d'une page à l'autre). */
export function mergeById<T extends { id: number }>(prev: T[], next: T[]): T[] {
  const seen = new Set(prev.map(x => x.id))
  return [...prev, ...next.filter(x => !seen.has(x.id))]
}

/** Heure d'un brouillon proposé. */
export function proposalWhen(p: Pick<Proposal, 'scheduled_at' | 'when_from'>, dateTime: (iso: string) => string): { text: string; warn: boolean } {
  if (!p.scheduled_at) return { text: 'Heure à choisir', warn: true }
  return { text: `${dateTime(p.scheduled_at)}${p.when_from === 'date' ? ' (heure par défaut)' : ''}`, warn: false }
}

export const archivedNote = (n: number) => `${n} brouillon${n > 1 ? 's' : ''} rangé${n > 1 ? 's' : ''} en archive.`

// ---------- Recette (« préparer les publications toutes seules ») ----------

export const PATTERNS: DatePattern[] = ['ymd_hm', 'ymd', 'dmy_hm', 'dmy', 'compact', 'none']
export const TITLE_FROM: Record<Recipe['title']['from'], string> = { folder: 'le nom du dossier', file: 'le nom du fichier', txt_first_line: 'la 1re ligne du .txt' }
export const LEVELS: [number, string][] = [[1, 'Directement dans le dossier partagé'], [2, 'Un niveau plus bas'], [3, 'Deux niveaux plus bas']]

type Targets = Pick<Analysis, 'accounts' | 'groups'> | null
export function recipeTargets(an: Targets, tr: Tr = fill): { key: string; name: string }[] {
  return [...(an?.groups || []).map(g => ({ ...g, name: tr('Groupe {name}', { name: g.name }) })), ...(an?.accounts || [])]
}
const nameOf = (an: Targets, k: string, tr: Tr) => recipeTargets(an, tr).find(t => t.key === k)?.name || k
const names = (an: Targets, ks: string[], tr: Tr) =>
  (ks.length > 2 ? `${ks.slice(0, 2).map(k => nameOf(an, k, tr)).join(', ')} +${ks.length - 2}` : ks.map(k => nameOf(an, k, tr)).join(', '))

export function accountSummary(r: Recipe, an: Targets, tr: Tr = fill): string {
  if (r.account.from === 'folder') {
    const pairs = Object.entries(r.account.map).filter(([f]) => f !== '*').map(([f, k]) => `${f} → ${names(an, k, tr)}`)
    return pairs.length ? tr('Selon le dossier : {pairs}', { pairs: pairs.join(' · ') }) : tr('Selon le dossier : à associer')
  }
  const all = (r.account.map['*'] || []).map(k => nameOf(an, k, tr)).join(', ')
  return all ? tr('Toujours : {names}', { names: all }) : tr('Toujours : les comptes proposés par défaut pour ce dossier')
}
export function whenSummary(r: Recipe, an: Pick<Analysis, 'patterns'> | null): string {
  if (r.when.pattern === 'none') return 'Je choisis l’heure en validant.'
  return `La date écrite dans le nom (comme « ${an?.patterns[r.when.pattern] ?? ''} »). Sans heure : ${r.when.default_time}.`
}
export function textSummary(r: Recipe): string {
  return `Titre : ${TITLE_FROM[r.title.from]}. Légende : ${r.caption.from === 'txt' ? 'le .txt' : 'aucune'}. Couverture : ${r.cover.from === 'image' ? 'l’image' : 'aucune'}.`
}
export const patternLabel = (p: DatePattern, an: Pick<Analysis, 'patterns'> | null) =>
  (p === 'none' ? 'Je choisis l’heure en validant' : `La date est écrite comme « ${an?.patterns[p] ?? ''} »`)

/** Copie modifiable d'une recette (les changements ne touchent jamais l'original). */
export const editRecipe = (r: Recipe, fn: (x: Recipe) => void): Recipe => {
  const x = JSON.parse(JSON.stringify(r)) as Recipe
  fn(x)
  return x
}
/** Associe (ou retire, avec '') un compte / groupe à un dossier, ou à tous (« * »). */
export const setMapping = (r: Recipe, folder: string, key: string) =>
  editRecipe(r, x => { if (key) x.account.map[folder] = [key]; else delete x.account.map[folder] })

/** « 9:5 » → « 09:05 » ; null si l'heure n'est pas valable. */
export function normalizeTime(v: string): string | null {
  const m = /^\s*(\d{1,2})\s*[:hH.]\s*(\d{1,2})?\s*$/.exec(v)
  if (!m) return null
  const h = Number(m[1]), min = Number(m[2] || 0)
  if (h > 23 || min > 59) return null
  return `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}`
}

export function recipeSavedNote(autoDrafts: boolean, proposed: number): string {
  if (!autoDrafts) return 'Préparation automatique désactivée.'
  return `C’est activé${proposed ? ` : ${proposed} publication${proposed > 1 ? 's' : ''} à valider` : ''}.`
}
