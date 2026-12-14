// Hydratation des pages publiques pré-rendues (scripts/prerender.mjs) : le navigateur reprend le HTML du build au lieu
// de le redessiner, à condition que son premier rendu soit exactement celui du build. Règles pures (testées :
// hydration.test.ts) et outils de rendu.
import { useEffect, useLayoutEffect, useSyncExternalStore, type ReactNode } from 'react'
import type { Lang } from './i18n/index.ts'
import { pathLang } from './lang-path.ts'
import { EN_PAGES } from './public-pages.ts'
import { legalEnPath, legalFiles, legalPath, PLATFORM_LEGAL } from './legal/platform-legal.ts'

/** Paramètres d'adresse sans effet sur le rendu (liens partagés, campagnes) : la page s'hydrate quand même. */
const NEUTRAL_PARAM = /^(?:utm_\w+|fbclid|gclid|msclkid|ref)$/

const clean = (path: string) => path.replace(/\/+$/, '') || '/'

/** Langue d'une page pré-rendue : celle de son adresse, sinon le français. */
export const prerenderLang = (route: string): Lang => pathLang(route) ?? 'fr'

/** Vrai si le premier rendu du navigateur sera celui de la page pré-rendue `route` : même adresse, même langue, et
 *  aucun paramètre qui change la page (`?version=`, `?lang=`…). */
export function canHydrate(route: string | null, pathname: string, search: string, lang: Lang): boolean {
  if (route == null || clean(route) !== clean(pathname)) return false
  if ([...new URLSearchParams(search).keys()].some(k => !NEUTRAL_PARAM.test(k))) return false
  return lang === prerenderLang(route)
}

/** Texte légal affiché à l'adresse `pathname` dans la langue `lang` (fichier relatif à src/legal/), ou null. */
export function legalFileAt(pathname: string, lang: Lang): string | null {
  const path = clean(pathname)
  const ext = lang === 'en' ? '.en.md' : '.md'
  if (path === '/privacy' || path === EN_PAGES.privacy) return `privacy${ext}`
  if (path === '/terms' || path === EN_PAGES.terms) return `terms${ext}`
  const entry = PLATFORM_LEGAL.find(p => legalPath(p.slug) === path || legalEnPath(p.network) === path)
  return entry ? legalFiles(entry.network)[lang] : null
}

const noSubscribe = () => () => {}

/** `server` au rendu du build et pendant l'hydratation (même HTML), `client()` ensuite : React redessine le composant
 *  une fois la page reprise. Pour ce qui dépend du navigateur (adresse, préférences d'affichage, stockage). */
export const useAfterHydration = <T>(client: () => T, server: T): T => useSyncExternalStore(noSubscribe, client, () => server)

/** Rendu seulement dans le navigateur, une fois la page reprise : ce qui n'existe pas dans le HTML pré-rendu.
 *  Composant à part : son rendu ne touche pas la coque, dont les parties pas encore hydratées seraient redessinées. */
export function AfterHydration({ children }: { children: ReactNode }) {
  return useAfterHydration(() => true, false) ? children : null
}

/** useLayoutEffect dans le navigateur ; useEffect (sans effet, sans avertissement) au rendu du build. */
export const useIsoLayoutEffect = typeof document === 'undefined' ? useEffect : useLayoutEffect

let ending: (() => void) | null = null
/** Vrai de hydrateRoot (main.tsx) jusqu'à la page hydratée (shell.tsx, `endHydration`). */
export const isHydrating = (): boolean => ending !== null
export function startHydration(onEnd: () => void) { ending = onEnd }
export function endHydration() {
  const end = ending
  ending = null
  end?.()
}
