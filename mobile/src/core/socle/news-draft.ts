// FICHIER COPIÉ depuis shared/cm-core/socle/news-draft.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Rédaction d'un article (Administration → Nouveautés) : blocs avec les deux langues, opérations sur la liste et aperçu.
// L'aperçu suit les mêmes règles de repli que l'API (api/src/cm/apps/admin/changelog/article.py).
import type { NewsBlock, NewsColor, NewsFile, NewsMedia, NewsTone } from './news.ts'

/** Un fichier par format (site, app) et par langue. */
export interface NewsSlots { web?: number | null; web_en?: number | null; app?: number | null; app_en?: number | null }
export type NewsSlot = keyof NewsSlots
type Text = { text: string; text_en?: string | null }
export type NewsDraftBlock =
  | { type: 'heading'; color?: NewsColor | null } & Text
  | { type: 'text' } & Text
  | { type: 'steps' } & Text
  | { type: 'callout'; tone: NewsTone; title?: string | null; title_en?: string | null } & Text
  | { type: 'media'; media: NewsSlots; size: 'full' | 'center'; playback: 'loop' | 'player'; alt?: string | null; alt_en?: string | null
      caption?: string | null; caption_en?: string | null }
  | { type: 'button'; label: string; label_en?: string | null; href: string }
export type NewsBlockType = NewsDraftBlock['type']
/** Bloc en cours de rédaction : `key` suit le bloc quand il change de place. */
export type EditedBlock = NewsDraftBlock & { key: string }
export type NewsFiles = Record<number, NewsFile>
type Lang = 'fr' | 'en'

export const NEWS_BLOCK_LABEL: Record<NewsBlockType, string> = {
  heading: 'Titre', text: 'Texte', media: 'Image, GIF ou vidéo', steps: 'Étapes', callout: 'Encadré', button: 'Bouton',
}
export const NEWS_MAX_BLOCKS = 40

/** Rien d'autre qu'un texte : modifiable avec un simple champ (administration de l'app). */
export const isPlainText = (n: { cover: NewsSlots | null; blocks: NewsDraftBlock[] | null }): boolean =>
  !n.cover && (!n.blocks || (n.blocks.length === 1 && n.blocks[0].type === 'text'))

export function emptyBlock(type: NewsBlockType): NewsDraftBlock {
  switch (type) {
    case 'callout': return { type, tone: 'info', title: '', text: '' }
    case 'media': return { type, media: {}, size: 'full', playback: 'loop' }
    case 'button': return { type, label: '', href: '' }
    default: return { type, text: '' }
  }
}

/** Déplace un bloc d'un cran ; la liste d'origine si le bloc est déjà au bord. */
export function moveBlock<T>(list: T[], from: number, by: -1 | 1): T[] {
  const to = from + by
  if (to < 0 || to >= list.length) return list
  const next = [...list]
  ;[next[from], next[to]] = [next[to], next[from]]
  return next
}

const ORDER: Record<Lang, { web: NewsSlot[]; app: NewsSlot[] }> = {
  fr: { web: ['web', 'app', 'web_en', 'app_en'], app: ['app', 'web', 'app_en', 'web_en'] },
  en: { web: ['web_en', 'web', 'app_en', 'app'], app: ['app_en', 'app', 'web_en', 'web'] },
}
export const slotOf = (format: 'web' | 'app', lang: Lang): NewsSlot => ORDER[lang][format][0]

export function previewMedia(slots: NewsSlots | null | undefined, lang: Lang, files: NewsFiles): NewsMedia | null {
  const find = (format: 'web' | 'app') => ORDER[lang][format].map(s => files[slots?.[s] ?? 0]).find(Boolean)
  const web = find('web')
  const app = find('app')
  return web && app ? { web, app } : null
}

const plainSteps = (text: string) => text.split('\n').map(l => l.trim().replace(/^(?:[-*•]|\d+[.)])\s+/, '')).filter(Boolean)

/** Le bloc tel que le lira la personne, null s'il est encore vide. */
export function previewBlock(b: NewsDraftBlock, lang: Lang, files: NewsFiles): NewsBlock | null {
  const tr = (fr: string | null | undefined, en: string | null | undefined) => ((lang === 'en' && en?.trim()) || fr || '').trim()
  if (b.type === 'media') {
    const media = previewMedia(b.media, lang, files)
    return media && { type: b.type, size: b.size, playback: b.playback, ...media, alt: tr(b.alt, b.alt_en), caption: tr(b.caption, b.caption_en) }
  }
  if (b.type === 'button') {
    const label = tr(b.label, b.label_en)
    return label ? { type: b.type, label, href: b.href } : null
  }
  const text = tr(b.text, b.text_en)
  if (b.type === 'callout') {
    const title = tr(b.title, b.title_en)
    return text || title ? { type: b.type, tone: b.tone, title, text } : null
  }
  if (!text) return null
  if (b.type === 'steps') return { type: b.type, steps: plainSteps(text) }
  return b.type === 'heading' ? { type: b.type, text, color: b.color ?? null } : { type: b.type, text }
}

/** Entoure la sélection d'un champ de texte ; rend le texte et la nouvelle sélection (le mot, à retaper aussitôt). */
export function wrapSelection(value: string, start: number, end: number, before: string, after: string, placeholder: string) {
  const inner = value.slice(start, end) || placeholder
  return { value: value.slice(0, start) + before + inner + after + value.slice(end), start: start + before.length, end: start + before.length + inner.length }
}
