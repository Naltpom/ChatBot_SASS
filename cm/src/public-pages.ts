// Pages publiques et leur version anglaise sous /en : registre lu par la coque (routes, langue de l'adresse), les pages
// (liens internes, sélecteur de langue), le pré-rendu et le plan du site.
// Les adresses françaises d'origine suivent le réglage « Langue » de la personne, comme les pages de l'app : des liens de
// l'app, des consoles développeur et des écrans d'autorisation des plateformes y mènent depuis toutes les langues.
// Google les lit en français (pré-rendu, robots reconnus par i18n). `?lang=fr|en` sur ces adresses, la connexion et
// l'inscription impose la langue de la page sans toucher au réglage.
import type { Lang } from './lib/i18n'
import { POST_KINDS_PAGE } from './core/socle/post-kinds-page.ts'
import { pageAlternates, servedIndexes, type GuidePage } from './apps/accueil/guides/guides.ts'
import { EN_PREFIX, hreflangLinks } from './lang-path.ts'
import { legalEnPath, legalPath, PLATFORM_LEGAL } from './legal/platform-legal.ts'

/** Adresses anglaises des pages qui ne viennent pas d'un registre. */
export const EN_PAGES = {
  home: EN_PREFIX,
  features: `${EN_PREFIX}/features`,
  vision: `${EN_PREFIX}/vision`,
  mcp: `${EN_PREFIX}/mcp-connector`,
  postKinds: `${EN_PREFIX}/post-types`,
  privacy: `${EN_PREFIX}/privacy`,
  terms: `${EN_PREFIX}/terms`,
  aiPolicy: `${EN_PREFIX}/ai-policy`,
  feedback: `${EN_PREFIX}/feedback`,
} as const

export interface PagePair {
  fr: string
  en: string
  /** Dernière mise à jour de la page française, AAAA-MM-JJ (lastmod du plan du site). */
  updated: string
}

/** Mise en ligne des versions anglaises : lastmod d'une version anglaise dont la page française est plus ancienne. */
const EN_PUBLISHED = '2026-12-11'
const LEGAL_UPDATED = '2026-12-11'

export const PAGE_PAIRS: readonly PagePair[] = [
  { fr: '/', en: EN_PAGES.home, updated: '2026-12-11' },
  { fr: '/fonctionnalites', en: EN_PAGES.features, updated: '2026-12-11' },
  { fr: '/vision', en: EN_PAGES.vision, updated: '2026-12-11' },
  { fr: '/connecteur-mcp', en: EN_PAGES.mcp, updated: '2026-12-09' },
  { fr: POST_KINDS_PAGE, en: EN_PAGES.postKinds, updated: '2026-12-11' },
  { fr: '/privacy', en: EN_PAGES.privacy, updated: '2026-12-11' },
  { fr: '/terms', en: EN_PAGES.terms, updated: '2026-12-11' },
  { fr: '/politique-ia', en: EN_PAGES.aiPolicy, updated: '2026-12-11' },
  { fr: '/avis', en: EN_PAGES.feedback, updated: '2026-11-26' },
  ...PLATFORM_LEGAL.map(p => ({ fr: legalPath(p.slug), en: legalEnPath(p.network), updated: LEGAL_UPDATED })),
]

/** Pages publiques servies en français seulement : les mentions légales, texte légal français écrit sans t(). */
export const FR_ONLY_PAGES: readonly { path: string; updated: string }[] = [{ path: '/mentions-legales', updated: '2026-11-30' }]

/** Connexion, inscription, mot de passe oublié : pas de version anglaise à elles, langue imposée par `?lang=`. */
export const AUTH_PATHS: readonly string[] = ['/connexion', '/inscription', '/mot-de-passe-oublie']

const clean = (pathname: string) => pathname.replace(/\/+$/, '') || '/'

/** Adresse anglaise d'une page française, ou null sans version anglaise. */
export const enAddress = (frPath: string): string | null => PAGE_PAIRS.find(p => p.fr === clean(frPath))?.en ?? null
/** Adresse française d'une page anglaise du registre, ou null. */
export const frAddress = (path: string): string | null => PAGE_PAIRS.find(p => p.en === clean(path))?.fr ?? null

const takesLangParam = (path: string) => AUTH_PATHS.includes(path) || enAddress(path) !== null

/** Langue imposée par `?lang=` : seulement sur une page française à version anglaise et sur les pages de connexion. */
export function queryLang(pathname: string, search: string): Lang | null {
  const v = new URLSearchParams(search).get('lang')
  return (v === 'fr' || v === 'en') && takesLangParam(clean(pathname)) ? v : null
}

/** Lien interne d'une page publique affichée en `shown`, pour une personne dont le réglage donne `setting` : la version
 *  anglaise de la page visée si elle existe, sinon `?lang=` quand la page visée suivrait le réglage dans l'autre
 *  langue. Lien inchangé dans tous les autres cas. */
export function localHref(href: string, shown: Lang, setting: Lang): string {
  const [, path = '', query = '', hash = ''] = /^([^?#]*)(\?[^#]*)?(#.*)?$/.exec(href) ?? []
  const en = shown === 'en' ? enAddress(path) : null
  if (en) return `${en}${query}${hash}`
  if (shown === setting || !takesLangParam(clean(path))) return href
  const params = new URLSearchParams(query)
  params.set('lang', shown)
  return `${path}?${params}${hash}`
}

/** Lien du sélecteur de langue : la même page dans l'autre langue que celle affichée ; null sans autre version. */
export function switchTarget(pathname: string, shown: Lang, setting: Lang): { path: string; lang: Lang } | null {
  const path = clean(pathname)
  const fromEn = frAddress(path)
  const fr = fromEn ?? (enAddress(path) ? path : null)
  if (!fr) return null
  if (!fromEn && shown === 'fr') return { path: enAddress(fr) ?? fr, lang: 'en' }
  return { path: localHref(fr, 'fr', setting), lang: 'fr' }
}

/** Adresse sous /en d'une page anglaise du registre ou de réseau : page publique qui pose son propre titre. */
export const isEnPublicPath = (pathname: string): boolean => frAddress(pathname) !== null

/** Une page du plan du site, avec ses versions (hreflang, vides sans autre version). */
export interface SitemapEntry {
  path: string
  lang: Lang
  updated: string
  alternates: { hreflang: string; path: string }[]
}

/** Pages publiques pré-rendues, dans l'ordre du plan du site : pages françaises, leurs versions anglaises, puis les
 *  guides servis (`guides` : pages de apps/accueil/guides/guide-texts.ts). */
export function publicEntries(guides: readonly GuidePage[]): SitemapEntry[] {
  const later = (a: string, b: string) => (a > b ? a : b)
  return [
    ...PAGE_PAIRS.map(p => ({ path: p.fr, lang: 'fr' as const, updated: p.updated, alternates: hreflangLinks(p.fr, p.en) })),
    ...FR_ONLY_PAGES.map(p => ({ path: p.path, lang: 'fr' as const, updated: p.updated, alternates: [] })),
    ...PAGE_PAIRS.map(p => ({ path: p.en, lang: 'en' as const, updated: later(p.updated, EN_PUBLISHED), alternates: hreflangLinks(p.fr, p.en) })),
    ...servedIndexes(guides).map(x => ({ path: x.path, lang: x.lang, updated: x.updated ?? EN_PUBLISHED, alternates: x.alternates })),
    ...guides.map(p => ({ path: p.path, lang: p.lang, updated: p.updated, alternates: pageAlternates(p) })),
  ]
}

/** Plan du site (sitemaps.org, versions en xhtml:link). */
export function sitemapXml(site: string, entries: readonly SitemapEntry[]): string {
  const url = (path: string) => `${site}${path}`
  const lines = entries.map(e => (e.alternates.length
    ? [
      '  <url>',
      `    <loc>${url(e.path)}</loc><lastmod>${e.updated}</lastmod>`,
      ...e.alternates.map(a => `    <xhtml:link rel="alternate" hreflang="${a.hreflang}" href="${url(a.path)}" />`),
      '  </url>',
    ].join('\n')
    : `  <url><loc>${url(e.path)}</loc><lastmod>${e.updated}</lastmod></url>`))
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ...lines,
    '</urlset>',
    '',
  ].join('\n')
}
