// « Quoi de neuf » sans React (testé : news-logic.test.ts) : le texte d'une nouveauté, écrit en Markdown simple
// par l'équipe (paragraphes, listes « - », **gras**, [lien](/partage)), découpé en blocs que l'écran affiche avec
// ses propres composants (pas de moteur Markdown dans l'app). Le reste du Markdown reste du texte.

export interface Span { text: string; bold?: boolean; href?: string }
export interface Block { kind: 'p' | 'li'; spans: Span[] }

const INLINE = /\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g

/** Gras et liens d'une ligne. */
export function spans(line: string): Span[] {
  const out: Span[] = []
  let at = 0
  for (const m of line.matchAll(INLINE)) {
    if (m.index! > at) out.push({ text: line.slice(at, m.index) })
    if (m[1] != null) out.push({ text: m[1], bold: true })
    else out.push({ text: m[2], href: m[3] })
    at = m.index! + m[0].length
  }
  if (at < line.length) out.push({ text: line.slice(at) })
  return out
}

/** Blocs du texte : un paragraphe par groupe de lignes, une puce par ligne « - » (ou « * », « 1. »). Titres
 *  (« # … ») en gras. */
export function newsBlocks(md: string): Block[] {
  const blocks: Block[] = []
  let para: string[] = []
  const flush = () => { if (para.length) { blocks.push({ kind: 'p', spans: spans(para.join(' ')) }); para = [] } }
  for (const raw of md.replaceAll('\r\n', '\n').split('\n')) {
    const line = raw.trim()
    const li = /^(?:[-*•]|\d+[.)])\s+(.*)$/.exec(line)
    const h = /^#{1,6}\s+(.*)$/.exec(line)
    if (!line) flush()
    else if (li) { flush(); blocks.push({ kind: 'li', spans: spans(li[1]) }) }
    else if (h) { flush(); blocks.push({ kind: 'p', spans: [{ text: h[1], bold: true }] }) }
    else para.push(line)
  }
  flush()
  return blocks
}

/** Lien d'une nouveauté : chemin du site (« /partage ») ou adresse complète ; rien d'autre n'est ouvert. */
export function newsHref(href: string, site: string): string | null {
  if (href.startsWith('/') && !href.startsWith('//')) return site.replace(/\/$/, '') + href
  return /^https:\/\//.test(href) ? href : null
}
