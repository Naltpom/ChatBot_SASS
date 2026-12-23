// FICHIER COPIÉ depuis shared/cm-core/socle/types-admin.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { McpAccess, McpFeatureState } from './mcp-access.ts'
import type { NewsColor, NewsFile } from './news.ts'
import type { NewsDraftBlock, NewsSlots } from './news-draft.ts'
import type { Level } from './types-notifications.ts'
import type { Platform } from './types.ts'

export type LegalKind = 'terms' | 'privacy' | 'sales'
export interface AdminNotifType {
  key: string; label: string; description: string; category: string; category_label: string
  level: Level; default_level: Level; overridden: boolean; email_offered: boolean; always: string[]
  defaults: { phone: boolean; web: boolean; email: boolean }
}
export interface AdminLevels { types: AdminNotifType[]; levels: { key: Level; label: string }[] }
/** Diffusion d'une plateforme : publication programmée (true) ou à publier à la main (false). */
export interface AdminDiffusion { platform: string; label: string; scheduled: boolean; updated_at: string | null }
export interface LegalDraft {
  id: number; content: string; content_en: string | null; summary: string | null; summary_en: string | null
  effective_at: string | null; requires_acceptance: boolean; notify: boolean; updated_at: string
}
export type DraftFields = Partial<Pick<LegalDraft, 'content' | 'content_en' | 'summary' | 'summary_en' | 'requires_acceptance' | 'notify'>> & { effective_at?: string | null }
export interface AdminNews {
  id: number; title: string; title_en: string | null; body: string; body_en: string | null
  platform: 'all' | 'web' | 'app'; published: boolean; date: string; state: 'draft' | 'scheduled' | 'published'
  lead: string | null; lead_en: string | null; accent: NewsColor | null; cover: NewsSlots | null; blocks: NewsDraftBlock[] | null
  /** Fichiers cités par la couverture et les blocs. */
  files: NewsFile[]
}
export type NewsFields = Partial<Omit<AdminNews, 'id' | 'state' | 'files'>>
export type StoryStatus = 'idea' | 'planned' | 'in_progress' | 'done' | 'dropped'
export type StoryPriority = 'high' | 'medium' | 'low'
export interface UserStory {
  id: number; title: string; story: string; details: string | null; area: string | null
  status: StoryStatus; priority: StoryPriority; created_at: string; updated_at: string
}
export type StoryFields = Partial<Pick<UserStory, 'title' | 'story' | 'details' | 'area' | 'status' | 'priority'>>
/** Auteur d'un changement. `label` : nom de la personne, ou « Claude (jeton de service · <client>) ». */
export interface StoryActor { kind: 'human' | 'service' | null; client: string | null; user_id: number | null; name: string | null; label: string }
export interface StoryComment { id: number; story_id: number; body: string; author: StoryActor; created_at: string; edited_at: string | null }
export interface RgpdAccount {
  platform: Platform; id: number; name: string | null; slug: string
  status: 'connected' | 'update_permissions' | 'expired' | 'disconnected'; org_id: number | null; owner_user_id: number | null
  connected_at: string | null; disconnected_at: string | null; targets: number
}
export interface RgpdArchive {
  id: number; platform: Platform; account_id: number; name: string | null
  org_id: number | null; owner_user_id: number | null; created_at: string; purge_after: string; posts: number; targets: number
}
export interface RgpdSearch { accounts: RgpdAccount[]; archives: RgpdArchive[]; retention_days: number }
/** Adhésion à cm : membre (accès), liste d'attente ou refusée ; rôle membre, admin de cm ou service. */
export type MemberStatus = 'active' | 'waitlist' | 'blocked'
export type MemberRole = 'member' | 'admin' | 'service'
/** `admin` : admins de CM ; `all` : les membres (accès donné). */
export type UsersFilter = 'all' | 'admin' | 'waitlist' | 'blocked' | 'beta' | 'override'
export type UsersSort = 'joined' | 'seen' | 'name'
/** Règle de quota : nombre de publications par compte et par 24 h glissantes ; `*` vise toutes les plateformes ou
 *  toutes les natures. `max_posts` null efface la règle (écriture seulement). */
export interface QuotaRule { platform: string; kind: string; max_posts: number | null; updated_at?: string | null }
/** Quota d'un compte pour une nature. `used` : ce que compte la règle (toutes natures si elle vise `*`) ;
 *  `limit` null = sans limite, 0 = bloqué ; `personal` : la règle personnelle exacte de cette nature. */
export interface QuotaUsage {
  kind: string; used: number; used_kind: number; limit: number | null; source: 'personal' | 'global' | null
  rule: { platform: string; kind: string } | null; personal: number | null; ratio: number | null
}

/** Version à accepter (bandeau « Nos conditions évoluent »). */
export type PendingLegal = Omit<LegalDoc, 'content' | 'upcoming'> & { id: number }

export interface AdminDashboard {
  notifications: { types: number; overridden: number }
  legal: { kind: LegalKind; title: string; current: number | null; upcoming: number | null; draft: boolean }[]
  changelog: { published: number; drafts: number; last: string | null }
  stories: Record<StoryStatus, number>
  /** Plateformes sans publication programmée (Administration → Diffusion). Absent : API plus ancienne. */
  diffusion?: { manual: string[] }
  /** Utilisateurs : inscrits, en liste d'attente, exceptions de fonctionnalités. Absent : API plus ancienne. */
  users?: { total: number; waitlist: number; overrides: number }
  /** « Notre vision » : réseaux de la feuille de route, dont ceux affichés sur /vision. Absent : API plus ancienne. */
  vision?: { total: number; public: number }
}

export interface LegalVersionRow extends Omit<LegalDoc, 'upcoming'> {
  id: number; content_en: string | null; summary_en: string | null; notify: boolean
  audience?: number; accepted?: number
  emails?: { total: number; sent: number; failed: number; done: boolean }
}

/** Un changement. `field` : champ modifié (title, story, details, area, status, priority), « comment », ou
 *  « added »/« removed » pour un fichier. Story supprimée : `story_id` null, `story_ref` garde son numéro. */
export interface StoryEvent {
  id: number; story_id: number | null; story_ref: number; story_title: string | null; kind: StoryEventKind
  field: string | null; old_value: string | null; new_value: string | null; actor: StoryActor; created_at: string
}

/** Fichier joint ; `url` : lecture réservée aux superadmins (jamais publique). */
export interface StoryMedia {
  id: number; story_id: number; comment_id: number | null; filename: string; content_type: string; kind: StoryMediaKind
  size: number; caption: string | null; uploaded_by: StoryActor; url: string; created_at: string
}

/** Une fonctionnalité du registre (api : cm/core/features.py). `default` : réglage global choisi dans la page
 *  (null = règle automatique `auto`). `kind` : `access` ouvre l'app elle-même. Brique de Chain (`brick.<clé>`) :
 *  `group` = fournisseur, textes anglais. */
export interface AdminFeature {
  key: string; label: string; description: string; auto: string; default: boolean | null
  users_on: number; users_off: number
  app?: AppKey; kind?: 'access' | 'feature'
  group?: string; label_en?: string | null; description_en?: string | null
}

export type FeatureSource = 'user' | 'default' | 'auto' | 'plan'

export interface AdminUsers {
  total: number; offset: number; limit: number; items: AdminUser[]; features: AdminFeature[]
  /** Briques de Chain réglables comme des fonctionnalités. */
  bricks?: AdminFeature[]
  /** Membres, en liste d'attente, personnes avec exception. */
  counts?: { total: number; waitlist: number; overrides: number }
}

/** Une app : son accès (null si l'app n'en a pas) et ses fonctionnalités (briques comprises pour Chain). */
export interface ProfileApp { app: AppKey; access: ProfileFeature | null; features: ProfileFeature[] }

export interface QuotaAccount {
  platform: Platform; id: number; name: string; slug: string; avatar_url: string | null; connected_at: string | null
  owner: { id: number; name: string; email: string } | null; personal_rules: boolean
  kinds: QuotaUsage[]; max_ratio: number | null
}

export interface QuotaPlatform { platform: Platform; label: string; kinds: string[]; known_limit: KnownLimit | null }

export interface AdminQuotas extends QuotaSettings {
  accounts: { total: number; offset: number; limit: number; items: QuotaAccount[] }
}

/** Une version publiée, telle que la lit tout le monde (contenu en Markdown, dans la langue du site). */
export interface LegalDoc {
  kind: LegalKind; version: number; title: string; content: string; summary: string | null
  published_at: string; effective_at: string; in_force: boolean; requires_acceptance: boolean; url: string
  upcoming: { version: number; effective_at: string; url: string } | null
}

export type StoryEventKind = 'created' | 'status' | 'edited' | 'priority' | 'comment' | 'media' | 'deleted'

export type StoryMediaKind = 'image' | 'svg' | 'pdf' | 'mermaid' | 'file'

/** App du lanceur à laquelle appartient une fonctionnalité. */
export type AppKey = 'content' | 'community' | 'clip' | 'chain'

/** Une personne de cm (un compte Chapote, une adhésion par app). `is_superadmin` : admin de CM (plus celui de
 *  chapote.fr) ; `owner` : propriétaire de la plateforme, admin de chaque app, rien ne se change ; `status` : null
 *  sans adhésion. `overrides` : exceptions de fonctionnalités plus règles de quota personnelles. */
export interface AdminUser {
  id: number; email: string; name: string; avatar_url: string | null; created_at: string; last_login: string | null
  is_active: boolean; is_superadmin: boolean; is_staff: boolean; cm_access: 'beta' | 'actif' | null
  access: 'ok' | 'waitlist' | 'maintenance'; waitlist: boolean; features: Record<string, FeatureState>
  owner?: boolean; role?: MemberRole; status?: MemberStatus | null
  accounts?: { count: number; platforms: string[] }; overrides?: number; mcp_enabled?: boolean
  activity?: UserActivity[]
}

/** Dernière activité d'une personne sur une app et une plateforme (la plus récente d'abord) : `app` chapote, cm,
 *  music ou ghosthands ; `platform` web, ios, android ou mobile (app dont le système n'est pas reconnu). */
export interface UserActivity { app: string; platform: string; last_seen_at: string }

/** Fonctionnalité telle que le profil la montre : son état pour la personne et le réglage global (`default`) ;
 *  `mcp` : son état au canal mcp (absent : serveur sans canal mcp). */
export interface ProfileFeature extends FeatureState {
  key: string; label: string; description: string; kind: 'access' | 'feature'; auto: string; default: boolean | null
  group?: string; label_en?: string | null; description_en?: string | null; mcp?: McpFeatureState
}

/** Limite propre à la plateforme : `per` space = par espace, checked_on_send = vérifiée par la plateforme à l'envoi. */
export interface KnownLimit { max: number | null; per: 'space' | 'checked_on_send' }

export interface QuotaSettings {
  kinds: string[]; platforms: QuotaPlatform[]; cm_daily_posts: { max: number; per: 'space' }
  rules: QuotaRule[]; personal_rules: (QuotaRule & { user: { id: number; name: string; email: string } | null })[]
}

/** État d'une fonctionnalité pour une personne : `on` = ce qui s'applique ; `override` = son exception (null : aucune). */
export interface FeatureState { on: boolean; source: FeatureSource; override: boolean | null; note: string | null }

export interface AdminLegal {
  kind: LegalKind; title: string; url: string; current: number | null; upcoming: number | null
  draft: LegalDraft | null; versions: LegalVersionRow[]
}

/** Story, ses commentaires, ses fichiers et son historique (chacun du plus ancien au plus récent). */
export interface UserStoryDetail extends UserStory { comments: StoryComment[]; media: StoryMedia[]; history: StoryEvent[] }

export interface AdminProfile extends Omit<AdminUser, 'accounts'> {
  apps: ProfileApp[]; accounts: QuotaAccount[]; quota_rules: QuotaRule[]; mcp?: McpAccess
}
