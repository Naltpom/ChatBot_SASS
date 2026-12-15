// Ce que le JavaScript du site garde d'un article (requête `?h1`, plugin de vite.config.ts) : sa ligne de titre H1.
// Sans import : lu par la configuration de Vite.

/** Ligne `# …` du texte, '' s'il n'en a pas ; null pour un texte vide (page non servie). */
export function headingLine(md: string): string | null {
  if (!md.trim()) return null
  return /^# .+$/m.exec(md)?.[0] ?? ''
}
