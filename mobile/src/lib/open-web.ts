// Web seulement (essai v2.cm.chapote.fr) : ouvrir une page de cm.chapote.fr ou d'une plateforme depuis l'app web.
// Nouvel onglet ; si le navigateur le bloque (ouverture après une attente réseau, hors du geste), même onglet.
// Jamais appelé sur Android / iOS (les appels passent par Platform.OS === 'web' ou un fichier .web).
export function openWebPage(url: string): void {
  const w = globalThis as unknown as { open?: (u: string, target: string) => { opener: unknown } | null; location?: { assign: (u: string) => void } }
  const tab = w.open?.(url, '_blank') ?? null
  if (tab) { try { tab.opener = null } catch { /* autre origine */ } return }
  w.location?.assign(url)
}
