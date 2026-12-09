// Règles d'affichage des pages Utilisateurs, profil d'une personne, Quotas et stockage des médias (sans React,
// testées : users-logic.test.ts). Libellés en français, traduits avec t() à l'affichage.
import type {
  AdminFeature, AdminUser, AppKey, FeatureState, MemberRole, MemberStatus, ProfileFeature, QuotaAccount,
  QuotaRule, QuotaUsage, QuotasQuery, UsersFilter, UsersQuery, UsersSort,
} from '../../api/admin'
import type { AdminStorageDay, AdminStorageMonth, AdminStorageQuota, AdminStorageSeries, MediaType } from '../../core/types.ts'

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

/** Champs « règle personnelle » d'un profil : un par plateforme × nature de ses comptes (deux comptes de la même
 *  plateforme partagent la règle). */
export function personalDraft(accounts: Pick<QuotaAccount, 'platform' | 'kinds'>[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const a of accounts) for (const k of a.kinds) out[quotaKey(a.platform, k.kind)] = k.personal == null ? '' : String(k.personal)
  return out
}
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
/** 1 Go de la saisie et de l'affichage : unités binaires, comme l'API. */
export const GIB = 1024 ** 3
const MIB = 1024 ** 2
const TIB = 1024 ** 4
/** Plus grand quota accepté par l'API (100 To). */
export const MAX_QUOTA_BYTES = 100 * TIB
/** Périodes proposées pour la courbe, en jours ; la première vue montre la deuxième. */
export const STORAGE_RANGES = [30, 90, 365] as const
export const STORAGE_DEFAULT_RANGE = 90
export const MEDIA_TYPES: MediaType[] = ['video', 'image', 'audio', 'other']
export const MEDIA_TYPE_LABEL: Record<MediaType, string> = { video: 'Vidéo', image: 'Image', audio: 'Audio', other: 'Autre' }

/** Taille lisible (texte et nombre pour t()) : To dès 1 To, Go dès 0,1 Go, sinon Mo entiers. */
export function sizeText(bytes: number | null | undefined): { text: string; n: number } {
  const v = Math.max(0, bytes ?? 0)
  if (v >= TIB) return { text: '{n} To', n: Math.round((v / TIB) * 100) / 100 }
  if (v >= GIB / 10) return { text: '{n} Go', n: Math.round((v / GIB) * 10) / 10 }
  return { text: '{n} Mo', n: Math.round(v / MIB) }
}

/** Valeur du champ « Go » d'un quota : vide sans limite (null ou 0), sinon en Go, deux décimales au plus. */
export function gbInput(bytes: number | null | undefined): string {
  if (!bytes) return ''
  return String(Math.round((bytes / GIB) * 100) / 100)
}
/** Saisie en Go → octets : vide ou 0 = 0 (sans limite), virgule ou point ; négatif, texte ou plus de 100 To :
 *  undefined (invalide). */
export function parseGb(s: string | undefined): number | undefined {
  const v = (s ?? '').trim().replace(',', '.')
  if (!v) return 0
  if (!/^\d+(\.\d+)?$/.test(v)) return undefined
  const bytes = Math.round(Number(v) * GIB)
  return bytes > MAX_QUOTA_BYTES ? undefined : bytes
}

/** Couleur d'un remplissage en % : rouge plein, orange à 90 % (seuil « presque plein » de l'API), gris sans plafond. */
export function storageTone(percent: number | null | undefined): QuotaTone {
  if (percent == null) return 'muted'
  if (percent >= 100) return 'danger'
  return percent >= 90 ? 'warn' : 'ok'
}
/** Part utilisée en % (entier), null sans plafond. */
export const usedPercent = (used: number, limit: number | null | undefined): number | null =>
  limit ? Math.round((used / limit) * 100) : null

/** Quota qui s'applique à une personne : son exception, sinon le défaut ; `bytes` null = sans limite. */
export function effectiveQuota(exception: Pick<AdminStorageQuota, 'quota_bytes'> | null | undefined,
  defaultBytes: number | null | undefined): { bytes: number | null; source: 'exception' | 'default' } {
  if (exception) return { bytes: exception.quota_bytes || null, source: 'exception' }
  return { bytes: defaultBytes || null, source: 'default' }
}

/** Espace occupé à la fin de la période (le dernier jour, sinon l'avant-période). */
export const lastTotal = (s: Pick<AdminStorageSeries, 'days' | 'start_total_bytes'>): number =>
  s.days.at(-1)?.total_bytes ?? s.start_total_bytes

/** Courbe de l'espace occupé dans un cadre `w` × `h` : points SVG (`x,y` séparés par des espaces), de 0 en bas au
 *  plus haut total en haut ; un seul jour : un trait plat sur toute la largeur. */
export function curvePoints(days: Pick<AdminStorageDay, 'total_bytes'>[], w: number, h: number): { points: string; max: number } {
  const max = days.reduce((m, d) => Math.max(m, d.total_bytes), 0)
  if (!days.length) return { points: '', max }
  const y = (v: number) => Math.round((max ? h - (v / max) * h : h) * 10) / 10
  if (days.length === 1) return { points: `0,${y(days[0].total_bytes)} ${w},${y(days[0].total_bytes)}`, max }
  const step = w / (days.length - 1)
  return { points: days.map((d, i) => `${Math.round(i * step * 10) / 10},${y(d.total_bytes)}`).join(' '), max }
}

/** Tableau des dépôts par mois : un rang par mois, le plus récent d'abord, une case par type de média. */
export function monthlyRows(items: AdminStorageMonth[]): { month: string; byType: Partial<Record<MediaType, AdminStorageMonth>> }[] {
  const rows = new Map<string, Partial<Record<MediaType, AdminStorageMonth>>>()
  for (const it of items) rows.set(it.month, { ...rows.get(it.month), [it.media_type]: it })
  return [...rows.entries()].sort((a, b) => b[0].localeCompare(a[0])).map(([month, byType]) => ({ month, byType }))
}
