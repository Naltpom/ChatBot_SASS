// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/apply-others.ts : ne le modifiez pas ici (node shared/sync.mjs).
// « Appliquer aussi aux autres plateformes » d'une modification de cible (PATCH /api/cm/targets/{id} avec `others`) :
// cibles du même post proposées, et résumé de ce que l'API a reporté. L'API traduit elle-même le texte, le titre,
// l'instant de la miniature et l'heure dans le champ de chaque plateforme (api/src/cm/apps/content/targets/router.py `_other_edits`).
import { listNames, rank, type Translate } from '../../../socle/planning-actions.ts'
import { isPlatform, platformDef } from '../../../socle/platforms.ts'

export const GONE = 'Déjà partie : elle ne se modifie plus.'

/** `can_modify` : PATCH /targets/{id} accepté pour cette cible ; absent (API qui ne le donne pas) : cible non proposée. */
export interface OtherTargetLike { id: number; platform: string; account_name?: string | null; status: string; can_modify?: boolean }
export interface OtherChoice { id: number; platform: string; name: string; reason: string | null }

/** Les autres cibles du post de `sourceId`, annulées et sans `can_modify` exclues, dans l'ordre des plateformes ;
 *  `reason` : pourquoi l'une ne peut pas recevoir la modification (non traduit). */
export function otherChoices(sourceId: number, targets: readonly OtherTargetLike[]): OtherChoice[] {
  const others = targets.filter(x => x.id !== sourceId && x.status !== 'CANCELLED' && x.can_modify !== undefined)
  const count = new Map<string, number>()
  for (const x of others) count.set(x.platform, (count.get(x.platform) ?? 0) + 1)
  return others
    .sort((a, b) => rank(a.platform) - rank(b.platform))
    .map(x => {
      const label = isPlatform(x.platform) ? platformDef(x.platform).label : x.platform
      const name = (count.get(x.platform) ?? 0) > 1 && x.account_name ? `${label} (${x.account_name})` : label
      return { id: x.id, platform: x.platform, name, reason: x.can_modify ? null : GONE }
    })
}

/** Cibles cochées au départ quand la case est ouverte : toutes celles qui peuvent recevoir la modification. */
export const initialPicked = (choices: readonly OtherChoice[]): number[] => choices.filter(c => !c.reason).map(c => c.id)

/** `others` à envoyer : rien quand la case est décochée ou qu'aucune plateforme n'est cochée. */
export const othersToSend = (on: boolean, picked: readonly number[]): number[] | undefined => (on && picked.length ? [...picked] : undefined)

/** Ligne de `others` dans la réponse de PATCH /targets/{id}. */
export interface AppliedOther { id: number; platform: string; applied: boolean; note: string | null }

/** Résumé montré après l'enregistrement : plateformes qui ont reçu la modification, puis une ligne par remarque de
 *  l'API (cible laissée, heure gardée). */
export function appliedSummary(report: readonly AppliedOther[], choices: readonly OtherChoice[], t: Translate): string[] {
  const names = new Map(choices.map(c => [c.id, c.name]))
  const name = (r: AppliedOther) => names.get(r.id) ?? r.platform
  const applied = report.filter(r => r.applied).map(name)
  const lines = applied.length ? [t('Modification reportée sur {platforms}.', { platforms: listNames(applied, t) })] : []
  for (const r of report) if (r.note) lines.push(t('{platform} : {note}', { platform: name(r), note: t(r.note) }))
  return lines
}

/** Textes passés à t() par variable (tests de traduction des projets) : raison d'une cible laissée et remarques de
 *  l'API. */
export const APPLY_OTHERS_TEXTS: readonly string[] = [
  GONE, 'Cette publication est déjà partie : elle ne peut plus être modifiée.', 'Rien à reporter sur cette plateforme.',
  "Déjà publiée : l'heure ne change pas.",
]
