// Pages de confidentialité par réseau (/legal/<réseau>-confidentialite) : registre lu par la page, le pré-rendu, le
// pied de page des pages légales et les tests. Le texte de chaque page est dans platforms/<réseau>.md (français) et
// platforms/<réseau>.en.md (anglais) ; titres et descriptions sont traduits dans i18n/en/legal-plateformes.ts.
import { ACCES_META, META } from '../core/fonctionnalites.ts'
import type { Platform } from '../core/platforms.ts'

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
]

export const legalPath = (slug: string): string => `${LEGAL_ROOT}/${slug}`

export function platformLegalBySlug(slug: string | undefined): PlatformLegalPage | null {
  return PLATFORM_LEGAL.find(p => p.slug === slug) ?? null
}

/** Vrai pour toute adresse sous /legal/, connue ou non : ces pages se lisent sans compte. */
export const isLegalPath = (pathname: string): boolean => pathname.startsWith(`${LEGAL_ROOT}/`)

/** Fichiers du texte, relatifs à ce dossier. */
export const legalFiles = (network: LegalNetwork): { fr: string; en: string } =>
  ({ fr: `platforms/${network}.md`, en: `platforms/${network}.en.md` })

/** État d'accès affiché en tête d'une page Meta, selon la validation de l'application par Meta ; null ailleurs. */
export function accessNotice(network: LegalNetwork, access: typeof ACCES_META = ACCES_META): string | null {
  if (!(META as readonly string[]).includes(network)) return null
  return access === 'avance'
    ? 'État de l’accès : Meta a validé l’application « Chapote Publisher ». Vous pouvez connecter votre compte depuis la page Comptes de Chapote CM.'
    : 'État de l’accès : la vérification de l’application « Chapote Publisher » par Meta est en cours. D’ici là, seuls les comptes qui ont un rôle sur l’application (équipe Chapote et testeurs invités) peuvent être connectés. Aucune date n’est annoncée.'
}

/** Ancre d'un titre (« 6. Retirer l'accès » → retirer-l-acces), même règle que les pages /privacy et /terms. */
export function headingId(text: string): string {
  return text.normalize('NFD').replaceAll(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/^[0-9.\s]+/, '').replaceAll(/[^a-z0-9]+/g, '-').replaceAll(/^-|-$/g, '')
}
