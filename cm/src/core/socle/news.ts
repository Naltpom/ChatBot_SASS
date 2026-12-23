// FICHIER COPIÉ depuis shared/cm-core/socle/news.ts : ne le modifiez pas ici (node shared/sync.mjs).
// « Quoi de neuf » : contenu d'une nouveauté (texte simple ou article en blocs), découpage du texte en morceaux que le
// site et l'app affichent avec leurs propres composants, et règles de la fenêtre de rappel. Contrat :
// api/src/cm/apps/admin/changelog/schemas.py.

export const NEWS_COLORS = ['violet', 'pink', 'red', 'orange', 'green', 'teal', 'blue'] as const
export type NewsColor = typeof NEWS_COLORS[number]
export const NEWS_COLOR_LABEL: Record<NewsColor, string> = {
  violet: 'Violet', pink: 'Rose', red: 'Rouge', orange: 'Orange', green: 'Vert', teal: 'Turquoise', blue: 'Bleu',
}
/** Couleurs lisibles en texte : au moins 4,5:1 sur les fonds clairs, puis sur les fonds sombres. */
export const NEWS_COLOR_HEX: Record<NewsColor, { light: string; dark: string }> = {
  violet: { light: '#6D3FD1', dark: '#B79CFF' }, pink: { light: '#C2185B', dark: '#FF7DAE' },
  red: { light: '#C62828', dark: '#FF8A80' }, orange: { light: '#B4440E', dark: '#FF9A62' },
  green: { light: '#1B7336', dark: '#5BD684' }, teal: { light: '#0B7180', dark: '#4FD1E0' },
  blue: { light: '#0B5FC4', dark: '#7DB5FF' },
}

/** Fichier prêt ; `poster` : image fixe d'une vidéo. Adresses relatives à l'API. */
export interface NewsFile {
  id: number; filename: string; size: number; kind: 'image' | 'gif' | 'video'; width: number; height: number
  url: string; poster: string | null
}
/** Média dans la langue lue, par format. */
export interface NewsMedia { web: NewsFile; app: NewsFile }
export type NewsTone = 'info' | 'success' | 'warning'
export type NewsBlock =
  | { type: 'heading'; text: string; color: NewsColor | null }
  | { type: 'text'; text: string }
  | { type: 'steps'; steps: string[] }
  | { type: 'callout'; tone: NewsTone; title: string; text: string }
  | NewsMediaBlock
  | { type: 'button'; label: string; href: string }
export type NewsMediaBlock = NewsMedia & { type: 'media'; size: 'full' | 'center'; playback: 'loop' | 'player'; alt: string; caption: string }

/** `body` : version texte ; `blocks` null pour une nouveauté en texte simple. Champs facultatifs : le site et l'app
 *  s'affichent aussi avec une API qui ne les envoie pas. */
export interface NewsItem {
  id: number; title: string; body: string; platform: 'all' | 'web' | 'app'; date: string; new: boolean
  lead?: string | null; accent?: NewsColor | null; cover?: NewsMedia | null; blocks?: NewsBlock[] | null
}
export type NewsLatest = Pick<NewsItem, 'id' | 'title' | 'lead' | 'accent' | 'cover'>
/** `remind` : nouveautés annoncées par la fenêtre de rappel, `latest` la plus récente ; absents, pas de fenêtre. */
export interface NewsUnseen { unseen: number; remind?: number; latest?: NewsLatest | null }

/** Nouveauté qui a sa propre page ; les autres se lisent en entier dans la liste. */
export const isArticle = (e: Pick<NewsItem, 'cover' | 'blocks'>): boolean => !!e.cover || (e.blocks?.length ?? 0) > 1
export const newsPath = (id: number): string => `/quoi-de-neuf/${id}`
/** Page à ouvrir depuis la fenêtre de rappel : l'article s'il est seul à lire, sinon la liste. */
export const reminderPath = (u: NewsUnseen): string => u.remind === 1 && u.latest ? newsPath(u.latest.id) : '/quoi-de-neuf'
/** Fermée, la fenêtre ne revient pas sur la même page (`closedOn`) ; elle revient au changement de page suivant. */
export const reminderShown = (u: NewsUnseen, page: string, closedOn: string | null, reading: boolean): boolean =>
  !!u.latest && (u.remind ?? 0) > 0 && !reading && page !== closedOn

export interface Span { text: string; bold?: boolean; href?: string; color?: NewsColor }
export interface TextPart { kind: 'p' | 'li'; spans: Span[] }

const INLINE = /\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g
const isColor = (s: string): s is NewsColor => (NEWS_COLORS as readonly string[]).includes(s)

/** Gras, liens et couleurs (`[mot](#pink)`) d'une ligne ; gras et couleur s'imbriquent dans les deux sens. */
export function spans(line: string): Span[] {
  const out: Span[] = []
  let at = 0
  for (const m of line.matchAll(INLINE)) {
    if (m.index > at) out.push({ text: line.slice(at, m.index) })
    if (m[1] != null) out.push(...spans(m[1]).map(s => ({ ...s, bold: true })))
    else if (m[3].startsWith('#') && isColor(m[3].slice(1))) {
      const color = m[3].slice(1) as NewsColor
      out.push(...spans(m[2]).map(s => ({ ...s, color })))
    } else out.push(...spans(m[2]).map(s => ({ ...s, href: m[3] })))
    at = m.index + m[0].length
  }
  if (at < line.length) out.push({ text: line.slice(at) })
  return out
}

/** Texte découpé : un paragraphe par groupe de lignes, une puce par ligne « - » (ou « * », « 1. »). Titres
 *  (« # … ») en gras. */
export function textParts(md: string): TextPart[] {
  const parts: TextPart[] = []
  let para: string[] = []
  const flush = () => { if (para.length) { parts.push({ kind: 'p', spans: spans(para.join(' ')) }); para = [] } }
  for (const raw of md.replaceAll('\r\n', '\n').split('\n')) {
    const line = raw.trim()
    const li = /^(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line)
    const h = /^#{1,6}\s+(.*)$/.exec(line)
    if (!line) flush()
    else if (li) { flush(); parts.push({ kind: 'li', spans: spans(li[1]) }) }
    else if (h) { flush(); parts.push({ kind: 'p', spans: [{ text: h[1], bold: true }] }) }
    else para.push(line)
  }
  flush()
  return parts
}

/** Lien d'une nouveauté : chemin du site (« /partage ») ou adresse complète ; rien d'autre n'est ouvert. */
export function newsHref(href: string, site: string): string | null {
  if (href.startsWith('/') && !href.startsWith('//')) return site.replace(/\/$/, '') + href
  return href.startsWith('https://') ? href : null
}
