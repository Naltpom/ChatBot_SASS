// Web seulement : ouvrir une page de cm.chapote.fr ou d'une plateforme depuis la version web de l'app (Expo web).
// Nouvel onglet sans opener ; si le navigateur le bloque, même onglet.
// Jamais appelé sur Android / iOS (les appels passent par Platform.OS === 'web').
export function openWebPage(url: string): void {
  const w = globalThis as unknown as { open?: (u: string, target: string) => { opener: unknown } | null; location?: { assign: (u: string) => void } }
  const tab = w.open?.(url, '_blank') ?? null
  if (tab) { try { tab.opener = null } catch { /* autre origine */ } return }
  w.location?.assign(url)
}
