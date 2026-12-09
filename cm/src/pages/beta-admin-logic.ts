// Pastilles d'une ligne de la liste d'attente (/admin/utilisateurs/attente) : méthode d'inscription, adresse e-mail
// confirmée ou non, risque du relevé anti-fraude ; filtres et leurs nombres, étape, réseaux, lignes dépliées.
// Libellés en français, traduits à l'affichage.
import type { BetaAdmin, BetaNet, BetaRisk, BetaRow } from '../api'

/** `method` : méthode connue ; `neutral` : valeur que le site ne connaît pas. */
export type MethodTone = 'method' | 'neutral'
export interface Badge<T extends string> { label: string; tone: T }

const METHODS: Record<string, string> = { google: 'Google', apple: 'Apple', local: 'E-mail' }

/** Pastille de la méthode d'inscription (`auth_source`), ou null si l'API ne la donne pas. */
export function authMethodBadge(source: string | null | undefined): Badge<MethodTone> | null {
  if (!source) return null
  const label = METHODS[source]
  return label ? { label, tone: 'method' } : { label: 'Autre', tone: 'neutral' }
}

/** Pastille de confirmation de l'adresse e-mail, ou null si l'API ne la donne pas. */
export function confirmationBadge(confirmed: boolean | null | undefined): Badge<'ok' | 'warn'> | null {
  if (confirmed == null) return null
  return confirmed ? { label: 'Confirmé', tone: 'ok' } : { label: 'Non confirmé', tone: 'warn' }
}

// Relevé anti-fraude d'une ligne (`risk` de GET /api/cm/launch/admin) : pastille, raisons en phrases, détail, et mise à
// jour de la liste après « Suspect » / « Pas suspect » ou « Retirer » sans la recharger.

/** `low` neutre, `watch` orange, `suspect` rouge ; `neutral` : niveau inconnu, ou score suspect démenti par l'admin. */
export type RiskTone = 'low' | 'watch' | 'suspect' | 'neutral'

const LEVELS: Record<string, Badge<RiskTone>> = {
  low: { label: 'Risque faible', tone: 'low' },
  watch: { label: 'À surveiller', tone: 'watch' },
}

/** Pastille du relevé, ou null sans relevé (« Pas de relevé »). Le marquage de l'admin prime sur le score. */
export function riskBadge(risk: Pick<BetaRisk, 'level' | 'suspect'> | null | undefined): Badge<RiskTone> | null {
  if (!risk) return null
  if (risk.suspect) return { label: 'Suspect', tone: 'suspect' }
  if (risk.level === 'suspect') return { label: 'Pas suspect', tone: 'neutral' }
  return LEVELS[risk.level] ?? { label: 'Risque inconnu', tone: 'neutral' }
}

const REASONS: Record<string, string> = {
  guard_would_reject: 'La protection anti-robot aurait refusé l’inscription (champ piège rempli, formulaire envoyé trop vite ou vérification refusée).',
  unprotected_client: 'Inscription depuis un client sans protection anti-robot (pas de champ piège ou pas de chrono).',
  no_captcha: 'Aucune vérification anti-robot réussie (jeton absent ou vérification non configurée).',
  disposable_email: 'Adresse e-mail jetable.',
  same_subnet: 'D’autres comptes créés depuis le même réseau en 24 h.',
  burst: 'Un autre compte créé dans les 2 minutes.',
  geo_mismatch: 'Le pays de l’adresse IP ne correspond pas au fuseau horaire de l’appareil.',
  automation_ua: 'Navigateur absent ou automatisé (robot, script).',
}

/** Une raison du score : `known` faux pour un code que le site ne connaît pas, affiché tel quel (sans traduction). */
export interface RiskReason { label: string; points: number; known: boolean }

/** Raisons du score, les plus lourdes d'abord. */
export function riskReasons(reasons: readonly { code: string; points: number }[] | null | undefined): RiskReason[] {
  return (reasons ?? [])
    .map(r => REASONS[r.code] ? { label: REASONS[r.code], points: r.points, known: true } : { label: r.code, points: r.points, known: false })
    .sort((a, b) => b.points - a.points)
}

const CAPTCHA: Record<string, string> = {
  verified: 'Vérifié', failed: 'Refusé (en observation)', absent: 'Absent', unconfigured: 'Non configuré',
}
const DEVICES: Record<string, string> = { app: 'Application', mobile: 'Téléphone', tablet: 'Tablette', desktop: 'Ordinateur' }
const ORIGINS: Record<string, string> = { register: 'Page d’inscription', login: 'Page de connexion', mobile: 'Application mobile' }
const RISK_METHODS: Record<string, string> = { email: 'E-mail', google: 'Google', apple: 'Apple' }

/** Libellé à traduire (`known`) ou valeur brute de l'API, affichée telle quelle. */
export interface Shown { label: string; known: boolean }
const shown = (table: Record<string, string>, v: string | null | undefined): Shown | null =>
  !v ? null : table[v] ? { label: table[v], known: true } : { label: v, known: false }

export const captchaLabel = (v: string | null | undefined) => shown(CAPTCHA, v)
export const deviceLabel = (v: string | null | undefined) => shown(DEVICES, v)
export const originLabel = (v: string | null | undefined) => shown(ORIGINS, v)
export const riskMethodLabel = (v: string | null | undefined) => shown(RISK_METHODS, v)

/** « Paris, France » : nom du pays dans la langue du site (code ISO à défaut), ville si la base la donne. */
export function placeLabel(country: string | null | undefined, city: string | null | undefined, lang: string): string | null {
  let name = country ? country.toUpperCase() : ''
  if (country) {
    try { name = new Intl.DisplayNames([lang], { type: 'region' }).of(country.toUpperCase()) || name } catch { /* code invalide */ }
  }
  return [city, name].filter(Boolean).join(', ') || null
}

/** Liste après « Suspect » / « Pas suspect » : relevé de la ligne remplacé, chiffre des suspects recalculé. */
export function withRisk(data: BetaAdmin, userId: number, risk: BetaRisk): BetaAdmin {
  const before = data.rows.find(r => r.user_id === userId)
  if (!before) return data
  const delta = (risk.suspect ? 1 : 0) - (before.risk?.suspect ? 1 : 0)
  return {
    ...data,
    rows: data.rows.map(r => r.user_id === userId ? { ...r, risk } : r),
    stats: { ...data.stats, ...(data.stats.suspect != null ? { suspect: Math.max(0, data.stats.suspect + delta) } : {}) },
  }
}

/** Liste après « Retirer » : ligne enlevée, chiffre des suspects recalculé. */
export function withoutRow(data: BetaAdmin, userId: number): BetaAdmin {
  const gone = data.rows.find(r => r.user_id === userId)
  if (!gone) return data
  const suspect = data.stats.suspect != null && gone.risk?.suspect ? { suspect: Math.max(0, data.stats.suspect - 1) } : {}
  return { ...data, rows: data.rows.filter(r => r.user_id !== userId), stats: { ...data.stats, ...suspect } }
}

/** Filtre de la liste (`only` de GET /api/cm/launch/admin) ; '' : tout le monde. */
export type WaitlistFilter = '' | 'waiting' | 'android' | 'beta' | 'suspect'

/** Nombre affiché à côté de chaque filtre, ou null quand il ne correspondrait pas à la liste : la liste montre aussi
 *  les adresses non confirmées, que l'API compte à part (`unconfirmed`) ; « Android » et « Bêta » ne comptent que les
 *  confirmées. « Suspects » les compte toutes, comme son filtre. */
export function filterCounts(stats: Pick<BetaAdmin['stats'], 'total' | 'unconfirmed' | 'suspect'>): Record<WaitlistFilter, number | null> {
  return { '': stats.total + (stats.unconfirmed ?? 0), waiting: null, android: null, beta: null, suspect: stats.suspect ?? null }
}

/** Dernière étape franchie du questionnaire, bornée à 0..last ; une demande finalisée sans `step` compte comme finie. */
export function rowStep(r: Pick<BetaRow, 'step' | 'filled_at'>, last: number): number {
  return Math.min(last, Math.max(0, r.step ?? (r.filled_at ? last : 0)))
}

/** Réseaux indiqués : liste `networks`, sinon les champs fixes instagram, tiktok, youtube des réponses qui n'ont qu'eux. */
export function rowNetworks(r: Pick<BetaRow, 'networks' | 'instagram' | 'tiktok' | 'youtube'>): BetaNet[] {
  if (r.networks?.length) return r.networks
  return (['instagram', 'tiktok', 'youtube'] as const).filter(p => r[p]).map(p => ({ p, h: r[p] as string }))
}

/** Lignes dépliées : l'identifiant ajouté s'il n'y était pas, retiré sinon. */
export function toggleId(open: ReadonlySet<number>, id: number): Set<number> {
  const next = new Set(open)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  return next
}

export type RemoveRefusal = 'not_removable' | 'already_removed'

/** Refus de « Retirer » : `not_removable`, le compte a autre chose que la liste d'attente ; `already_removed`, il est
 *  déjà fermé. null pour toute autre erreur, laissée au message de l'API. */
export function removeRefusal(e: unknown): RemoveRefusal | null {
  const x = e as { status?: number; data?: { code?: unknown } } | null
  if (!x || x.status !== 409) return null
  const code = x.data?.code
  return code === 'not_removable' || code === 'already_removed' ? code : null
}
