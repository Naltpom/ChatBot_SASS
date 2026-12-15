// Pages de confidentialité par réseau (/legal/<réseau>-confidentialite) : registre lu par la page, le pré-rendu, le
// pied de page des pages légales et les tests. Le texte de chaque page est dans platforms/<réseau>.md (français) et
// platforms/<réseau>.en.md (anglais) ; titres et descriptions sont traduits dans i18n/en/legal-platforms.ts.
import { ACCES_META, AUDIT_TIKTOK, META } from '../core/apps/accueil/landing/features.ts'
import type { Platform } from '../core/socle/platforms.ts'
import { EN_PREFIX } from '../lang-path.ts'

/** Réseau qui a sa page : une plateforme du registre, ou Twitch (Clip Maker). */
export type LegalNetwork = Platform | 'twitch'

export interface PlatformLegalPage {
  network: LegalNetwork
  /** Dernier segment de l'adresse : /legal/<slug>. */
  slug: string
  /** Nom du réseau, jamais traduit. */
  label: string
  title: string
  description: string
}

export const LEGAL_ROOT = '/legal'
/** Motif de la route des pages de réseau (react-router). */
export const PLATFORM_LEGAL_ROUTE = `${LEGAL_ROOT}/:page`

/** Dans l'ordre du registre des plateformes, Twitch en dernier. */
export const PLATFORM_LEGAL: readonly PlatformLegalPage[] = [
  {
    network: 'tiktok', slug: 'tiktok-confidentialite', label: 'TikTok',
    title: 'Politique de confidentialité TikTok',
    description: 'Données TikTok traitées par Chapote CM : autorisations demandées, publication en brouillon ou en privé avant l’audit de TikTok, conservation, retrait de l’accès et suppression.',
  },
  {
    network: 'youtube', slug: 'youtube-confidentialite', label: 'YouTube',
    title: 'Politique de confidentialité YouTube',
    description: 'Données YouTube traitées par Chapote CM avec les services d’API de YouTube : autorisations Google demandées, usage limité, conservation, révocation et suppression.',
  },
  {
    network: 'instagram', slug: 'instagram-confidentialite', label: 'Instagram',
    title: 'Politique de confidentialité Instagram',
    description: 'Données Instagram traitées par Chapote CM avec l’application Meta « Chapote Publisher » : autorisations demandées, usage, conservation, retrait de l’accès et suppression.',
  },
  {
    network: 'threads', slug: 'threads-confidentialite', label: 'Threads',
    title: 'Politique de confidentialité Threads',
    description: 'Données Threads traitées par Chapote CM avec l’application Meta « Chapote Publisher » : autorisations demandées, usage, conservation, retrait de l’accès et suppression.',
  },
  {
    network: 'facebook', slug: 'facebook-confidentialite', label: 'Facebook',
    title: 'Politique de confidentialité Facebook',
    description: 'Données des Pages Facebook traitées par Chapote CM avec l’application Meta « Chapote Publisher » : autorisations demandées, usage, conservation, retrait de l’accès et suppression.',
  },
  {
    network: 'podcast', slug: 'podcast-confidentialite', label: 'Podcast',
    title: 'Politique de confidentialité Podcasts',
    description: 'Données des émissions de podcast hébergées par Chapote CM : flux RSS public, comptage des écoutes sans adresse IP conservée, conservation et suppression.',
  },
  {
    network: 'linkedin', slug: 'linkedin-confidentialite', label: 'LinkedIn',
    title: 'Politique de confidentialité LinkedIn',
    description: 'Données LinkedIn traitées par Chapote CM pour publier sur votre profil personnel : autorisations demandées, usage, conservation, retrait de l’accès et suppression.',
  },
  {
    network: 'twitch', slug: 'twitch-confidentialite', label: 'Twitch',
    title: 'Politique de confidentialité Twitch',
    description: 'Données Twitch traitées par Clip Maker (Chapote CM) : autorisation demandée, lecture des clips et des streams, copies, conservation, retrait de l’accès et suppression.',
  },
]

export const legalPath = (slug: string): string => `${LEGAL_ROOT}/${slug}`

/** Version anglaise des pages de réseau : /en/legal/<réseau>-privacy. */
const EN_LEGAL_ROOT = `${EN_PREFIX}${LEGAL_ROOT}`
export const PLATFORM_LEGAL_EN_ROUTE = `${EN_LEGAL_ROOT}/:page`
const enSlug = (network: LegalNetwork): string => `${network}-privacy`
export const legalEnPath = (network: LegalNetwork): string => `${EN_LEGAL_ROOT}/${enSlug(network)}`

/** Page d'un slug de l'adresse : slug français, ou slug anglais (`lang` = 'en', route /en/legal/…). */
export function platformLegalBySlug(slug: string | undefined, lang: 'fr' | 'en' = 'fr'): PlatformLegalPage | null {
  return PLATFORM_LEGAL.find(p => (lang === 'en' ? enSlug(p.network) : p.slug) === slug) ?? null
}

/** Vrai pour toute adresse sous /legal/, connue ou non : ces pages se lisent sans compte. */
export const isLegalPath = (pathname: string): boolean =>
  pathname.startsWith(`${LEGAL_ROOT}/`) || pathname.startsWith(`${EN_LEGAL_ROOT}/`)

/** Fichiers du texte, relatifs à ce dossier. */
export const legalFiles = (network: LegalNetwork): { fr: string; en: string } =>
  ({ fr: `platforms/${network}.md`, en: `platforms/${network}.en.md` })

/** État d'accès affiché en tête d'une page Meta (validation de l'application par Meta) ou de la page TikTok (audit de
 *  la publication directe) ; null ailleurs. */
export function accessNotice(
  network: LegalNetwork, access: typeof ACCES_META = ACCES_META, audit: typeof AUDIT_TIKTOK = AUDIT_TIKTOK,
): string | null {
  if (network === 'tiktok') {
    return audit === 'accepte'
      ? 'État de la publication : TikTok a validé l’audit de Chapote CM. Vos vidéos peuvent être publiées directement, avec la visibilité que vous choisissez au moment de publier.'
      : 'État de la publication : l’audit de Chapote CM par TikTok est en cours. D’ici là, vos vidéos arrivent en brouillon dans la boîte de réception de l’app TikTok, où vous les terminez, ou sont publiées en privé. Chapote CM ne peut garantir aucune date.'
  }
  if (!(META as readonly string[]).includes(network)) return null
  return access === 'avance'
    ? 'État de l’accès : Meta a validé l’application « Chapote Publisher ». Vous pouvez connecter votre compte depuis la page Comptes de Chapote CM.'
    : 'État de l’accès : la vérification de l’application « Chapote Publisher » par Meta est en cours. D’ici là, seuls les comptes qui ont un rôle sur l’application (équipe Chapote et testeurs invités) peuvent être connectés. Aucune date n’est annoncée.'
}

/** Ancre d'un titre (« 6. Retirer l'accès » → retirer-l-acces), pour toutes les pages légales. */
export function headingId(text: string): string {
  return text.normalize('NFD').replaceAll(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/^[0-9.\s]+/, '').replaceAll(/[^a-z0-9]+/g, '-').replaceAll(/^-|-$/g, '')
}

/** Texte coupé à la fin de la section `## …` dont l'ancre vaut `id` (ses sous-titres compris) : [jusqu'à la fin de
 *  la section, la suite]. null si aucun titre de niveau 2 n'a cette ancre. */
export function splitAfterSection(md: string, id: string): [string, string] | null {
  const lines = md.split('\n')
  const start = lines.findIndex(l => l.startsWith('## ') && headingId(l.slice(3)) === id)
  if (start < 0) return null
  const end = lines.findIndex((l, i) => i > start && /^#{1,2} /.test(l))
  return end < 0 ? [md, ''] : [lines.slice(0, end).join('\n'), lines.slice(end).join('\n')]
}
