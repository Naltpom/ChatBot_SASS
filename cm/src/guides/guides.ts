// Pages publiques écrites en Markdown pour le référencement : guides (/guides/<slug>) et pages « alternative »
// (/alternatives/<slug>), chacune avec une version anglaise facultative (/en/guides/<slug anglais>,
// /en/alternatives/<slug anglais>). Registre lu par les pages, le pré-rendu et les tests.
// Textes : articles/<slug>.md (guide) ou articles/alternative-<slug>.md, et la version anglaise à côté en .en.md.
// Une entrée sans fichier n'est ni routée, ni pré-rendue, ni dans le sitemap : guide-texts.ts ne garde que les pages
// dont le texte existe.
import type { Lang } from '../i18n/index.ts'
import { EN_PREFIX, hreflangLinks, LD_LANGUAGE } from '../lang-path.ts'
import { headingId } from '../legal/platform-legal.ts'

export type GuideKind = 'guide' | 'alternative'

interface GuideText {
  slug: string
  /** Balise <title>, telle quelle (TITLE_MAX au plus). */
  title: string
  /** Meta description (DESCRIPTION_MAX au plus). */
  description: string
}

export interface Guide extends GuideText {
  kind: GuideKind
  /** Dernière mise à jour du texte français, AAAA-MM-JJ : sitemap, JSON-LD et date affichée. */
  updated: string
  /** Slugs français des pages proposées en « À lire aussi » (uniques parmi guides et alternatives). */
  related: readonly string[]
  /** Version anglaise ; servie seulement si son fichier .en.md existe. `updated` : celle du français par défaut. */
  en?: GuideText & { updated?: string }
}

export const TITLE_MAX = 65
export const DESCRIPTION_MAX = 160
const UPDATED = '2026-12-11'

export const GUIDE_KINDS: readonly GuideKind[] = ['guide', 'alternative']

/** Page d'index de chaque type, par langue : adresse, textes du <head> et de la page. */
export const GUIDE_SECTIONS: Record<GuideKind, Record<Lang, { root: string; label: string; title: string; description: string; heading: string; intro: string }>> = {
  guide: {
    fr: {
      root: '/guides', label: 'Guides', heading: 'Guides : programmer et publier sur tes réseaux',
      title: 'Guides pour programmer tes publications · Chapote CM',
      description: 'Guides pas à pas pour programmer et publier tes vidéos, Reels, Shorts, posts et épisodes de podcast sur tous tes réseaux.',
      intro: 'Programmer une vidéo, un Reel, un Short, un post ou un épisode de podcast : chaque guide part de ce que le réseau permet vraiment.',
    },
    en: {
      root: `${EN_PREFIX}/guides`, label: 'Guides', heading: 'Guides: schedule and publish on your social accounts',
      title: 'Guides to schedule your social media posts · Chapote CM',
      description: 'Step-by-step guides to schedule and publish your videos, Reels, Shorts, posts and podcast episodes on all your social accounts.',
      intro: 'Scheduling a video, a Reel, a Short, a post or a podcast episode: each guide starts from what the network really allows.',
    },
  },
  alternative: {
    fr: {
      root: '/alternatives', label: 'Alternatives', heading: 'Chapote CM face aux autres outils',
      title: 'Alternatives aux outils de programmation · Chapote CM',
      description: 'Tu utilises déjà un planificateur de réseaux sociaux ? Chapote CM comparé, outil par outil : ce qu’il fait pareil, mieux ou pas encore.',
      intro: 'Tu viens d’un autre outil ? Chaque page compare Chapote CM à un outil précis, sans enjoliver.',
    },
    en: {
      root: `${EN_PREFIX}/alternatives`, label: 'Alternatives', heading: 'Chapote CM compared with other tools',
      title: 'Alternatives to social media schedulers · Chapote CM',
      description: 'Already using a social media scheduler? Chapote CM compared tool by tool: what it does the same, better, or not yet.',
      intro: 'Coming from another tool? Each page compares Chapote CM with one specific tool, without embellishing.',
    },
  },
}

export const GUIDES: readonly Guide[] = [
  {
    kind: 'guide', slug: 'programmer-video-tiktok', updated: UPDATED,
    title: 'Programmer une vidéo TikTok à l’avance, sur PC · Chapote CM',
    description: 'Programmer une vidéo TikTok sur ordinateur (15 min à 10 jours) ou avec Chapote CM : ce que chacun permet et les limites actuelles.',
    related: ['publier-video-tiktok-reels-shorts', 'programmer-reel-instagram', 'programmer-short-youtube'],
    en: {
      slug: 'schedule-tiktok-videos',
      title: 'How to Schedule TikTok Videos on Desktop · Chapote CM',
      description: 'How to schedule TikTok videos: TikTok’s built-in scheduler (15 min to 10 days, desktop), what Chapote CM adds, and its current limits.',
    },
  },
  {
    kind: 'guide', slug: 'publier-video-tiktok-reels-shorts', updated: UPDATED,
    title: 'Publier la même vidéo sur TikTok, Reels et Shorts',
    description: 'Même vidéo sur TikTok, Reels et Shorts : format 9:16, durées par réseau, filigrane, légendes et hashtags, puis publication en une fois avec Chapote CM.',
    related: ['programmer-video-tiktok', 'programmer-reel-instagram', 'programmer-short-youtube'],
    en: {
      slug: 'cross-post-tiktok-reels-shorts',
      title: 'Cross-Post One Video to TikTok, Reels and Shorts',
      description: 'Cross-post one video to TikTok, Reels and Shorts: 9:16 format, length limits, watermarks, captions and hashtags, then post it once with Chapote CM.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-short-youtube', updated: UPDATED,
    title: 'Programmer un Short YouTube gratuitement · Chapote CM',
    description: 'Programmer un Short YouTube ou une vidéo longue : YouTube Studio pas à pas, puis plusieurs chaînes et réseaux en une fois avec Chapote CM, gratuit.',
    related: ['publier-video-tiktok-reels-shorts', 'programmer-video-tiktok', 'programmer-reel-instagram'],
    en: {
      slug: 'schedule-youtube-shorts',
      title: 'How to Schedule YouTube Shorts for Free · Chapote CM',
      description: 'Schedule YouTube Shorts and long videos for free: YouTube Studio step by step, length limits, then several channels and platforms at once with Chapote CM.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-reel-instagram', updated: UPDATED,
    title: 'Programmer un Reel Instagram gratuitement · Chapote CM',
    description: 'Programme un Reel Instagram dans l’app (30 jours, compte public), avec Meta Business Suite ou Chapote CM. Étapes, limites, stories.',
    related: ['publier-video-tiktok-reels-shorts', 'programmer-post-threads', 'programmer-video-tiktok'],
    en: {
      slug: 'schedule-instagram-reels',
      title: 'How to Schedule Instagram Reels for Free · Chapote CM',
      description: 'Schedule Instagram Reels in the app (public accounts, 30 days ahead), in Meta Business Suite or with Chapote CM. Steps, limits, Stories.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-post-threads', updated: UPDATED,
    title: 'Programmer un post Threads gratuitement · Chapote CM',
    description: 'Programme un post Threads dans l’app ou avec un outil gratuit : étapes, sondages, fils, textes longs, et ce que Chapote CM fait ou pas.',
    related: ['programmer-reel-instagram', 'programmer-post-linkedin', 'publier-reseaux-sociaux-depuis-une-ia'],
    en: {
      slug: 'schedule-threads-posts',
      title: 'How to Schedule Threads Posts for Free · Chapote CM',
      description: 'Schedule Threads posts in the app or with a free tool: steps, polls, multi-post threads, long text, and what Chapote CM does and doesn’t do.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-post-linkedin', updated: UPDATED,
    title: 'Programmer un post LinkedIn gratuitement · Chapote CM',
    description: 'Programme un post LinkedIn sur ton profil personnel : outil intégré (jusqu’à 3 mois), ou Chapote CM (6 mois, PDF, vidéo), sans statistiques.',
    related: ['programmer-post-threads', 'publier-reseaux-sociaux-depuis-une-ia', 'programmer-episode-podcast'],
    en: {
      slug: 'schedule-linkedin-posts',
      title: 'How to Schedule LinkedIn Posts for Free · Chapote CM',
      description: 'Schedule LinkedIn posts on your personal profile: the built-in scheduler (up to 3 months) or Chapote CM (6 months, PDF, video), no analytics yet.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-episode-podcast', updated: UPDATED,
    title: 'Programmer un épisode de podcast · Chapote CM',
    description: 'Programme tes épisodes de podcast avec un flux RSS gratuit, puis inscris-le une fois sur Spotify et Apple Podcasts. Étapes et limites.',
    related: ['programmer-short-youtube', 'programmer-post-linkedin', 'publier-reseaux-sociaux-depuis-une-ia'],
    en: {
      slug: 'schedule-podcast-episodes',
      title: 'Schedule Podcast Episodes with a Free RSS Feed · Chapote CM',
      description: 'Schedule podcast episodes with free RSS hosting, then submit your feed once to Spotify and Apple Podcasts. Steps, requirements and limits.',
    },
  },
  {
    kind: 'guide', slug: 'publier-reseaux-sociaux-depuis-une-ia', updated: UPDATED,
    title: 'Publier sur les réseaux avec ChatGPT ou Claude · Chapote CM',
    description: 'Programme tes posts depuis ChatGPT, Claude ou Mistral grâce au connecteur MCP de Chapote CM : demandes concrètes, sécurité, branchement.',
    related: ['programmer-post-threads', 'programmer-post-linkedin', 'publier-video-tiktok-reels-shorts'],
    en: {
      slug: 'post-to-social-media-with-ai',
      title: 'Post to Social Media with ChatGPT & Claude · Chapote CM',
      description: 'Use a social media MCP server to schedule posts from ChatGPT, Claude or Mistral: real requests, tools, OAuth security and setup.',
    },
  },
  {
    kind: 'alternative', slug: 'metricool', updated: UPDATED,
    title: 'Alternative gratuite à Metricool : comparatif · Chapote CM',
    description: 'Metricool gratuit : 1 marque, 20 posts/mois. Chapote CM, gratuit en bêta, hébergé en France : comparatif sourcé, et quand rester sur Metricool.',
    related: ['buffer', 'publier-video-tiktok-reels-shorts'],
    en: {
      slug: 'metricool',
      title: 'Free Metricool alternative: honest comparison · Chapote CM',
      description: 'Metricool’s free plan: 1 brand, 20 posts/month. Chapote CM is free in beta and hosted in the EU. A sourced comparison, and when to stay.',
    },
  },
  {
    kind: 'alternative', slug: 'buffer', updated: UPDATED,
    title: 'Alternative française à Buffer : comparatif · Chapote CM',
    description: 'Buffer gratuit : 3 canaux, 10 posts par canal. Chapote CM, outil français gratuit en bêta, hébergé en France : comparatif sourcé et limites.',
    related: ['metricool', 'publier-video-tiktok-reels-shorts'],
    en: {
      slug: 'buffer',
      title: 'Free Buffer alternative: honest comparison · Chapote CM',
      description: 'Buffer’s free plan: 3 channels, 10 posts each. Chapote CM is free in beta, priced per workspace not per channel. A sourced comparison.',
    },
  },
]

/** Une page servie : un guide dans une langue. */
export interface GuidePage {
  guide: Guide
  lang: Lang
  slug: string
  title: string
  description: string
  updated: string
  path: string
  /** Adresse de l'autre langue, si elle est servie. */
  other: string | null
}

export const sectionPath = (kind: GuideKind, lang: Lang): string => GUIDE_SECTIONS[kind][lang].root

/** Motifs des routes (react-router) de chaque type et langue. */
export const guideRoute = (kind: GuideKind, lang: Lang): string => `${sectionPath(kind, lang)}/:slug`

/** Fichier du texte, relatif au dossier articles/. */
export function guideFile(g: Guide, lang: Lang): string {
  const base = g.kind === 'guide' ? g.slug : `alternative-${g.slug}`
  return lang === 'en' ? `${base}.en.md` : `${base}.md`
}

function textOf(g: Guide, lang: Lang): (GuideText & { updated: string }) | null {
  if (lang === 'fr') return g
  return g.en ? { ...g.en, updated: g.en.updated ?? g.updated } : null
}

/** Pages servies : celles du registre dont le fichier existe (`has` reçoit le nom du fichier), dans l'ordre du
 *  registre, français puis anglais. */
export function guidePages(has: (file: string) => boolean, guides: readonly Guide[] = GUIDES): GuidePage[] {
  const served = (g: Guide, lang: Lang) => !!textOf(g, lang) && has(guideFile(g, lang))
  const pathOf = (g: Guide, lang: Lang) => `${sectionPath(g.kind, lang)}/${textOf(g, lang)?.slug}`
  return (['fr', 'en'] as const).flatMap(lang => guides.filter(g => served(g, lang)).map(g => {
    const x = textOf(g, lang) as GuideText & { updated: string }
    const otherLang: Lang = lang === 'fr' ? 'en' : 'fr'
    return {
      guide: g, lang, slug: x.slug, title: x.title, description: x.description, updated: x.updated,
      path: pathOf(g, lang), other: served(g, otherLang) ? pathOf(g, otherLang) : null,
    }
  }))
}

export function pageBySlug(pages: readonly GuidePage[], kind: GuideKind, lang: Lang, slug: string | undefined): GuidePage | null {
  return pages.find(p => p.guide.kind === kind && p.lang === lang && p.slug === slug) ?? null
}

/** Pages « À lire aussi » d'une page : les liées servies dans la même langue. */
export function relatedPages(pages: readonly GuidePage[], page: GuidePage): GuidePage[] {
  return page.guide.related.flatMap(slug => pages.find(p => p.lang === page.lang && p.guide.slug === slug) ?? [])
}

/** Index d'un type dans une langue : servi s'il a au moins une page ; `updated` = la plus récente. */
export function sectionIndex(pages: readonly GuidePage[], kind: GuideKind, lang: Lang) {
  const list = pages.filter(p => p.guide.kind === kind && p.lang === lang)
  return { path: sectionPath(kind, lang), pages: list, updated: list.map(p => p.updated).sort().at(-1) ?? null }
}

/** Index servis : chaque type dans chaque langue qui a au moins une page, avec ses liens hreflang quand l'index de
 *  l'autre langue est servi aussi. */
export function servedIndexes(pages: readonly GuidePage[]) {
  const all = GUIDE_KINDS.flatMap(kind => (['fr', 'en'] as const).map(lang => ({ kind, lang, ...sectionIndex(pages, kind, lang) })))
  const served = all.filter(x => x.pages.length > 0)
  return served.map(x => {
    const both = served.filter(y => y.kind === x.kind).length === 2
    return { ...x, alternates: both ? hreflangLinks(sectionPath(x.kind, 'fr'), sectionPath(x.kind, 'en')) : [] }
  })
}

/** Adresse sous /guides ou /alternatives, en français ou en anglais : page publique qui pose son propre titre. */
export function isGuidePath(pathname: string): boolean {
  return GUIDE_KINDS.some(k => (['fr', 'en'] as const).some(l => {
    const root = sectionPath(k, l)
    return pathname === root || pathname.startsWith(`${root}/`)
  }))
}

/** Titre H1 du texte (première ligne « # … »). */
export function guideHeadline(md: string): string | null {
  const m = /^# (.+)$/m.exec(md)
  return m ? plainText(m[1]) : null
}

/** Texte lu à l'écran d'un morceau de Markdown : liens, emphase et code sans leur balisage, espaces réduits. */
export function plainText(md: string): string {
  return md
    .replaceAll(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replaceAll(/\*\*|__|\*|`/g, '')
    .replaceAll(/(^|[^\p{L}\p{N}])_([^_]+)_(?![\p{L}\p{N}])/gu, '$1$2')
    .replaceAll(/\s+/g, ' ')
    .trim()
}

/** Ancres reconnues de la section des questions fréquentes. */
const FAQ_IDS = new Set(['questions-frequentes', 'foire-aux-questions', 'faq', 'frequently-asked-questions'])

/** Questions fréquentes du texte (section H2 « Questions fréquentes », une question par H3, la réponse dessous), en
 *  texte lu : ce que le JSON-LD FAQPage déclare, mot pour mot. */
export function guideFaq(md: string): [string, string][] {
  const lines = md.split('\n')
  const start = lines.findIndex(l => l.startsWith('## ') && FAQ_IDS.has(headingId(l.slice(3))))
  if (start < 0) return []
  const out: [string, string][] = []
  let question: string | null = null
  let answer: string[] = []
  const flush = () => {
    const text = plainText(answer.join('\n'))
    if (question && text) out.push([question, text])
  }
  for (const line of lines.slice(start + 1)) {
    if (/^#{1,2} /.test(line)) break
    if (line.startsWith('### ')) {
      flush()
      question = plainText(line.slice(4))
      answer = []
    } else if (question) {
      answer.push(line.replace(/^\s*(?:[-*+]|\d+\.)\s+/, '').replace(/^#{4,6}\s+/, ''))
    }
  }
  flush()
  return out
}

export const ORGANIZATION_ID = 'https://chapote.fr/#organization'

/** Données structurées d'une page : Article, fil d'Ariane et, si le texte en a, FAQPage. `crumbs` : noms affichés du
 *  fil (accueil, index), dans la langue de la page. */
export function guideJsonLd(site: string, page: GuidePage, md: string, crumbs: { home: string; section: string }) {
  const url = `${site}${page.path}`
  const faq = guideFaq(md)
  const headline = guideHeadline(md) ?? page.title
  return {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'Organization', '@id': ORGANIZATION_ID, name: 'Chapote', url: 'https://chapote.fr/', logo: 'https://chapote.fr/brand/logo-horizontal.svg' },
      {
        '@type': 'Article', '@id': `${url}#article`, headline, description: page.description,
        datePublished: page.updated, dateModified: page.updated, inLanguage: LD_LANGUAGE[page.lang],
        author: { '@id': ORGANIZATION_ID }, publisher: { '@id': ORGANIZATION_ID }, mainEntityOfPage: url, image: `${site}/og.jpg`,
      },
      breadcrumbLd(site, [[crumbs.home, homePath(page.lang)], [crumbs.section, sectionPath(page.guide.kind, page.lang)], [headline, page.path]]),
      ...(faq.length ? [{
        '@type': 'FAQPage', '@id': `${url}#faq`, inLanguage: LD_LANGUAGE[page.lang],
        mainEntity: faq.map(([name, text]) => ({ '@type': 'Question', name, acceptedAnswer: { '@type': 'Answer', text } })),
      }] : []),
    ],
  }
}

/** Données structurées d'une page d'index : fil d'Ariane. */
export function sectionJsonLd(site: string, kind: GuideKind, lang: Lang, home: string) {
  const s = GUIDE_SECTIONS[kind][lang]
  return { '@context': 'https://schema.org', '@graph': [breadcrumbLd(site, [[home, homePath(lang)], [s.label, s.root]])] }
}

/** Accueil de la langue de la page, premier élément du fil d'Ariane. */
const homePath = (lang: Lang): string => (lang === 'en' ? EN_PREFIX : '/')

function breadcrumbLd(site: string, items: [string, string][]) {
  return {
    '@type': 'BreadcrumbList',
    itemListElement: items.map(([name, path], i) => ({ '@type': 'ListItem', position: i + 1, name, item: `${site}${path === '/' ? '/' : path}` })),
  }
}

/** Liens hreflang d'une page (vide sans version dans l'autre langue). */
export function pageAlternates(page: GuidePage): { hreflang: string; path: string }[] {
  if (!page.other) return []
  return page.lang === 'fr' ? hreflangLinks(page.path, page.other) : hreflangLinks(page.other, page.path)
}
