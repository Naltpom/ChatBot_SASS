// Fiche de publication : logique pure (comme PublicationSheet / PlatformCard du site). Ce qui est propre à chaque
// plateforme (lignes, texte modifiable, lien, textes à copier) est dans son entrée du registre (lib/platforms.ts, sheet).
import type { CalendarItem, Post, Target } from '../../../lib/api'
import { appPlatform, platformDef, PLATFORM_IDS, publishedLinkOf, type TextKey } from '../../../lib/platforms.ts'
import { mediaPreview } from '../../../core/socle/planning-actions.ts'
import { isThreadsTextKind, type ThreadsTextKind } from '../../../core/apps/content/composer/threads-kinds.ts'
import type { TargetItem } from './calendar'

export { FACEBOOK_FORMAT } from '../../../lib/platforms.ts'

const HASHTAG = /#[^\s#.,;!?]+/g

/** Légende commune : texte sans hashtags, et hashtags à part (sans doublon). */
export function splitCommon(common: string): { body: string; tags: string[] } {
  const tags = [...new Set(common.match(HASHTAG) || [])]
  const body = common.replaceAll(HASHTAG, '').replaceAll(/[ \t]+\n/g, '\n').replaceAll(/\n{3,}/g, '\n\n').trim()
  return { body, tags }
}

/** Seulement ce qui diffère du texte commun, pour une plateforme. */
export function diffsOf(item: CalendarItem, common: string): [string, string][] {
  const out: [string, string][] = []
  if (item.kind !== 'target') return out
  const o = item.options || {}
  const P = appPlatform(item.platform)
  // Texte propre (textKey du registre partagé) ; plateforme inconnue de l'app : description, « Légende » (repli d'avant).
  const own = o[P ? platformDef(item.platform).textKey : 'description']
  if (own && item.status !== 'INBOX' && String(own).trim() !== common.trim()) out.push([P ? P.sheet.ownLabel : 'Légende', String(own)])
  if (P) out.push(...P.sheet.diffs(o, item))
  return out
}

/** Remplit {n} sans traduire (français, la langue source). */
const fillFr = (k: string, v: Record<string, string | number> = {}) => k.replaceAll(/\{(\w+)\}/g, (m, n) => (n in v ? String(v[n]) : m))

/** Nature d'une publication à afficher (rien pour une vidéo, la nature habituelle) : « Texte », « Image »,
 *  « Carrousel · 3 éléments ». Absent (serveur plus ancien) : vidéo. Libellé de mediaPreview, traduit par `tr` (t()
 *  de l'app dans la fiche : la clé « Carrousel · {n} éléments » est traduite AVANT d'y mettre le nombre). */
export function kindLabel(p: { kind?: string | null; item_count?: number | null },
  tr: (key: string, params?: Record<string, string | number>) => string = fillFr): string | null {
  if (!p.kind || p.kind === 'video') return null
  const badge = mediaPreview({ kind: p.kind, itemCount: p.item_count }).badge
  return badge ? tr(badge, { n: p.item_count ?? '' }) : null
}
/** Publication vidéo (lecture, durée, téléchargement de la vidéo et de la miniature). */
export const isVideoPost = (p: { kind?: string | null }) => !p.kind || p.kind === 'video'

/** Une cible du post vue comme un élément du calendrier. */
export const targetItem = (t: Target, title: string): TargetItem => ({ ...t, kind: 'target', at: t.published_at || t.scheduled_at, title })

/** Période à lire dans le calendrier pour retrouver les vidéos publiées d'un post (chiffres, fiche vidéo). */
export function postWindow(post: Post): [Date, Date] | null {
  const times = post.targets.map(t => new Date(t.published_at || t.scheduled_at).getTime()).filter(n => !Number.isNaN(n))
  if (!times.length) return null
  const day = 86400e3
  const start = Math.min(...times) - day
  const end = Math.min(Math.max(...times) + day, start + 119 * day)
  return [new Date(start), new Date(end)]
}

/** Éléments d'une publication : ceux du calendrier (avec les vidéos relevées) puis les cibles manquantes du post. */
export function postItems(post: Post, calendar: CalendarItem[]): CalendarItem[] {
  const own = calendar.filter(i => i.group === `p${post.id}`)
  const out: CalendarItem[] = [...own]
  for (const t of post.targets) {
    if (t.status === 'CANCELLED') continue
    if (own.some(i => (i.kind === 'target' && i.id === t.id) || (i.kind === 'video' && i.platform === t.platform && i.account_id === t.account_id))) continue
    out.push(targetItem(t, post.title))
  }
  return out.sort((a, b) => a.at.localeCompare(b.at))
}

/** Cartes de plateforme de la fiche. Brouillon : ses cibles DRAFT sont dans le panneau du brouillon ; celles déjà
 *  programmées ou publiées (brouillon partiel) gardent leur carte. */
export function sheetCards(items: CalendarItem[], draft: boolean): CalendarItem[] {
  return draft ? items.filter(i => !(i.kind === 'target' && i.status === 'DRAFT')) : items
}

/** Données chargées pour cet id, sinon null : pendant le chargement d'une autre version, le chargeur garde celles de la
 *  précédente, qu'il ne faut pas montrer sous le nom de la nouvelle. */
export const loadedFor = <T extends { id: number }>(data: T | null | undefined, id: number | null): T | null =>
  id !== null && data?.id === id ? data : null

/** Carte ouverte au départ : l'échec s'il y en a un, sinon la seule carte. */
export function initialOpen(items: CalendarItem[]): string | null {
  const f = items.find(i => i.kind === 'target' && i.status === 'FAILED') || (items.length === 1 ? items[0] : null)
  return f ? `${f.kind}-${f.id}` : null
}

/** Le texte modifiable d'une cible (légende ; titre pour YouTube), ou null s'il ne se modifie pas (brouillon TikTok). */
export function editableText(t: Pick<Target, 'platform' | 'options'>): { key: TextKey; label: string; max: number } | null {
  const P = appPlatform(t.platform)
  if (!P) return { key: 'title', label: 'Légende', max: 2200 }          // plateforme inconnue de l'app : repli d'avant
  const e = P.sheet.edit
  if (e.locked?.(t.options || {})) return null
  return { key: platformDef(t.platform).editKey, label: e.label, max: e.max }
}
/** Modification d'une cible pas encore partie, comme PATCH /targets/{id} l'accepte : programmée (heure et texte) ou
 *  brouillon (texte seul : son heure se choisit en programmant le brouillon), sinon null. `can_edit` ne suffit pas :
 *  il vaut aussi pour une cible confiée à la routine, que l'API refuse de modifier. */
export function targetEditMode(item: { status?: string }): 'scheduled' | 'draft' | null {
  return item.status === 'SCHEDULED' ? 'scheduled' : item.status === 'DRAFT' ? 'draft' : null
}
/** Corps de PATCH /targets/{id} hors sondage, texte long et fil : heure (aucune pour un brouillon) et texte modifiable. */
export function targetTextPatch(when: Date | null, edit: { key: string } | null, text: string):
  { scheduled_at?: string; options?: Record<string, unknown> } {
  return { ...(when ? { scheduled_at: when.toISOString() } : {}), ...(edit ? { options: { [edit.key]: text } } : {}) }
}
/** Cible Threads d'un sondage, d'un texte long ou d'un fil encore modifiable : sa nature (choix, texte long ou suites
 *  modifiables avec le texte), sinon null. */
export function threadsKindEditOf(item: { platform: string; status?: string }, kind: string | null | undefined): ThreadsTextKind | null {
  return item.platform === 'threads' && targetEditMode(item) && kind && isThreadsTextKind(kind) ? kind : null
}
/** Une carte bloque-t-elle le passage à une autre publication ? Seulement dépliée : une saisie restée ouverte dans une
 *  carte repliée n'est plus visible et ne retient pas la fiche. */
export const editOpen = (open: boolean, editing: boolean, linkEdit: boolean) => open && (editing || linkEdit)
/** Le texte modifiable s'écrit-il sur plusieurs lignes ? (non pour un titre YouTube) */
export const editMultiline = (platform: string) => appPlatform(platform)?.sheet.edit.multiline ?? true

/** Le lien TikTok saisi à la main est-il plausible ? Ancienne règle (sans vt.tiktok.com), gardée pour ses tests ;
 *  l'app utilise linkOk. (vide = accepté : facultatif) */
export const tiktokLinkOk = (s: string) => !s.trim() || /^https:\/\/(www\.|vm\.|m\.)?tiktok\.com\//i.test(s.trim())

/** Exemple de lien affiché pour chaque plateforme (lien d'une publication faite à la main). */
export const LINK_EXAMPLE: Record<string, string> = Object.fromEntries(PLATFORM_IDS.flatMap((p): [string, string][] => {
  const link = publishedLinkOf(p)
  return link ? [[p, link.example]] : []
}))
/** Le lien collé à la main est-il plausible pour ce réseau ? (vide = accepté : facultatif) */
export const linkOk = (platform: string, s: string) => !s.trim() || (publishedLinkOf(platform)?.pattern ?? /^https:\/\//i).test(s.trim())

/** Textes à copier pour publier soi-même : légende (ou titre + description pour YouTube). */
export function manualTexts(t: Pick<Target, 'platform' | 'options'>, common: string): [string, string][] {
  const o = t.options || {}
  const tags = Array.isArray(o.hashtags) && o.hashtags.length ? o.hashtags.map((h: string) => `#${String(h).replace(/^#/, '')}`).join(' ') : ''
  const withTags = (s: string) => (tags && !s.includes(tags) ? `${s}\n\n${tags}` : s).trim()
  const P = appPlatform(t.platform)
  if (P) return P.sheet.manualTexts(o, common, withTags)
  // Plateforme inconnue de l'app : légende (titre, sinon légende).
  const own = String((o.title || o.caption) || common || '').trim()
  return own ? [['Légende', withTags(own)]] : []
}

/** Références d'une publication avec une valeur ({clé: valeur} → [clé, valeur] triés par clé) ; absentes : aucune. */
export function postReferences(p: Pick<Post, 'references'>): [string, string][] {
  return Object.entries(p.references || {})
    .filter((e): e is [string, string] => typeof e[1] === 'string' && !!e[1].trim())
    .sort(([a], [b]) => a.localeCompare(b))
}
