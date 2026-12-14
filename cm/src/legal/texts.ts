// Textes Markdown des pages légales (confidentialité, conditions, pages par réseau), chargés un par un : une page
// n'emporte que celui qu'elle affiche, dans sa langue. Le pré-rendu les charge tous avant d'écrire les pages.
const loaders = import.meta.glob<string>(['./{privacy,terms}{,.en}.md', './platforms/*.md'], { query: '?raw', import: 'default' })

const loaded = new Map<string, string>()

/** Texte déjà chargé, ou null ; `file` relatif à ce dossier (`privacy.en.md`, `platforms/tiktok.md`). */
export const legalText = (file: string): string | null => loaded.get(file) ?? null

export async function loadLegalText(file: string): Promise<string> {
  const load = loaders[`./${file}`]
  if (!load) throw new Error(`texte légal inconnu : ${file}`)
  const text = loaded.get(file) ?? await load()
  loaded.set(file, text)
  return text
}

export const loadAllLegalTexts = () => Promise.all(Object.keys(loaders).map(k => loadLegalText(k.slice(2))))
