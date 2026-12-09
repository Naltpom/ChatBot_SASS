// Liste des publications parcourue depuis la fiche ouverte du planning, gardée en mémoire et retrouvée par un jeton
// passé dans l'adresse de la fiche (une liste dans l'adresse ferait des liens sans limite de longueur).

/** Listes gardées au plus : chaque ouverture en ajoute une, les plus anciennes ne servent plus. */
export const NAV_LISTS_MAX = 20

const lists = new Map<string, readonly number[]>()
let seq = 0
// Préfixe propre au lancement : un jeton resté dans un lien ne retrouve jamais la liste d'un autre lancement.
const run = Date.now().toString(36)

/** Garde une copie de la liste et rend son jeton. */
export function saveNavList(ids: readonly number[]): string {
  seq += 1
  const token = `${run}-${seq}`
  lists.set(token, [...ids])
  for (const old of lists.keys()) {
    if (lists.size <= NAV_LISTS_MAX) break
    lists.delete(old)
  }
  return token
}

/** Liste du jeton ; `null` sans jeton ou pour un jeton inconnu (fiche ouverte hors planning : pas de navigation). */
export function navList(token: string | null | undefined): readonly number[] | null {
  return token ? lists.get(token) ?? null : null
}
