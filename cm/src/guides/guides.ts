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
    title: 'Programmer une vidéo TikTok : le guide pas à pas',
    description: 'Comment programmer une vidéo TikTok à l’heure de ton choix depuis ton ordinateur ou ton téléphone : ce que TikTok permet et ce qu’il bloque.',
    related: ['publier-video-tiktok-reels-shorts', 'programmer-reel-instagram', 'programmer-short-youtube'],
    en: {
      slug: 'schedule-tiktok-videos',
      title: 'How to schedule a TikTok video: step-by-step guide',
      description: 'How to schedule a TikTok video at the time you choose from your computer or phone: what TikTok allows and what it blocks.',
    },
  },
  {
    kind: 'guide', slug: 'publier-video-tiktok-reels-shorts', updated: UPDATED,
    title: 'Publier une vidéo sur TikTok, Reels et Shorts en une fois',
    description: 'Envoie une seule fois ta vidéo verticale et publie-la sur TikTok, Instagram Reels et YouTube Shorts, avec une légende adaptée à chaque réseau.',
    related: ['programmer-video-tiktok', 'programmer-reel-instagram', 'programmer-short-youtube'],
    en: {
      slug: 'cross-post-tiktok-reels-shorts',
      title: 'Post one video to TikTok, Reels and Shorts at once',
      description: 'Upload your vertical video once and publish it to TikTok, Instagram Reels and YouTube Shorts, with a caption tailored to each network.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-short-youtube', updated: UPDATED,
    title: 'Programmer un Short YouTube : le guide complet',
    description: 'Programme tes Shorts YouTube à l’avance : format, durée, titre, visibilité et heure de publication, depuis YouTube Studio ou Chapote CM.',
    related: ['publier-video-tiktok-reels-shorts', 'programmer-video-tiktok', 'programmer-reel-instagram'],
    en: {
      slug: 'schedule-youtube-shorts',
      title: 'How to schedule YouTube Shorts: the complete guide',
      description: 'Schedule your YouTube Shorts in advance: format, length, title, visibility and publishing time, from YouTube Studio or Chapote CM.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-reel-instagram', updated: UPDATED,
    title: 'Programmer un Reel Instagram : le guide pas à pas',
    description: 'Programme tes Reels Instagram à l’heure de ton choix : compte professionnel, format, couverture, légende et ce que l’API de Meta permet.',
    related: ['publier-video-tiktok-reels-shorts', 'programmer-post-threads', 'programmer-video-tiktok'],
    en: {
      slug: 'schedule-instagram-reels',
      title: 'How to schedule Instagram Reels: step-by-step guide',
      description: 'Schedule your Instagram Reels at the time you choose: professional account, format, cover, caption and what the Meta API allows.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-post-threads', updated: UPDATED,
    title: 'Programmer un post Threads : le guide pas à pas',
    description: 'Programme tes posts Threads à l’avance : texte, images, vidéos, carrousels, sondages et fils, avec les limites de l’API de Threads.',
    related: ['programmer-reel-instagram', 'programmer-post-linkedin', 'publier-reseaux-sociaux-depuis-une-ia'],
    en: {
      slug: 'schedule-threads-posts',
      title: 'How to schedule Threads posts: step-by-step guide',
      description: 'Schedule your Threads posts in advance: text, images, videos, carousels, polls and threads, within the limits of the Threads API.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-post-linkedin', updated: UPDATED,
    title: 'Programmer un post LinkedIn : le guide pas à pas',
    description: 'Programme tes posts LinkedIn sur ton profil personnel : texte, image, vidéo ou document, à l’heure de publication qui te convient.',
    related: ['programmer-post-threads', 'publier-reseaux-sociaux-depuis-une-ia', 'programmer-episode-podcast'],
    en: {
      slug: 'schedule-linkedin-posts',
      title: 'How to schedule LinkedIn posts: step-by-step guide',
      description: 'Schedule your LinkedIn posts on your personal profile: text, image, video or document, at the publishing time that suits you.',
    },
  },
  {
    kind: 'guide', slug: 'programmer-episode-podcast', updated: UPDATED,
    title: 'Programmer un épisode de podcast : le guide pas à pas',
    description: 'Programme la sortie de tes épisodes : flux RSS hébergé, Spotify, Apple Podcasts et Deezer, et une vidéo qui devient un épisode.',
    related: ['programmer-short-youtube', 'programmer-post-linkedin', 'publier-reseaux-sociaux-depuis-une-ia'],
    en: {
      slug: 'schedule-podcast-episodes',
      title: 'How to schedule podcast episodes: step-by-step guide',
      description: 'Schedule your episode releases: hosted RSS feed, Spotify, Apple Podcasts and Deezer, and a video that becomes an episode.',
    },
  },
  {
    kind: 'guide', slug: 'publier-reseaux-sociaux-depuis-une-ia', updated: UPDATED,
    title: 'Publier sur les réseaux sociaux depuis une IA (MCP)',
    description: 'Branche Claude, ChatGPT ou Mistral sur tes réseaux avec le connecteur MCP de Chapote CM : planning, publications et statistiques depuis ton assistant.',
    related: ['programmer-post-threads', 'programmer-post-linkedin', 'publier-video-tiktok-reels-shorts'],
    en: {
      slug: 'post-to-social-media-with-ai',
      title: 'Post to social media from an AI assistant (MCP)',
      description: 'Connect Claude, ChatGPT or Mistral to your social accounts with the Chapote CM MCP connector: planning, posts and stats from your assistant.',
    },
  },
  {
    kind: 'alternative', slug: 'metricool', updated: UPDATED,
    title: 'Alternative à Metricool : Chapote CM comparé',
    description: 'Tu cherches une alternative à Metricool ? Ce que Chapote CM fait pareil, mieux ou pas encore : réseaux, programmation, statistiques et prix.',
    related: ['buffer', 'publier-video-tiktok-reels-shorts'],
    en: {
      slug: 'metricool',
      title: 'Metricool alternative: Chapote CM compared',
      description: 'Looking for a Metricool alternative? What Chapote CM does the same, better or not yet: networks, scheduling, analytics and pricing.',
    },
  },
  {
    kind: 'alternative', slug: 'buffer', updated: UPDATED,
    title: 'Alternative à Buffer : Chapote CM comparé',
    description: 'Tu cherches une alternative à Buffer ? Ce que Chapote CM fait pareil, mieux ou pas encore : réseaux, programmation, statistiques et prix.',
    related: ['metricool', 'publier-video-tiktok-reels-shorts'],
    en: {
      slug: 'buffer',
      title: 'Buffer alternative: Chapote CM compared',
      description: 'Looking for a Buffer alternative? What Chapote CM does the same, better or not yet: networks, scheduling, analytics and pricing.',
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
  return {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'Organization', '@id': ORGANIZATION_ID, name: 'Chapote', url: 'https://chapote.fr/', logo: 'https://chapote.fr/brand/logo-horizontal.svg' },
      {
        '@type': 'Article', '@id': `${url}#article`, headline: guideHeadline(md) ?? page.title, description: page.description,
        datePublished: page.updated, dateModified: page.updated, inLanguage: LD_LANGUAGE[page.lang],
        author: { '@id': ORGANIZATION_ID }, publisher: { '@id': ORGANIZATION_ID }, mainEntityOfPage: url, image: `${site}/og.jpg`,
      },
      breadcrumbLd(site, [[crumbs.home, '/'], [crumbs.section, sectionPath(page.guide.kind, page.lang)], [page.title, page.path]]),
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
  return { '@context': 'https://schema.org', '@graph': [breadcrumbLd(site, [[home, '/'], [s.label, s.root]])] }
}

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
