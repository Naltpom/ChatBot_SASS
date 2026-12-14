// Textes des guides et pages servies. Au build, seul le titre H1 de chaque article entre dans le JavaScript
// (requête `?h1`, plugin de vite.config.ts) : listes, fil d'Ariane et pages servies. Le texte d'un article est un
// morceau à part, chargé par la page qui l'affiche ; le pré-rendu les charge tous avant d'écrire les pages.
import { guideFile, guideHeadline, guidePages, pathPage, type GuidePage } from './guides'

/** Ligne du titre H1 de chaque article, '' s'il n'en a pas ; null pour un fichier vide. */
const HEADINGS = import.meta.glob<string | null>('./articles/*.md', { query: '?h1', import: 'default', eager: true })
const LOADERS = import.meta.glob<string>('./articles/*.md', { query: '?raw', import: 'default' })

const keyOf = (page: GuidePage) => `./articles/${guideFile(page.guide, page.lang)}`

/** Pages du registre dont le texte existe. */
export const PAGES: readonly GuidePage[] = guidePages(file => HEADINGS[`./articles/${file}`] != null)

const loaded = new Map<string, string>()

/** Texte déjà chargé d'une page, ou null. */
export const pageText = (page: GuidePage): string | null => loaded.get(keyOf(page)) ?? null

export async function loadPageText(page: GuidePage): Promise<string> {
  const key = keyOf(page)
  const text = loaded.get(key) ?? await LOADERS[key]()
  loaded.set(key, text)
  return text
}

/** Texte de la page servie à l'adresse `pathname` (aucun si ce n'est pas un guide). */
export async function loadTextAt(pathname: string): Promise<void> {
  const page = pathPage(PAGES, pathname)
  if (page) await loadPageText(page)
}

export const loadAllPageTexts = () => Promise.all(PAGES.map(loadPageText))

/** Nom affiché d'une page dans les listes et le fil d'Ariane : son titre H1, sans le suffixe « · Chapote CM » du
 *  titre de l'onglet. */
export const pageHeadline = (page: GuidePage): string => guideHeadline(HEADINGS[keyOf(page)] ?? '') ?? page.title
