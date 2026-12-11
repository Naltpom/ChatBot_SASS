// Textes des guides et pages servies, lus au build : le pré-rendu et la première peinture ont le texte sans requête.
import { guideFile, guidePages, type GuidePage } from './guides'

const TEXTS = import.meta.glob<string>('./articles/*.md', { query: '?raw', import: 'default', eager: true })

const textOfFile = (file: string): string | null => {
  const md = TEXTS[`./articles/${file}`]
  return md?.trim() ? md : null
}

/** Pages du registre dont le texte existe. */
export const PAGES: readonly GuidePage[] = guidePages(file => textOfFile(file) !== null)

export const pageText = (page: GuidePage): string => textOfFile(guideFile(page.guide, page.lang)) ?? ''
