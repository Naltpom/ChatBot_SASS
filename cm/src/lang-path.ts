// Langue donnée par l'adresse. Une page publique qui a une version anglaise est servie en anglais sous /en/… et en
// français à son adresse d'origine, quelle que soit la langue du navigateur ou le réglage du compte : Google indexe
// chaque version à son adresse, et le pré-rendu sait dans quelle langue écrire chaque page. Les autres adresses
// suivent le réglage « Langue ».
import type { Lang } from './i18n/index.ts'

export const EN_PREFIX = '/en'

/** Racines françaises dont la langue suit l'adresse (leur version anglaise est sous /en). */
export const FR_PATH_ROOTS: readonly string[] = ['/guides', '/alternatives']

const under = (path: string, root: string) => path === root || path.startsWith(`${root}/`)
const clean = (pathname: string) => pathname.replace(/\/+$/, '') || '/'

/** Langue imposée par l'adresse, ou null si l'adresse suit le réglage de la personne. */
export function pathLang(pathname: string, roots: readonly string[] = FR_PATH_ROOTS): Lang | null {
  const path = clean(pathname)
  if (under(path, EN_PREFIX)) return 'en'
  return roots.some(r => under(path, r)) ? 'fr' : null
}

/** Adresse française → la même sous /en (pages dont l'adresse anglaise ne change que par le préfixe). */
export const enPath = (frPath: string): string => (frPath === '/' ? EN_PREFIX : `${EN_PREFIX}${frPath}`)

/** Valeurs de `og:locale`, `inLanguage` (JSON-LD) et `hreflang` d'une langue. */
export const OG_LOCALE: Record<Lang, string> = { fr: 'fr_FR', en: 'en_US' }
export const LD_LANGUAGE: Record<Lang, string> = { fr: 'fr-FR', en: 'en-US' }

/** Versions d'une page pour les liens `hreflang` : chacune se cite elle-même et cite l'autre ; x-default = la version
 *  française, celle du site d'origine. Vide sans version anglaise. */
export function hreflangLinks(frPath: string, enPathOrNull: string | null): { hreflang: string; path: string }[] {
  if (!enPathOrNull) return []
  return [{ hreflang: 'fr', path: frPath }, { hreflang: 'en', path: enPathOrNull }, { hreflang: 'x-default', path: frPath }]
}
