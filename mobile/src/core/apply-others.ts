// FICHIER COPIÉ depuis shared/cm-core/apply-others.ts : ne le modifiez pas ici (node shared/sync.mjs).
// « Appliquer aussi aux autres plateformes » d'une modification de cible (PATCH /api/cm/targets/{id} avec `others`) :
// cibles du même post proposées, et résumé de ce que l'API a reporté. L'API traduit elle-même le texte, le titre,
// l'instant de la miniature et l'heure dans le champ de chaque plateforme (api/src/routers/cm.py `_other_edits`).
import { listNames, type Translate } from './planning-actions.ts'
import { PLATFORM_IDS, isPlatform, platformDef } from './platforms.ts'

/** Statuts qu'accepte PATCH /targets/{id} (api/src/routers/cm.py `_editable_status`). */
export const EDITABLE_STATUSES: readonly string[] = ['DRAFT', 'SCHEDULED', 'PAUSED']
/** Plateformes dont une publication en ligne se modifie encore (`editable_online` des adaptateurs de l'API). */
export const EDITABLE_ONLINE: readonly string[] = ['youtube']

export const GONE = 'Déjà partie : elle ne se modifie plus.'

export interface OtherTargetLike { id: number; platform: string; account_name?: string | null; status: string }
export interface OtherChoice { id: number; platform: string; name: string; reason: string | null }

/** Les autres cibles du post de `sourceId`, annulées exclues, dans l'ordre des plateformes ; `reason` : pourquoi
 *  l'une ne peut pas recevoir la modification (non traduit). */
export function otherChoices(sourceId: number, targets: readonly OtherTargetLike[]): OtherChoice[] {
  const others = targets.filter(x => x.id !== sourceId && x.status !== 'CANCELLED')
  const twice = (p: string) => others.filter(x => x.platform === p).length > 1
  return [...others]
    .sort((a, b) => rank(a.platform) - rank(b.platform))
    .map(x => {
      const label = isPlatform(x.platform) ? platformDef(x.platform).label : x.platform
      return { id: x.id, platform: x.platform, name: twice(x.platform) && x.account_name ? `${label} (${x.account_name})` : label,
        reason: editable(x) ? null : GONE }
    })
}

const editable = (x: OtherTargetLike) =>
  EDITABLE_STATUSES.includes(x.status) || (x.status === 'PUBLISHED' && EDITABLE_ONLINE.includes(x.platform))
const rank = (p: string) => { const i = PLATFORM_IDS.indexOf(p as never); return i < 0 ? PLATFORM_IDS.length : i }

/** Cibles cochées au départ quand la case est ouverte : toutes celles qui peuvent recevoir la modification. */
export const initialPicked = (choices: readonly OtherChoice[]): number[] => choices.filter(c => !c.reason).map(c => c.id)

/** Ligne de `others` dans la réponse de PATCH /targets/{id}. */
export interface AppliedOther { id: number; platform: string; applied: boolean; note: string | null }

/** Résumé montré après l'enregistrement : plateformes qui ont reçu la modification, puis une ligne par remarque de
 *  l'API (cible laissée, heure gardée). */
export function appliedSummary(report: readonly AppliedOther[], choices: readonly OtherChoice[], t: Translate): string[] {
  const name = (id: number, platform: string) => choices.find(c => c.id === id)?.name ?? platform
  const applied = report.filter(r => r.applied).map(r => name(r.id, r.platform))
  const lines = applied.length ? [t('Modification reportée sur {platforms}.', { platforms: listNames(applied, t) })] : []
  for (const r of report) if (r.note) lines.push(t('{platform} : {note}', { platform: name(r.id, r.platform), note: t(r.note) }))
  return lines
}

/** Textes passés à t() (tests de traduction des projets), avec les remarques de l'API. */
export const APPLY_OTHERS_TEXTS: readonly string[] = [
  GONE, 'Modification reportée sur {platforms}.', '{platform} : {note}', 'Appliquer aussi aux autres plateformes',
  'Le texte, le titre, l’heure et l’image de la miniature modifiés ici ; le texte commun de la publication suit.',
  'Cette publication est déjà partie : elle ne peut plus être modifiée.', 'Rien à reporter sur cette plateforme.',
  "Déjà publiée : l'heure ne change pas.",
]
