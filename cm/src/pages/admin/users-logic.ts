// Règles d'affichage des pages Utilisateurs, profil d'une personne, Quotas et stockage des médias (sans React,
// testées : users-logic.test.ts). Libellés en français, traduits avec t() à l'affichage.
import type {
  AdminFeature, AdminUser, AppKey, FeatureState, MemberRole, MemberStatus, ProfileFeature,
  QuotaRule, QuotaUsage, QuotasQuery, UsersFilter, UsersQuery, UsersSort,
} from '../../api/admin'
import type { AdminStorageMonth, MediaType } from '../../core/types.ts'
import { mcpChoiceOf, mcpLocked, type McpDefaultChoice, type McpFeatureState } from '../../core/mcp-access.ts'
import { overrideValue, type OverrideChoice } from '../../core/network-admin.ts'

/** Choix d'une personne pour une fonctionnalité : suivre le défaut, ou une exception. */
export type Choice = 'default' | 'on' | 'off'
/** Réglage global d'une fonctionnalité : règle automatique, ou activée / désactivée pour tous. */
export type GlobalChoice = 'auto' | 'on' | 'off'

export const choiceOf = (s: Pick<FeatureState, 'override'> | undefined): Choice =>
  s?.override == null ? 'default' : s.override ? 'on' : 'off'
export const enabledOf = (c: Choice | GlobalChoice): boolean | null => c === 'on' ? true : c === 'off' ? false : null
export const globalChoiceOf = (f: Pick<AdminFeature, 'default'>): GlobalChoice =>
  f.default == null ? 'auto' : f.default ? 'on' : 'off'

/** Libellé dans la langue de l'interface : anglais s'il existe, sinon français, sinon la clé. */
export const featureLabel = (f: Pick<AdminFeature, 'key' | 'label' | 'label_en'>, lang: string): string =>
  (lang === 'en' && f.label_en) || f.label || f.key
export const featureDescription = (f: Pick<AdminFeature, 'description' | 'description_en'>, lang: string): string =>
  (lang === 'en' && f.description_en) || f.description

type Tone = 'purple' | 'info' | 'ok' | 'warn' | 'danger' | 'muted'

/** Rôle dans cm : le propriétaire de la plateforme et les admins de CM sont « admin ». */
export const roleOf = (u: Pick<AdminUser, 'owner' | 'is_superadmin' | 'role'>): MemberRole =>
  u.owner || u.is_superadmin ? 'admin' : u.role || 'member'
/** Adhésion à cm ; API sans `status` : déduite de l'accès (liste d'attente, accès donné), sinon null. */
export const statusOf = (u: Pick<AdminUser, 'status' | 'access' | 'cm_access'>): MemberStatus | null =>
  u.status !== undefined ? u.status : u.access === 'waitlist' ? 'waitlist' : u.cm_access ? 'active' : null

export const ROLE_LABEL: Record<MemberRole, string> = { member: 'Membre', admin: 'Admin de CM', service: 'Service' }
export const STATUS_LABEL: Record<MemberStatus, string> = { active: 'Accès donné', waitlist: 'Liste d’attente', blocked: 'Refusé' }
export const STATUS_TONE: Record<MemberStatus, Tone> = { active: 'ok', waitlist: 'warn', blocked: 'danger' }

/** Actions du profil : accès (donner, liste d'attente, refuser) et rôle (nommer admin, retirer). Aucune sur le
 *  propriétaire de la plateforme ; sur soi-même, rien qui retire son accès ou son rôle d'admin (l'API refuse : 409). */
export type MemberAction = 'give' | 'waitlist' | 'block' | 'admin' | 'unadmin'
export function memberActions(u: AdminUser, selfId: number | null | undefined): MemberAction[] {
  if (u.owner) return []
  const self = selfId != null && u.id === selfId
  const st = statusOf(u)
  const role = roleOf(u)
  const out: MemberAction[] = []
  if (st !== 'active') out.push('give')
  if (!self && st !== 'waitlist') out.push('waitlist')
  if (!self && st !== 'blocked') out.push('block')
  if (role === 'member') out.push('admin')
  else if (role === 'admin' && !self) out.push('unadmin')
  return out
}


// ---------- Liste des personnes : apps, filtres et tri gardés dans l'adresse ----------
export const APPS: AppKey[] = ['content', 'community', 'clip', 'chain']
export const APP_LABEL: Record<AppKey, string> = {
  content: 'Content Manager', community: 'Community Manager', clip: 'Clip Maker', chain: 'Chain Maker',
}
export const APP_CHIP: Record<AppKey, string> = { content: 'Content', community: 'Community', clip: 'Clip', chain: 'Chain' }
export const APP_SHORT: Record<AppKey, string> = { content: 'Co', community: 'Cm', clip: 'Cl', chain: 'Ch' }

/** Clé de la fonctionnalité qui ouvre l'app, d'après le registre ; `app_<app>` si le registre ne le dit pas. */
export function accessKeyOf(app: AppKey, features: Pick<AdminFeature, 'key' | 'app' | 'kind'>[]): string {
  return features.find(f => f.app === app && f.kind === 'access')?.key || `app_${app}`
}

/** Les 4 apps d'une personne, ouvertes ou non (état inconnu : fermée). */
export function appsOf(u: Pick<AdminUser, 'features'>, features: Pick<AdminFeature, 'key' | 'app' | 'kind'>[]) {
  return APPS.map(app => ({ app, on: !!u.features[accessKeyOf(app, features)]?.on }))
}

const FILTERS: UsersFilter[] = ['all', 'admin', 'waitlist', 'blocked', 'beta', 'override']
const SORTS: UsersSort[] = ['joined', 'seen', 'name']
const pick = <T extends string>(v: string | null, list: readonly T[], fallback: T): T =>
  list.includes(v as T) ? v as T : fallback

/** Recherche, filtre, app et tri lus dans l'adresse ; une valeur inconnue revient au défaut. */
export function parseUsersQuery(sp: URLSearchParams): Required<Omit<UsersQuery, 'offset'>> {
  const app = sp.get('app')
  return {
    q: sp.get('q') || '', filter: pick(sp.get('filter'), FILTERS, 'all'),
    app: APPS.includes(app as AppKey) ? app as AppKey : null, sort: pick(sp.get('sort'), SORTS, 'joined'),
  }
}
/** Partie « ?… » de l'adresse de la liste, sans les valeurs par défaut (vide si tout est par défaut). */
export function usersQueryString(qy: UsersQuery): string {
  const sp = new URLSearchParams()
  if (qy.q?.trim()) sp.set('q', qy.q.trim())
  if (qy.filter && qy.filter !== 'all') sp.set('filter', qy.filter)
  if (qy.app) sp.set('app', qy.app)
  if (qy.sort && qy.sort !== 'joined') sp.set('sort', qy.sort)
  const s = sp.toString()
  return s ? `?${s}` : ''
}

/** Filtres de la page Quotas lus dans l'adresse. */
export function parseQuotasQuery(sp: URLSearchParams): Required<Omit<QuotasQuery, 'offset'>> {
  return { q: sp.get('q') || '', platform: sp.get('platform') || null, near: sp.get('near') === '1', personal: sp.get('personal') === '1' }
}
export function quotasQueryString(qy: QuotasQuery): string {
  const sp = new URLSearchParams()
  if (qy.q?.trim()) sp.set('q', qy.q.trim())
  if (qy.platform) sp.set('platform', qy.platform)
  if (qy.near) sp.set('near', '1')
  if (qy.personal) sp.set('personal', '1')
  const s = sp.toString()
  return s ? `?${s}` : ''
}

/** Adresse de retour passée au profil : une page de l'administration seulement, sinon la liste des personnes. */
export const backOf = (state: unknown): string => {
  const b = (state as { back?: unknown } | null)?.back
  return typeof b === 'string' && b.startsWith('/admin/') ? b : '/admin/utilisateurs'
}

// ---------- Profil : source d'un réglage ----------
/** Phrase qui dit d'où vient l'état d'une fonctionnalité pour la personne (texte et valeurs pour t()). */
export function sourceText(f: Pick<ProfileFeature, 'source' | 'override' | 'on' | 'auto'>): [string, Record<string, string>?] {
  if (f.source === 'user') return [f.override ? 'Exception : activée pour cette personne' : 'Exception : désactivée pour cette personne']
  if (f.source === 'default') return [f.on ? 'Réglage global : activée pour tous' : 'Réglage global : désactivée pour tous']
  if (f.source === 'plan') return [f.on ? 'Plan de la personne : comprise' : 'Plan de la personne : non comprise']
  return ['Par défaut : {rule}', { rule: f.auto }]
}

// ---------- Canal mcp ----------
export const MCP_NOTE_MAX = 300

/** Valeur à envoyer pour un choix MCP ; undefined : rien à envoyer (même choix, ou fermée dans l'app). */
export function mcpPickValue(s: McpFeatureState, c: OverrideChoice): boolean | null | undefined {
  if (mcpLocked(s) || c === mcpChoiceOf(s)) return undefined
  return overrideValue(c)
}
/** Note de l'exception MCP à envoyer (vide : effacée) ; undefined : pas d'exception, fermée dans l'app, ou inchangée. */
export function mcpNoteValue(s: McpFeatureState, note: string): string | null | undefined {
  if (s.override == null || mcpLocked(s)) return undefined
  const next = note.trim()
  return (s.note || '') === next ? undefined : next || null
}
/** Confirmation d'un « MCP par défaut » ouvert ou fermé pour tous ; null : suivre l'app, sans question. */
export function mcpDefaultConfirm(c: McpDefaultChoice): { message: string; label: string; danger: boolean } | null {
  if (c === 'on') return { message: 'Ouvrir « {name} » au MCP pour tout le monde ? Les exceptions MCP restent ; une fonctionnalité fermée dans l’app reste fermée.', label: 'Ouvrir pour tous', danger: false }
  if (c === 'off') return { message: 'Fermer « {name} » au MCP pour tout le monde ? Les exceptions MCP restent.', label: 'Fermer pour tous', danger: true }
  return null
}
/** Note de l'interrupteur global telle qu'envoyée : vide = effacée. */
export const mcpGlobalNote = (draft: string): string | null => draft.trim().slice(0, MCP_NOTE_MAX) || null

// ---------- Quotas ----------
export type QuotaTone = 'ok' | 'warn' | 'danger' | 'muted'
/** Couleur d'une pastille : gris sans limite, rouge atteint ou bloqué, orange à 80 % et plus, vert en dessous. */
export function quotaTone(u: Pick<QuotaUsage, 'limit' | 'used'>): QuotaTone {
  if (u.limit == null) return 'muted'
  if (u.limit === 0 || u.used >= u.limit) return 'danger'
  return u.used / u.limit >= 0.8 ? 'warn' : 'ok'
}
/** « 4 / 5 », « bloqué » ou « 2 · ∞ » (texte et valeurs pour t()). */
export function quotaText(u: Pick<QuotaUsage, 'limit' | 'used'>): [string, Record<string, number>] {
  if (u.limit == null) return ['{used} · ∞', { used: u.used }]
  if (u.limit === 0) return ['bloqué', {}]
  return ['{used} / {limit}', { used: u.used, limit: u.limit }]
}
/** Source du quota effectif. Règle qui vise toutes les plateformes ou toutes les natures : dite « commune ». */
export function quotaSourceText(u: Pick<QuotaUsage, 'source' | 'rule'>): string {
  if (!u.source) return 'aucune règle'
  const shared = u.rule && (u.rule.platform === '*' || u.rule.kind === '*')
  if (u.source === 'personal') return shared ? 'règle personnelle commune' : 'règle personnelle'
  return shared ? 'règle globale commune' : 'règle globale'
}

export const quotaKey = (platform: string, kind: string) => `${platform}:${kind}`

/** Champs des règles globales exactes (plateforme et nature précises). */
export function globalDraft(rules: Pick<QuotaRule, 'platform' | 'kind' | 'max_posts'>[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const r of rules) if (r.platform !== '*' && r.kind !== '*' && r.max_posts != null) out[quotaKey(r.platform, r.kind)] = String(r.max_posts)
  return out
}
/** Valeur d'un champ : vide = pas de règle (null), entier ≥ 0, sinon invalide (undefined). */
export function parseLimit(s: string | undefined): number | null | undefined {
  const v = (s ?? '').trim()
  if (!v) return null
  return /^\d+$/.test(v) ? Number(v) : undefined
}
/** Règles à envoyer : les champs changés seulement (vide → null, qui efface la règle). Un champ invalide : null
 *  en retour, rien ne part. */
export function rulesDiff(before: Record<string, string>, draft: Record<string, string>): QuotaRule[] | null {
  const out: QuotaRule[] = []
  for (const key of Object.keys(draft)) {
    const next = parseLimit(draft[key])
    if (next === undefined) return null
    if (next === parseLimit(before[key])) continue
    const [platform, kind] = key.split(':')
    out.push({ platform, kind, max_posts: next })
  }
  return out
}

// ---------- Stockage des médias ----------
export const MEDIA_TYPES: MediaType[] = ['video', 'image', 'audio', 'other']
export const MEDIA_TYPE_LABEL: Record<MediaType, string> = { video: 'Vidéo', image: 'Image', audio: 'Audio', other: 'Autre' }

/** Tableau des dépôts par mois : un rang par mois, le plus récent d'abord, une case par type de média. */
export function monthlyRows(items: AdminStorageMonth[]): { month: string; byType: Partial<Record<MediaType, AdminStorageMonth>> }[] {
  const rows = new Map<string, Partial<Record<MediaType, AdminStorageMonth>>>()
  for (const it of items) rows.set(it.month, { ...rows.get(it.month), [it.media_type]: it })
  return [...rows.entries()].sort((a, b) => b[0].localeCompare(a[0])).map(([month, byType]) => ({ month, byType }))
}
