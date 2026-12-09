// Règles d'affichage de l'administration dans l'app (sans React, testées : logic.test.ts). Mêmes règles que le site
// (cm/src/pages/admin/users-logic.ts et stories-meta.ts). Libellés en français, traduits avec t() à l'affichage.
import { APPS, APP_IDS } from '../../core/apps.ts'
import type { OpenCount, ProfileTab } from '../../core/admin-profile.ts'
import type {
  AdminApp, AdminFeature, AdminNews, AdminQuotas, AdminUser, FeatureSource, FeatureState, MemberRole, MemberStatus,
  QuotaPlatform, QuotaRuleInput, QuotaUsage, StoryPriority, StoryStatus, UserFeature, UserStory, UsersFilter, UsersSort,
} from '../../lib/api-admin'

export type Tone = 'ok' | 'warn' | 'danger' | 'muted' | 'info' | 'purple'

/** L'API demande la re-vérification (session sans second facteur) ou un second facteur pas encore activé. */
export const needsStepUp = (e: unknown) => (e as { status?: number; message?: string })?.status === 403 && (e as Error).message === 'twofa_session_required'
export const needsSetup = (e: unknown) => (e as Error)?.message === 'twofa_setup_required'

// ---------- User stories ----------
export const STORY_STATUSES: StoryStatus[] = ['idea', 'planned', 'in_progress', 'done', 'dropped']
export const STORY_STATUS_LABEL: Record<StoryStatus, string> = {
  idea: 'Idée', planned: 'Prévue', in_progress: 'En cours', done: 'Faite', dropped: 'Abandonnée',
}
export const STORY_STATUS_TONE: Record<StoryStatus, Tone> = { idea: 'info', planned: 'purple', in_progress: 'warn', done: 'ok', dropped: 'muted' }
export const STORY_PRIORITIES: StoryPriority[] = ['high', 'medium', 'low']
export const STORY_PRIORITY_LABEL: Record<StoryPriority, string> = { high: 'Haute', medium: 'Moyenne', low: 'Basse' }
export const STORY_PRIORITY_TONE: Record<StoryPriority, Tone> = { high: 'danger', medium: 'warn', low: 'muted' }
const PRIO_RANK: Record<StoryPriority, number> = { high: 0, medium: 1, low: 2 }

/** Stories d'un état (toutes : null), filtrées par le texte cherché ; priorité haute d'abord, puis les plus récentes. */
export function filterStories(items: UserStory[], status: StoryStatus | null, q: string): UserStory[] {
  const needle = q.trim().toLowerCase()
  return items
    .filter(s => (!status || s.status === status)
      && (!needle || `#${s.id} ${s.title} ${s.story} ${s.area || ''}`.toLowerCase().includes(needle)))
    .sort((a, b) => PRIO_RANK[a.priority] - PRIO_RANK[b.priority] || b.updated_at.localeCompare(a.updated_at) || b.id - a.id)
}

/** Nombre de stories par état. */
export function countByStatus(items: UserStory[]): Record<StoryStatus, number> {
  const c = { idea: 0, planned: 0, in_progress: 0, done: 0, dropped: 0 }
  for (const s of items) c[s.status]++
  return c
}

/** « À faire » du tableau de bord : idées, prévues et en cours. */
export const storiesActive = (c: Partial<Record<StoryStatus, number>>) => (c.idea || 0) + (c.planned || 0) + (c.in_progress || 0)

/** Ligne d'historique d'une story, en français (traduite à l'affichage) avec ses valeurs. */
export function historyLine(e: { kind: string; field: string | null; old_value: string | null; new_value: string | null }): { text: string; vars: Record<string, string> } {
  const lab = (v: string | null) => (v && (STORY_STATUS_LABEL as Record<string, string>)[v]) || (v && (STORY_PRIORITY_LABEL as Record<string, string>)[v]) || v || '—'
  switch (e.kind) {
    case 'created': return { text: 'Story créée', vars: {} }
    case 'status': return { text: 'État : {avant} → {apres}', vars: { avant: lab(e.old_value), apres: lab(e.new_value) } }
    case 'priority': return { text: 'Priorité : {avant} → {apres}', vars: { avant: lab(e.old_value), apres: lab(e.new_value) } }
    case 'comment': return { text: 'Commentaire ajouté', vars: {} }
    case 'media': return { text: e.field === 'removed' ? 'Fichier retiré : {nom}' : 'Fichier joint : {nom}', vars: { nom: e.new_value || e.old_value || '' } }
    case 'deleted': return { text: 'Story supprimée', vars: {} }
    default: return { text: 'Modifiée : {champ}', vars: { champ: FIELD_LABEL[e.field || ''] || e.field || '' } }
  }
}
const FIELD_LABEL: Record<string, string> = { title: 'titre', story: 'récit', details: 'détails', area: 'domaine' }

// ---------- Nouveautés ----------
export type NewsState = AdminNews['state']
export const NEWS_STATES: NewsState[] = ['draft', 'scheduled', 'published']
export const NEWS_STATE_LABEL: Record<NewsState, string> = { draft: 'Brouillon', scheduled: 'Programmée', published: 'Publiée' }
export const NEWS_STATE_TONE: Record<NewsState, Tone> = { draft: 'muted', scheduled: 'info', published: 'ok' }
export const NEWS_PLATFORM_LABEL: Record<AdminNews['platform'], string> = { all: 'Site et app', web: 'Site', app: 'App' }

// ---------- Utilisateurs (comme cm/src/pages/admin/users-logic.ts) ----------
export type Choice = 'default' | 'on' | 'off'
export type GlobalChoice = 'auto' | 'on' | 'off'
export const choiceOf = (s: Pick<FeatureState, 'override'> | undefined): Choice =>
  s?.override == null ? 'default' : s.override ? 'on' : 'off'
export const enabledOf = (c: Choice | GlobalChoice): boolean | null => c === 'on' ? true : c === 'off' ? false : null
export const globalChoiceOf = (f: Pick<AdminFeature, 'default'>): GlobalChoice =>
  f.default == null ? 'auto' : f.default ? 'on' : 'off'
export function defaultLabel(s: FeatureState | undefined): string {
  if (!s || s.override != null) return 'Par défaut'
  return s.on ? 'Par défaut (oui)' : 'Par défaut (non)'
}
export const SOURCE_LABEL: Record<FeatureSource, string> = { user: 'Exception', default: 'Réglage global', plan: 'Plan', auto: 'Automatique' }

/** Après un changement d'exception : la ligne telle qu'on peut la deviner en attendant la réponse de l'API. */
export function withChoice(u: AdminUser, key: string, c: Choice, f?: AdminFeature): AdminUser {
  const cur = u.features[key]
  const override = enabledOf(c)
  let next: FeatureState
  if (override != null) next = { on: override, source: 'user', override, note: cur?.note ?? null }
  else if (f && f.default != null) next = { on: f.default, source: 'default', override: null, note: cur?.note ?? null }
  else next = { on: cur?.source === 'user' ? false : !!cur?.on, source: 'auto', override: null, note: cur?.note ?? null }
  return { ...u, features: { ...u.features, [key]: next } }
}

export const roleOf = (u: Pick<AdminUser, 'owner' | 'is_superadmin' | 'role'>): MemberRole =>
  u.owner || u.is_superadmin ? 'admin' : u.role || 'member'
export const statusOf = (u: Pick<AdminUser, 'status' | 'access' | 'cm_access'>): MemberStatus | null =>
  u.status !== undefined ? u.status : u.access === 'waitlist' ? 'waitlist' : u.cm_access ? 'active' : null
export const ROLE_LABEL: Record<MemberRole, string> = { member: 'Membre', admin: 'Admin de CM', service: 'Service' }
export const STATUS_LABEL: Record<MemberStatus, string> = { active: 'Accès donné', waitlist: 'Liste d’attente', blocked: 'Refusé' }

/** Badges d'une personne, dans l'ordre d'affichage. */
export function badgesOf(u: Omit<AdminUser, 'accounts'>): { label: string; tone: Tone }[] {
  const out: { label: string; tone: Tone }[] = []
  const st = statusOf(u)
  if (u.owner) out.push({ label: 'Propriétaire', tone: 'purple' })
  else if (u.is_superadmin) out.push({ label: 'Admin de CM', tone: 'purple' })
  else if (u.role === 'service') out.push({ label: 'Service', tone: 'info' })
  else if (u.is_staff) out.push({ label: 'Équipe', tone: 'info' })
  if (st === 'blocked') out.push({ label: 'Refusé', tone: 'danger' })
  else {
    if (u.cm_access === 'beta') out.push({ label: 'Bêta', tone: 'ok' })
    if (st === 'waitlist' || u.access === 'waitlist') out.push({ label: 'Liste d’attente', tone: 'warn' })
  }
  if (!u.is_active) out.push({ label: 'Désactivé', tone: 'muted' })
  return out
}

/** Actions de la fiche : rien sur le propriétaire ; sur soi-même, rien qui retire son accès ou son rôle d'admin. */
export type MemberAction = 'give' | 'waitlist' | 'block' | 'admin' | 'unadmin'
export function memberActions(u: Omit<AdminUser, 'accounts'>, selfId: number | null | undefined): MemberAction[] {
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
export const overridesOf = (u: Omit<AdminUser, 'accounts'>) => u.overrides ?? Object.values(u.features).filter(s => s.override != null).length
export const STATUS_TONE: Record<MemberStatus, Tone> = { active: 'ok', waitlist: 'warn', blocked: 'danger' }

// ---------- Personnes : filtres, tri, apps ----------
export const USER_FILTERS: [UsersFilter, string][] = [
  ['all', 'Actifs'], ['waitlist', 'En attente'], ['blocked', 'Refusés'], ['admin', 'Admins'], ['beta', 'Bêta'], ['override', 'Exceptions'],
]
export const USER_SORTS: [UsersSort, string][] = [['joined', 'Inscription'], ['seen', 'Connexion'], ['name', 'Nom']]
export const APP_SHORT: Record<AdminApp, string> = { content: 'Co', community: 'Cm', clip: 'Cl', chain: 'Ch' }
export const appName = (app: AdminApp) => APPS[app].name

/** Paramètres de GET /admin/users : un filtre de statut ou de rôle, une app au plus, un tri. */
export function usersQuery(p: { q: string; filter: UsersFilter; sort: UsersSort; app: AdminApp | null }) {
  return { q: p.q.trim() || undefined, filter: p.filter, sort: p.sort, app: p.app }
}

/** Les quatre apps d'une personne : ouverte, refusée, ou inconnue (fonctionnalité absente de la ligne). */
export function appsOf(u: Pick<AdminUser, 'features'>): { app: AdminApp; on: boolean | null }[] {
  return APP_IDS.map(app => {
    const s = u.features[APPS[app].featureKey]
    return { app, on: s ? s.on : null }
  })
}

/** Fonctionnalités du registre rangées par app, accès à l'app en tête ; sans app : à part. */
export function groupByApp<F extends Pick<AdminFeature, 'app' | 'kind'>>(features: F[]): { app: AdminApp | null; items: F[] }[] {
  const out: { app: AdminApp | null; items: F[] }[] = []
  for (const app of [...APP_IDS, null]) {
    const items = features.filter(f => (f.app ?? null) === app)
      .sort((a, b) => Number(b.kind === 'access') - Number(a.kind === 'access'))
    if (items.length) out.push({ app, items })
  }
  return out
}

/** Ligne d'une fonctionnalité dans le profil : d'où vient son état. */
export function featureSource(f: Pick<UserFeature, 'on' | 'source' | 'auto'>): { text: string; vars: Record<string, string> } {
  switch (f.source) {
    case 'user': return { text: f.on ? 'Exception : activée pour cette personne' : 'Exception : désactivée pour cette personne', vars: {} }
    case 'default': return { text: f.on ? 'Réglage global : activée pour tous' : 'Réglage global : désactivée pour tous', vars: {} }
    case 'plan': return { text: 'Selon le plan', vars: {} }
    default: return f.auto ? { text: 'Par défaut : {regle}', vars: { regle: f.auto } } : { text: 'Automatique', vars: {} }
  }
}

// ---------- Quotas ----------
export const KIND_LABEL: Record<string, string> = {
  video: 'Vidéo', image: 'Image', text: 'Texte', carousel: 'Carrousel', story: 'Story', audio: 'Audio', poll: 'Sondage',
  long_text: 'Texte long', thread: 'Fil de posts', '*': 'Toutes natures',
}
export const kindLabel = (k: string) => KIND_LABEL[k] || k
/** Seuil à partir duquel un compte est « proche » de son quota (comme l'API). */
export const QUOTA_NEAR = 0.8

/** Couleur d'une pastille de quota : gris sans limite, rouge atteint ou bloqué, orange à 80 %, vert sinon. */
export function quotaTone(u: Pick<QuotaUsage, 'limit' | 'used' | 'ratio'>): Tone {
  if (u.limit == null) return 'muted'
  const r = u.ratio ?? (u.limit === 0 ? 1 : u.used / u.limit)
  return r >= 1 ? 'danger' : r >= QUOTA_NEAR ? 'warn' : 'ok'
}
/** Valeur d'une pastille : « 4 / 5 », « 2 · ∞ » sans limite, « bloqué » à 0. */
export function quotaValue(u: Pick<QuotaUsage, 'limit' | 'used'>): { text: string; vars: Record<string, string | number> } {
  if (u.limit == null) return { text: '{used} · ∞', vars: { used: u.used } }
  if (u.limit === 0) return { text: 'bloqué', vars: {} }
  return { text: '{used} / {limit}', vars: { used: u.used, limit: u.limit } }
}
export const QUOTA_SOURCE_LABEL: Record<'personal' | 'global' | 'none', string> = {
  personal: 'règle personnelle', global: 'règle globale', none: 'aucune règle',
}
export const quotaSource = (u: Pick<QuotaUsage, 'source'>) => QUOTA_SOURCE_LABEL[u.source ?? 'none']

/** Limite connue d'une plateforme, en clair. */
export function knownLimit(p: Pick<QuotaPlatform, 'known_limit'>): { text: string; vars: Record<string, number> } | null {
  const k = p.known_limit
  if (!k) return null
  if (k.per === 'checked_on_send' || k.max == null) return { text: 'quota de la plateforme vérifié à l’envoi', vars: {} }
  return { text: '{n} envois / 24 h par espace', vars: { n: k.max } }
}

const ruleKey = (platform: string, kind: string) => `${platform}:${kind}`
/** Champ « Ma règle » : entier ≥ 0, vide = règle globale ; undefined si la saisie n'est pas un nombre. */
export function parseLimit(v: string): number | null | undefined {
  const s = v.trim()
  if (!s) return null
  return /^\d{1,6}$/.test(s) ? Number(s) : undefined
}

/** Valeurs des champs des règles globales, une par plateforme et nature acceptée. */
export function globalDraft(s: Pick<AdminQuotas, 'platforms' | 'rules'>): Record<string, string> {
  const out: Record<string, string> = {}
  for (const p of s.platforms) for (const k of p.kinds) {
    const r = s.rules.find(x => x.platform === p.platform && x.kind === k)
    out[ruleKey(p.platform, k)] = r?.max_posts == null ? '' : String(r.max_posts)
  }
  return out
}

/** Règles à envoyer : seulement les champs changés (vide = règle effacée) ; `invalid` : clés dont la saisie est refusée. */
export function ruleChanges(before: Record<string, string>, draft: Record<string, string>): { rules: QuotaRuleInput[]; invalid: string[] } {
  const rules: QuotaRuleInput[] = []
  const invalid: string[] = []
  for (const [key, v] of Object.entries(draft)) {
    if ((before[key] ?? '').trim() === v.trim()) continue
    const n = parseLimit(v)
    if (n === undefined) { invalid.push(key); continue }
    const [platform, kind] = key.split(':')
    rules.push({ platform, kind, max_posts: n })
  }
  return { rules, invalid }
}
export const draftKey = ruleKey

// ---------- RGPD ----------
/** Le mot à taper pour confirmer un effacement (comme le site). */
export const ERASE_WORD = 'EFFACER'
export const eraseConfirmed = (typed: string) => typed.trim().toUpperCase() === ERASE_WORD

// ---------- Fiche d'une personne ----------
/** Résumé sous le libellé d'un onglet de la fiche ; null : rien à montrer (zéro, ou donnée pas encore chargée). */
export function profileTabSummary(tab: ProfileTab, s: { exceptions: number; networks: OpenCount | null; rules: number; percent: number | null }):
  { text: string; vars: Record<string, number> } | null {
  switch (tab) {
    case 'apps': return s.exceptions ? { text: s.exceptions > 1 ? '{n} exceptions' : '1 exception', vars: { n: s.exceptions } } : null
    case 'reseaux': return s.networks ? { text: '{open} / {total}', vars: { open: s.networks.open, total: s.networks.total } } : null
    case 'quotas': return s.rules ? { text: s.rules > 1 ? '{n} règles perso' : '1 règle perso', vars: { n: s.rules } } : null
    case 'stockage': return s.percent == null ? null : { text: '{percent} %', vars: { percent: s.percent } }
  }
}
