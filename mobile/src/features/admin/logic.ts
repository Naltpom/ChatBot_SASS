// Règles d'affichage de l'administration dans l'app (sans React, testées : logic.test.ts). Mêmes règles que le site
// (cm/src/pages/admin/users-logic.ts et stories-meta.ts). Libellés en français, traduits avec t() à l'affichage.
import type {
  AdminFeature, AdminNews, AdminUser, FeatureSource, FeatureState, MemberRole, MemberStatus, StoryPriority, StoryStatus, UserStory,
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
export const SOURCE_LABEL: Record<FeatureSource, string> = { user: 'Exception', default: 'Réglage global', auto: 'Automatique' }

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
export function badgesOf(u: AdminUser): { label: string; tone: Tone }[] {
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
export const overridesOf = (u: AdminUser) => Object.values(u.features).filter(s => s.override != null).length

// ---------- RGPD ----------
/** Le mot à taper pour confirmer un effacement (comme le site). */
export const ERASE_WORD = 'EFFACER'
export const eraseConfirmed = (typed: string) => typed.trim().toUpperCase() === ERASE_WORD
