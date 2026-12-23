// FICHIER COPIÉ depuis shared/cm-core/socle/types-accounts.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { PostRight } from './networks.ts'
import type { Retention } from './types-library.ts'
import type { AccountStatus, GroupColor, Platform, StorageInfo, StorageState } from './types.ts'
import type { LongUploads } from './youtube.ts'

export type TargetStatus = 'DRAFT' | 'SCHEDULED' | 'DISPATCHING' | 'PUBLISHING' | 'AWAITING_ROUTINE' | 'ROUTINE_CLAIMED'
  | 'PUBLISHED' | 'INBOX' | 'FAILED' | 'CANCELLED' | 'MANUAL' | 'PAUSED'
export type Rights = 'public_domain' | 'protected' | 'unknown'
export type CmRole = 'admin' | 'editor' | 'viewer'
export interface Creator {
  nickname: string | null; username: string | null; avatar_url: string | null; privacy_level_options: string[]
  comment_disabled: boolean; duet_disabled: boolean; stitch_disabled: boolean; max_video_post_duration_sec: number | null
}
export interface CreatorInfo { can_post: boolean; reason_code?: string; message?: string; creator: Creator | null }
export type Order = 'asc' | 'desc'
/** Recherche et tri faits par l'API (jamais en mémoire côté navigateur). */
export interface ListOpts { q?: string; sort?: string; order?: Order }
export type GroupBody = {
  name?: string; color?: GroupColor; description?: string; accounts?: { platform: Platform; account_id: number }[]
  /** Adresse https d'une image, ou null pour revenir à la photo du premier compte. */
  avatar_url?: string | null
}
/** « Ajouter à un groupe » en lot (page Comptes) : groupe existant ou nouveau (par son nom), un résultat par compte. */
export type GroupAddStatus = 'added' | 'already' | 'not_yours' | 'not_found' | 'full'
export interface Identities { account_email: string; identities: { id: number; email: string; created_at: string }[] }
export interface Transfer { id: number; platform: Platform; account_id: number; account_name: string | null; to_email: string; from: string | null; status: string; expires_at: string; created_at: string }
export type ErasePosts = 'future' | 'all'
export interface ErasePreview {
  account: { platform: Platform; id: number; name: string | null }
  posts: ErasePosts
  counts: { future: number; all: number; targets: number; posts_deleted: number; posts_kept_for_others: number; stats_days: number }
  posts_list: { id: number; title: string }[]
  groups: { id: number; name: string; deleted: boolean }[]
  drive: { post_id: number; title: string; folder_url: string | null; files: { kind: string; label: string }[] }[]
  drive_files: number
}
export interface EraseResult {
  ok: boolean; account: string | null; targets_deleted: number; posts_deleted: number; posts_kept_for_others: number
  groups_left: number; groups_deleted: string[]; drive_files_trashed: number
}

/** `is_superadmin` : admin de cm (l'app de la requête), pas de chapote.fr ; `is_platform_owner` : propriétaire de la
 *  plateforme ; `app` : « cm » sur ce site. Champs récents facultatifs (API plus ancienne). */
export interface Me {
  id: number; email: string; name: string; avatar_url?: string | null; auth_source?: 'local' | 'google' | 'apple'; is_superadmin?: boolean; email_verified?: boolean
  app?: string; is_platform_owner?: boolean; memberships?: Membership[]
  nickname?: string | null; first_name?: string | null; last_name?: string | null; birth_date?: string | null
  twofa_enabled?: boolean
}

export interface Stats {
  followers: number | null; views: number | null; likes: number | null; videos: number | null
  updated_at: string | null; error: string | null; delta_followers?: number | null; delta_views?: number | null
  /** « export » : chiffres d'un export TikTok Studio, affichés tant que l'API ne les donne pas. */
  source?: 'api' | 'export'
}

export interface Account extends PostRight {
  platform: Platform; id: number; name: string | null; avatar_url: string | null
  needs_reconnect: boolean; can_publish: boolean; stats_available: boolean; connected_at: string | null
  mode: 'api' | 'routine'; can_direct?: boolean; can_draft?: boolean; handle?: string | null; username?: string; public_domain_only?: boolean
  /** Instagram, Threads, Facebook : permissions que l'app demande maintenant et que ce compte n'a pas encore données (reconnecter). */
  missing_scopes?: string[]
  /** Page Facebook : identifiant de la Page et sa catégorie. */
  page_id?: string | null; category?: string | null
  /** Chaîne YouTube : vidéos de plus de 15 min permises (chaîne vérifiée) ; null : pas encore relevé. */
  long_uploads?: LongUploads
  /** État (serveur à jour) : connecté, droits à mettre à jour, expiré, ou déconnecté (gardé jusqu'à « Supprimer les données »). */
  status?: AccountStatus; disconnected_at?: string | null
  stats: Stats | null
  /** Vue « Tous » (?scope=) : tiroir du compte (null = le mien, -N = celui de la personne N), son propriétaire, mes
   *  droits dessus. */
  org_id?: number | null; owner?: string | null; mine?: boolean; groups?: number[]; role?: CmRole
}

/** Stockage d'un tiroir (GET /api/cm/spaces → storage, GET /api/cm/drive/storage(s)) : `state`, `used_bytes`,
 *  `quota_bytes`… sont ceux du stockage Chapote (core/socle/types.ts StorageInfo) ; ceux du Drive sont préfixés `drive_`. */
export interface Storage extends DriveSettings, Partial<Pick<StorageInfo, 'provider' | 'quota_bytes' | 'unlimited' | 'drive_available' | 'rotation_next' | 'rotation_after' | 'retention_days' | 'retention_due'>> {
  used_bytes: number; state: StorageState
  drive_state?: StorageState | null; drive_used_bytes?: number | null
  /** Tiroir partagé avec moi : sa place est l'affaire de son propriétaire. */
  not_needed?: boolean
}

/** Tiroir de comptes (GET /api/cm/spaces) : le mien (`org_id: null`), puis un par personne qui m'a partagé un groupe
 *  (`org_id: -N`, nom « Comptes de <nom> »). Règles communes : ./core/spaces.ts. */
export interface Space { org_id: number | null; name: string | null; role: string | null; cm_role?: CmRole; group_ids?: number[] | null; owner?: boolean; owner_name?: string | null; accounts?: number; storage?: Storage }

/** Groupe de comptes : appartient à une personne (`org_id` : null = à moi, -N = à la personne N), photo
 *  (`avatar_url`, par défaut celle du premier compte), titre et description. Règles communes : ./core/groups.ts. */
export interface Group {
  id: number; org_id: number | null; name: string; color: GroupColor | null; accounts: { platform: Platform; id: number }[]
  avatar_url?: string | null; description?: string | null
  /** À moi ; sinon le nom de sa propriétaire. */
  mine?: boolean; owner_name?: string | null
}

/** Périmètre affiché : un espace et, éventuellement, un groupe de comptes OU un seul compte ("tiktok:12").
 *  `scope` (« all », « group:3,group:5 »…) : vue combinée de plusieurs espaces, en lecture seule ; prime sur le reste. */
export interface Scope { org: number | null; group: number | null; account?: string | null; scope?: string | null; sel?: string[] | null }

export interface AccountRequest {
  id: number; platform: Platform; account_id: number; account_name: string | null; message: string | null
  status: RequestStatus; disputed: boolean; can_dispute: boolean; expires_at: string; created_at: string
  /** Demandes reçues seulement : qui demande le compte. */
  requester?: { name: string | null; email: string | null }
}

export interface Identity {
  done: boolean; first_name: string | null; last_name: string | null; birth_date: string | null
  blocked_until: string | null; min_age: number
  legal: { cgu: string; cgv: string; privacy: string }
  terms_version?: string | null
  terms_current?: string
  terms_ok?: boolean
}

/** Adhésion à une app Chapote (un compte Chapote, une adhésion par app : cm, chapote, music…). */
export interface Membership { app: string; status: 'active' | 'waitlist' | 'blocked'; role: 'member' | 'admin' | 'service' }

/** Réglages d'un Google Drive relié (premier stockage Drive repris à plat dans le résumé). */
export interface DriveSettings {
  connected: boolean; email: string | null; folder_url?: string | null; quota_gb: number | null; drive_free_bytes: number | null
  retention: Retention | null; delete_after_days: number | null; max_quota_gb?: number | null
}

export type RequestStatus = 'pending' | 'accepted' | 'declined' | 'cancelled' | 'expired'

export type ScopeArg = Scope | number | null

export interface GroupAddResult {
  group: Group & { org_id?: number | null; can_share?: boolean; can_rename?: boolean }; created: boolean
  results: { platform: Platform; account_id: number; status: GroupAddStatus }[]; counts: Record<GroupAddStatus, number>
}

/** Compte de la vue « Tous », avec les droits du propriétaire (déconnecter, changer de propriétaire, réglages).
 *  `can_manage` absent (ancien serveur) : on retombe sur « admin et à moi ». */
export type ManagedAccount = Account & { can_manage?: boolean; can_reconnect?: boolean }
