// En-tête des pages publiques pré-rendues (scripts/prerender.mjs) : titre et description des pages qui ne viennent pas
// d'un registre, texte de l'image d'aperçu, données structurées de l'accueil. Clés françaises : la version anglaise
// passe par t() (i18n/en/vitrine.ts et les dictionnaires des pages, qui posent le même titre dans l'onglet).
import type { Lang } from './i18n/index.ts'
import { EN_PAGES } from './public-pages.ts'

export const SITE = 'https://cm.chapote.fr'

export const PAGE_HEADS: Record<string, { title: string; description: string }> = {
  '/': {
    // Même titre que l'onglet ouvert par Accueil.tsx : le résultat de recherche annonce la page qu'on trouve.
    title: 'Chapote CM · Programme ton contenu sur tous tes réseaux',
    description: 'Programme tes contenus sur tous tes réseaux : YouTube, LinkedIn, podcast, TikTok en brouillon, Instagram, Threads et Facebook en bêta Meta. Gratuit en bêta.',
  },
  '/privacy': {
    title: 'Politique de confidentialité · Chapote CM',
    description: 'Données traitées par Chapote CM (cm.chapote.fr), conformément au RGPD : comptes YouTube, LinkedIn, TikTok, Instagram, Threads et Facebook, émissions de podcast, fichiers stockés en France (OVHcloud), Google Drive facultatif, durées de conservation et tes droits.',
  },
  '/terms': {
    title: 'Conditions d’utilisation · Chapote CM',
    description: 'Conditions d’utilisation de Chapote CM (cm.chapote.fr), l’outil de Chapote pour programmer et publier tes contenus : sur YouTube, LinkedIn et en podcast aujourd’hui, sur TikTok en brouillon ou en privé pendant son audit, sur Instagram, Threads et Facebook dès la validation de Meta.',
  },
  '/mentions-legales': {
    title: 'Mentions légales · Chapote CM',
    description: 'Mentions légales de Chapote CM (cm.chapote.fr) : éditeur Nathan Provost, contact, directeur de la publication et hébergement.',
  },
  '/politique-ia': {
    title: 'Politique IA · Chapote CM',
    description: 'Comment l’Assistant Chapote CM utilise l’intelligence artificielle : données envoyées, prestataire, conservation et vos choix.',
  },
  '/fonctionnalites': {
    title: 'Fonctionnalités de Chapote CM : TikTok, YouTube, Instagram, Threads et Facebook',
    description: 'Ce que Chapote CM sait publier, réseau par réseau : vidéos, images, stories, commentaires, statistiques. Ce qui est disponible aujourd’hui, ce qui arrive, et le comparatif daté avec 11 outils de programmation.',
  },
  '/vision': {
    title: 'Notre vision : les réseaux qui arrivent sur Chapote CM',
    description: 'Pinterest, X, Snapchat, Telegram, Discord, Bluesky… Les réseaux que Chapote CM veut ajouter, dans notre ordre de priorité, sans date promise.',
  },
  '/connecteur-mcp': {
    title: 'Connecteur MCP de Chapote CM : votre assistant IA branché sur vos réseaux',
    description: 'Branchez Claude, ChatGPT, Perplexity, Mistral, VS Code, Cursor ou Claude Code sur votre compte Chapote CM : planning, statistiques, commentaires. Comment le connecter, la liste complète des actions et la sécurité (OAuth, révocation).',
  },
  '/types-de-publication': {
    title: 'Types de publication de Chapote CM : formats, durées et tailles par réseau',
    description: 'Types de publication et leurs règles sur TikTok, YouTube, Instagram, Threads, Facebook, LinkedIn et en podcast : formats, durées, tailles, nombre d’éléments.',
  },
  '/avis': {
    title: 'Donner mon avis · Chapote CM',
    description: 'Écris à Nathan, le créateur de Chapote CM : tes retours sur la planification de tes contenus sur YouTube, Instagram, Threads, Facebook, LinkedIn, TikTok et en podcast.',
  },
}

/** Texte de l'image d'aperçu des liens (public/og.jpg). */
export const OG_IMAGE_ALT = 'Chapote CM : « Tu postes encore ton contenu à la main sur chaque réseau ? » À côté, un téléphone et ses notifications, une corvée par réseau : YouTube, Podcast, Instagram et TikTok.'

export const HOME_CATEGORY = 'Planificateur de réseaux sociaux'

// États des réseaux recopiés de la vue bêta de src/landing/plateformes-logic.ts : à changer avec elle, sinon les
// moteurs lisent une promesse que la page ne fait plus.
export const HOME_FEATURES: readonly string[] = [
  'Planification et publication sur YouTube (vidéos et Shorts), LinkedIn (profil personnel, sans statistiques pour l’instant) et en podcast (flux RSS hébergé par Chapote) ; sur Instagram, Threads et Facebook pendant la bêta, pour les comptes ajoutés comme testeurs de l’app Meta de Chapote, l’ouverture à tous attendant la validation de Meta',
  'TikTok : la vidéo arrive dans l’app TikTok, en brouillon ou publiée en privé, et tu valides la publication',
  'Plusieurs comptes par réseau, un fichier envoyé une seule fois',
  'Types de publication : vidéo, image, texte, carrousel, story, son, sondage, texte long, fil de posts et document, selon ce que chaque réseau accepte',
  'Planning de la semaine avec le statut de chaque publication sur chaque réseau',
  'Statistiques réunies (vues, abonnés, engagement) : YouTube, Instagram, Threads, Facebook (bêta Meta) et écoutes du podcast',
  'Commentaires de YouTube, Instagram, Threads et Facebook (bêta Meta) réunis dans une seule liste, avec réponse et étiquettes',
  'Brouillons : rien ne part tant que tu ne les as pas programmés',
  'Stockage des fichiers inclus, hébergé en France (OVHcloud)',
  'Groupes de comptes et partage en équipe (Admin, Peut publier, Lecture seule)',
  'Connecteur MCP pour brancher un assistant IA (Claude, ChatGPT, Mistral…) sur son compte',
  'Quatre apps sous un seul compte : Content Manager et Community Manager incluses, Clip Maker sur invitation, Chain Maker réservée à l’équipe Chapote',
  'Connexion officielle à chaque réseau, sans mot de passe confié',
]

/** Données structurées de l'accueil dans une langue (Google, moteurs IA). `tr` : traduction des textes français,
 *  `faq` : questions et réponses affichées par la page, dans sa langue. Rien d'inventé : pas d'avis ni de note
 *  (aggregateRating) tant qu'il n'y en a pas de réels. Comptes officiels et fiches d'annuaires : "sameAs". */
export function homeJsonLd(site: string, lang: Lang, tr: (fr: string) => string, faq: readonly (readonly [string, string])[]) {
  const home = lang === 'en' ? `${site}${EN_PAGES.home}` : `${site}/`
  const id = (hash: string) => (lang === 'en' ? `${home}${hash}` : `${site}/${hash}`)
  const org = 'https://chapote.fr/#organization'
  return {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'WebSite', '@id': id('#website'), url: home, name: 'Chapote CM', alternateName: 'Chapote Content Manager', inLanguage: lang === 'en' ? 'en' : 'fr-FR', publisher: { '@id': org } },
      { '@type': 'Organization', '@id': org, name: 'Chapote', url: 'https://chapote.fr/', logo: 'https://chapote.fr/brand/logo-horizontal.svg', email: 'contact@chapote.fr',
        sameAs: ['https://www.linkedin.com/company/chapote'] },
      {
        '@type': 'SoftwareApplication', '@id': `${site}/#software`, name: 'Chapote CM', alternateName: ['Chapote Content Manager', 'Chapote Community Manager'],
        url: home, applicationCategory: 'BusinessApplication', applicationSubCategory: tr(HOME_CATEGORY), operatingSystem: 'Web', inLanguage: ['fr-FR', 'en'],
        publisher: { '@id': org },
        description: tr(PAGE_HEADS['/'].description),
        featureList: HOME_FEATURES.map(tr),
        image: `${site}/logo-800.png`,
        sameAs: [
          'https://www.youtube.com/@chapotecm',
          'https://www.instagram.com/chapote.cm/',
          'https://www.tiktok.com/@chapote.cm',
          'https://x.com/chapotecm',
          'https://www.g2.com/products/chapote-cm/reviews',
        ],
        offers: { '@type': 'Offer', price: '0', priceCurrency: 'EUR', availability: 'https://schema.org/InStock' },
      },
      {
        '@type': 'FAQPage', '@id': id('#faq'), ...(lang === 'en' ? { inLanguage: 'en' } : {}),
        mainEntity: faq.map(([name, text]) => ({ '@type': 'Question', name, acceptedAnswer: { '@type': 'Answer', text } })),
      },
    ],
  }
}
