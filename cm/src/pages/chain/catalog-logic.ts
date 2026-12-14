// Catalogue des automates (/admin/automates) : modèles rangés par métier, briques et état de chaque carte, pour la
// personne qui regarde.
import { blocksOf, type Catalog, type MissingReason, type Template } from '../../core/apps/chain/rules/chain.ts'
import type { Translate } from '../../core/socle/planning-actions.ts'
import { templateHref } from '../../apps/chain/rules/rules-logic.ts'

/** Métiers de l'API (`JOBS` de services/cm_bricks.py), dans l'ordre d'affichage. */
export const JOBS: readonly { key: string; label: string }[] = [
  { key: 'video_creator', label: 'Créateur vidéo' },
  { key: 'streamer', label: 'Streamer' },
  { key: 'podcaster', label: 'Podcasteur' },
  { key: 'community_manager', label: 'Community manager' },
  { key: 'social_media_manager', label: 'Social media manager' },
  { key: 'clipper', label: 'Clipper' },
  { key: 'agency', label: 'Agence' },
]

const REASON_TEXT: Record<MissingReason, string> = {
  cut: 'coupée pour vous',
  announced: 'prévue',
  absent: 'indisponible',
}
const TEXT = {
  available: 'Disponible',
  missing: 'Brique manquante : {key} ({reason})',
}

export interface JobSection { key: string; label: string; templates: Template[] }

/** Une section par métier, toujours les sept ; un modèle à plusieurs métiers est sous chacun. */
export function templatesByJob(catalog: Catalog): JobSection[] {
  return JOBS.map(job => ({ ...job, templates: catalog.templates.filter(tpl => tpl.jobs.includes(job.key)) }))
}

export interface TemplateView {
  /** Briques de la définition, une fois chacune : libellé si elle est ouverte à la personne, clé sinon. */
  bricks: string[]
  available: boolean
  /** « Disponible », ou une ligne par brique manquante avec sa raison. */
  states: string[]
  /** Lien « Pré-remplir », seulement pour un modèle disponible. */
  href: string | null
}

export function templateView(tpl: Template, catalog: Catalog, t: Translate): TemplateView {
  const labels = new Map(catalog.bricks.map(b => [b.key, b.label]))
  const keys = [...new Set(blocksOf(tpl.definition).map(b => b.key))]
  const available = tpl.missing.length === 0
  return {
    bricks: keys.map(k => labels.get(k) ?? k),
    available,
    states: available ? [t(TEXT.available)]
      : tpl.missing.map(m => t(TEXT.missing, { key: m.key, reason: t(REASON_TEXT[m.reason] ?? REASON_TEXT.absent) })),
    href: available ? templateHref(tpl.key) : null,
  }
}

/** Textes rendus par ce module (clés françaises), pour le test de traduction. */
export const CATALOG_TEXTS: readonly string[] = [
  ...JOBS.map(j => j.label), ...Object.values(REASON_TEXT), ...Object.values(TEXT),
]
