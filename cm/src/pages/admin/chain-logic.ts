// Règles d'affichage de l'administration de Chain Maker (sans React, testées : chain-logic.test.ts). Libellés en
// français, traduits avec t() à l'affichage.
import type { AdminBrick, AdminPlan, PlanFields, PlanUsage } from '../../api/admin-chain'
import type { BrickEffect, BrickKind } from '../../core/apps/chain/rules/chain'

/** Libellé et phrase dans la langue de l'interface : anglais s'il existe, sinon français, sinon la clé. */
export const brickLabel = (b: Pick<AdminBrick, 'key' | 'label' | 'label_en'>, lang: string): string =>
  (lang === 'en' && b.label_en) || b.label || b.key
export const brickSummary = (b: Pick<AdminBrick, 'summary' | 'summary_en'>, lang: string): string =>
  (lang === 'en' && b.summary_en) || b.summary

export const KINDS: readonly BrickKind[] = ['trigger', 'condition', 'action']
export const KIND_LABEL: Record<BrickKind, string> = { trigger: 'Déclencheur', condition: 'Condition', action: 'Action' }
export const EFFECT_LABEL: Record<BrickEffect, string> = {
  none: 'Aucun effet', notify: 'Notification', write: 'Écriture dans cm', publish: 'Publication', external: 'Appel externe',
}
/** Effet inconnu de cette version du site : son identifiant. */
export const effectLabel = (effect: string): string => EFFECT_LABEL[effect as BrickEffect] ?? effect

/** Nom d'un fournisseur, à passer à t() ; un fournisseur sans libellé garde son identifiant. */
export const PROVIDER_LABEL: Record<string, string> = {
  content: 'Content : publications et vidéos',
  community: 'Community : commentaires et messages',
  account: 'Comptes : abonnés et connexion',
  storage: 'Stockage : Drive',
  library: 'Bibliothèque : nouvelles vidéos des dossiers',
  webhook: 'Webhooks : appels d’URL',
  chain: 'Chain : temps, conditions et outils',
  clip: 'Clip Maker : projets et clips',
}
export const providerLabel = (provider: string): string => PROVIDER_LABEL[provider] ?? provider

/** Fournisseurs présents, dans l'ordre de l'API. */
export const providersOf = (bricks: Pick<AdminBrick, 'provider'>[]): string[] => [...new Set(bricks.map(b => b.provider))]

/** Briques groupées par fournisseur, dans l'ordre de l'API. */
export function brickGroups<B extends Pick<AdminBrick, 'provider'>>(bricks: B[]): { provider: string; items: B[] }[] {
  const out: { provider: string; items: B[] }[] = []
  for (const b of bricks) {
    const found = out.find(g => g.provider === b.provider)
    if (found) found.items.push(b)
    else out.push({ provider: b.provider, items: [b] })
  }
  return out
}

const fold = (s: string) => s.normalize('NFD').replaceAll(/\p{Diacritic}/gu, '').toLowerCase()

export interface BrickFilter { kind: BrickKind | 'all'; provider: string; q: string }
export const NO_FILTER: BrickFilter = { kind: 'all', provider: 'all', q: '' }

/** Type, fournisseur, puis recherche sans casse ni accents dans la clé, les libellés, les phrases et le fournisseur. */
export function filterBricks(bricks: AdminBrick[], f: BrickFilter): AdminBrick[] {
  const words = fold(f.q).split(/\s+/).filter(Boolean)
  return bricks.filter(b => {
    if (f.kind !== 'all' && b.kind !== f.kind) return false
    if (f.provider !== 'all' && b.provider !== f.provider) return false
    if (!words.length) return true
    const text = fold([b.key, b.label, b.label_en, b.summary, b.summary_en, b.provider].filter(Boolean).join(' '))
    return words.every(w => text.includes(w))
  })
}

/** Ressources du coût, dans l'ordre de l'API (`cm_bricks.COST_RESOURCES`). */
export const COST_LABEL: Record<string, string> = {
  youtube_upload: 'Envoi YouTube', ig_publish: 'Publication Instagram', reply: 'Réponse à un commentaire',
  dm: 'Message privé', http_out: 'Appel HTTP sortant', claude_eur: 'Claude (euros)', clip_job: 'Projet Clip Maker',
}
/** Coût par exécution : ressources non nulles, connues d'abord ; une ressource inconnue garde son identifiant. */
export function costLines(cost: Record<string, number>): { resource: string; label: string; units: number }[] {
  const known = Object.keys(COST_LABEL)
  const rank = (r: string) => { const i = known.indexOf(r); return i < 0 ? known.length : i }
  return Object.entries(cost)
    .filter(([, units]) => units > 0)
    .sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b))
    .map(([resource, units]) => ({ resource, label: COST_LABEL[resource] ?? resource, units }))
}

/** Exceptions d'une brique : combien l'ouvrent, combien la ferment. */
export function exceptionCounts(b: Pick<AdminBrick, 'exceptions'>): { on: number; off: number } {
  const on = b.exceptions.filter(e => e.enabled).length
  return { on, off: b.exceptions.length - on }
}

// ---------- Plans ----------

export const LIMIT_LABEL: Record<string, string> = {
  chain_rules: 'Automatisations',
  chain_runs_month: 'Exécutions ce mois-ci',
  clip_jobs_month: 'Projets Clip Maker ce mois-ci',
}
export const limitLabel = (key: string): string => LIMIT_LABEL[key] ?? key

/** Même règle que l'API (`cm_plans.CODE_RE`). */
export const PLAN_CODE_RE = /^[a-z0-9][a-z0-9_-]{0,39}$/
export const PLAN_LABEL_MAX = 120

/** Saisie d'un plan : textes tels que tapés ; `features` triées. */
export interface PlanForm { code: string; label: string; price: string; features: string[]; limits: Record<string, string> }

/** Prix en euros tel qu'on le tape (« 10 », « 9,5 ») ; vide sans prix. */
export const priceInput = (cents: number | null): string => cents == null ? '' : String(cents / 100).replace('.', ',')

export function planForm(plan: AdminPlan | null, limitKeys: string[]): PlanForm {
  return {
    code: plan?.code ?? '', label: plan?.label ?? '', price: priceInput(plan?.price_cents ?? null),
    features: [...(plan?.features ?? [])].sort(),
    limits: Object.fromEntries(limitKeys.map(k => { const v = plan?.limits[k]; return [k, v == null ? '' : String(v)] })),
  }
}

/** Prix tapé en euros → centimes ; vide → null ; illisible ou négatif → undefined. */
export function parsePrice(s: string): number | null | undefined {
  const v = s.trim().replace(',', '.')
  if (!v) return null
  if (!/^\d+(\.\d{1,2})?$/.test(v)) return undefined
  return Math.round(Number(v) * 100)
}

/** Limite tapée → entier ≥ 0 ; vide → null (sans limite) ; autre chose → undefined. */
export function parseLimit(s: string): number | null | undefined {
  const v = s.trim()
  if (!v) return null
  return /^\d{1,9}$/.test(v) ? Number(v) : undefined
}

/** Erreurs de saisie par champ (`code`, `label`, `price`, `limit.<clé>`), messages à passer à t(). */
export function planErrors(f: PlanForm, limitKeys: string[]): Record<string, string> {
  const out: Record<string, string> = {}
  if (!PLAN_CODE_RE.test(f.code.trim())) out.code = 'Lettres minuscules, chiffres, « - » ou « _ », 40 caractères au plus.'
  if (!f.label.trim()) out.label = 'Champ obligatoire.'
  else if (f.label.trim().length > PLAN_LABEL_MAX) out.label = '120 caractères au plus.'
  if (parsePrice(f.price) === undefined) out.price = 'Un montant en euros, deux décimales au plus.'
  for (const k of limitKeys) if (parseLimit(f.limits[k] ?? '') === undefined) out[`limit.${k}`] = 'Un nombre entier, ou vide pour aucune limite.'
  return out
}

/** Corps envoyé à l'API, la saisie étant valide (planErrors vide) : toutes les limites, null = sans limite. */
export function planBody(f: PlanForm, limitKeys: string[]): PlanFields {
  return {
    code: f.code.trim(), label: f.label.trim(), price_cents: parsePrice(f.price) ?? null, features: [...f.features].sort(),
    limits: Object.fromEntries(limitKeys.map(k => [k, parseLimit(f.limits[k] ?? '') ?? null])),
  }
}

/** Ajoute ou retire des briques du plan ; liste triée, sans doublon. */
export function withFeatures(features: string[], keys: string[], on: boolean): string[] {
  const set = new Set(features)
  for (const k of keys) { if (on) set.add(k); else set.delete(k) }
  return [...set].sort()
}

/** Briques d'un groupe cochées dans le plan : toutes, une partie ou aucune. */
export function groupState(features: string[], keys: string[]): 'all' | 'some' | 'none' {
  const n = keys.filter(k => features.includes(k)).length
  return n === 0 ? 'none' : n === keys.length ? 'all' : 'some'
}

/** Clés du plan absentes du catalogue (brique retirée) : affichées à part pour pouvoir les décocher. */
export function unknownFeatures(features: string[], bricks: Pick<AdminBrick, 'feature'>[]): string[] {
  const known = new Set(bricks.map(b => b.feature))
  return features.filter(k => !known.has(k))
}

/** Briques du catalogue retirées d'un plan par une modification, dans l'ordre du catalogue, libellé dans la langue de
 *  l'interface ; une clé absente du catalogue ne ferme rien et n'y figure pas. */
export function removedFeatures(before: string[], after: string[], bricks: AdminBrick[], lang: string): string[] {
  return bricks.filter(b => before.includes(b.feature) && !after.includes(b.feature)).map(b => brickLabel(b, lang))
}

/** Nombre de briques du catalogue permises par le plan, sans les clés absentes du catalogue. */
export function knownCount(features: string[], bricks: Pick<AdminBrick, 'feature'>[]): number {
  return bricks.filter(b => features.includes(b.feature)).length
}

/** Briques qu'un plan ferme à son titulaire : toutes celles qu'il ne contient pas, dans l'ordre du catalogue. */
export const closedBy = (plan: Pick<AdminPlan, 'features'>, bricks: AdminBrick[]): AdminBrick[] =>
  bricks.filter(b => !plan.features.includes(b.feature))

/** Les `n` premiers noms et le nombre de ceux qui restent (liste d'une confirmation). */
export function preview(names: string[], n: number): { shown: string[]; rest: number } {
  return { shown: names.slice(0, n), rest: Math.max(0, names.length - n) }
}

/** Plan actuel d'une personne parmi les plans lus (null sans plan). */
export const planOf = (plans: AdminPlan[], userId: number): AdminPlan | null =>
  plans.find(p => p.holders?.some(h => h.user_id === userId)) ?? null

export interface UsageLine { key: string; label: string; used: number; max: number | null; full: boolean }
/** Consommation par limite, dans l'ordre des clés ; `full` : plafond atteint (ou dépassé). */
export function usageLines(usage: PlanUsage, limitKeys: string[]): UsageLine[] {
  return limitKeys.filter(k => usage[k]).map(k => {
    const { used, max } = usage[k]
    return { key: k, label: limitLabel(k), used, max, full: max != null && used >= max }
  })
}

/** Prix d'un plan en euros, dans la langue de l'interface ; null sans prix. */
export const priceText = (cents: number | null, locale: string): string | null =>
  cents == null ? null : new Intl.NumberFormat(locale, { style: 'currency', currency: 'EUR' }).format(cents / 100)
