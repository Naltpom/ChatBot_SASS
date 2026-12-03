// Mise en page large (web à partir de 1 024 px), sans React (testée : layout-logic.test.ts).
// Même rangement que le site (cm/src/components/Layout.tsx) : barre latérale à gauche, contenu centré à droite.
// Sous le seuil, et toujours sur Android et iOS, l'app garde sa barre d'onglets en bas.

/** Seuil de la mise en page large (même valeur que le site : `@media (min-width: 1024px)`). */
export const WIDE_MIN = 1024
/** Largeur de la barre latérale (le site : `--sidebar-w: 256px`). */
export const SIDEBAR_W = 256
/** Largeur maximale du contenu : téléphone et tablette (inchangée), puis à côté de la barre latérale. */
export const CONTENT_MAX = 820
export const CONTENT_MAX_WIDE = 960

/** Barre latérale ? Seulement sur le web (le natif garde ses onglets, tablette comprise) et à partir de 1 024 px. */
export function isWide(os: string, width: number): boolean {
  return os === 'web' && width >= WIDE_MIN
}

export const contentMax = (wide: boolean) => (wide ? CONTENT_MAX_WIDE : CONTENT_MAX)

/** Écrans sans barre latérale : connexion, inscription, écrans d'attente ou de blocage (premier segment d'expo-router). */
const BARE = ['login', 'auth', 'welcome', 'onboarding', 'blocked', 'waitlist', 'maintenance', 'reset-password', 'join', 'oauth-return', 'setup']
export function showsSidebar(segments: readonly string[], signedIn: boolean): boolean {
  return signedIn && !BARE.includes(segments[0] ?? '')
}

export type SideKey = 'planning' | 'stats' | 'comments' | 'assistant' | 'drafts' | 'accounts' | 'people' | 'library' | 'settings' | 'whats-new' | 'help'
export interface SideItem { key: SideKey; href: string; label: string; tab: boolean; also?: string[] }

/** Entrées de la barre latérale, dans l'ordre du site : le suivi, puis « Gérer », puis en bas Réglages et l'aide
 *  (sur le site, ceux-ci sont dans le menu de l'avatar ; l'avatar de l'app garde aussi sa feuille « Moi »). */
export function sideItems(o: { comments: boolean; assistant: boolean; whatsNew: boolean }): { main: SideItem[]; manage: SideItem[]; foot: SideItem[] } {
  const main: SideItem[] = [
    { key: 'planning', href: '/', label: 'Planning', tab: true },
    { key: 'stats', href: '/stats', label: 'Stats', tab: true, also: ['/videos', '/video/'] },
  ]
  if (o.comments) main.push({ key: 'comments', href: '/comments', label: 'Commentaires', tab: true })
  if (o.assistant) main.push({ key: 'assistant', href: '/assistant', label: 'Assistant', tab: true })
  const manage: SideItem[] = [
    { key: 'drafts', href: '/drafts', label: 'Brouillons', tab: false },
    { key: 'accounts', href: '/accounts', label: 'Mes réseaux', tab: false, also: ['/account-sheet/'] },
    { key: 'people', href: '/people', label: 'Partage', tab: false },
    // Bibliothèque : onglet quand l'assistant n'est pas proposé, écran à part sinon (même règle que la barre du bas).
    { key: 'library', href: '/library', label: 'Bibliothèque', tab: true, also: ['/asset/'] },
  ]
  const foot: SideItem[] = [
    { key: 'settings', href: '/settings', label: 'Réglages', tab: false, also: ['/account', '/storage', '/assistant-settings'] },
    ...(o.whatsNew ? [{ key: 'whats-new' as const, href: '/whats-new', label: 'Quoi de neuf', tab: false }] : []),
    { key: 'help', href: '/settings/help', label: 'Aide et avis', tab: false },
  ]
  return { main, manage, foot }
}

/** L'entrée allumée pour une adresse (`usePathname()` d'expo-router) ; la plus précise gagne (/settings/help → Aide). */
export function activeSide(pathname: string, items: SideItem[]): SideKey | null {
  const p = pathname.replace(/\/+$/, '') || '/'
  let best: { key: SideKey; len: number } | null = null
  for (const it of items) {
    for (const h of [it.href, ...(it.also || [])]) {
      const hit = h === '/' ? p === '/' : h.endsWith('/') ? p.startsWith(h) : p === h || p.startsWith(`${h}/`)
      if (hit && (!best || h.length > best.len)) best = { key: it.key, len: h.length }
    }
  }
  return best?.key ?? null
}

/** Comment aller vers une entrée depuis l'écran affiché : on referme d'abord les écrans empilés au-dessus des
 *  onglets (la pile ne grandit pas à chaque clic, le retour ramène au Planning), puis on change d'onglet ou on
 *  ouvre l'écran. */
export function sideMove(target: SideItem, onTabs: boolean): { dismiss: boolean; how: 'navigate' | 'push' } {
  return { dismiss: !onTabs, how: target.tab ? 'navigate' : 'push' }
}
