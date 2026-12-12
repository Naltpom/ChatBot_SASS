// Appels à l'API de cm.chapote.fr, les mêmes que le site (copie de cm/src/api.ts), avec la session
// de l'application mobile (voir ./http.ts) : /api/cm/..., /api/tiktok/..., /api/youtube/..., /api/auth/...
import * as WebBrowser from 'expo-web-browser'
import { File } from 'expo-file-system'
import { getLang } from './i18n'
import { appClient } from './app-info'
import { API_URL, ApiError, authHeaders, call, callPage, fetchLaunchStatus, getPublic, type Page } from './http'
import { comptesVus, connexionDebut, connexionEchec } from './analytics'
import { putBytes } from './upload'
import { partPlan } from './upload-logic'
export { ApiError, type Page }


// Types communs au site et à l'app : module partagé (src/core, copie de shared/cm-core).
import type { AccountStatus, GroupColor, MediaRemoved, Platform, RetentionDays, StorageInfo } from '../core/types.ts'
import type { AppliedOther } from '../core/apply-others.ts'
import { withRotationBody, withRotationConsent, type RotationQuestion } from '../core/storage.ts'
import { REF_VALUES_PATH, refSlotsPath, type CommentAgent, type RefSlots, type RefSlotsQuery, type RefValueItem, type RefValueResult } from '../core/references.ts'
import type { Forecast } from '../core/forecast.ts'
import type { LongUploads, YouTubeFeatures } from '../core/youtube.ts'
import { isPlatformWith, oauthPath, PLATFORM_IDS, platformDef, platformsWhere, type PlatformWith, type PostKind } from '../core/platforms.ts'
import { profileAppsPath, targetCaptionsPath } from '../core/api-paths.ts'
import type { AppsConfig, AppsPrefs } from '../core/apps.ts'
import type { NotifLink, NotifState } from '../core/notifications.ts'
import { hideUnavailableKinds } from '../core/post-kinds-prefs.ts'
import type { PostMediaItem, PostPreviewImage } from '../core/post-preview.ts'
import type { PublicConfig } from '../core/sso.ts'
import { testerFailurePath, type TesterFailureBody, type TesterFailureResult, type TesterPlatform } from '../core/meta-testers.ts'
import type { AccountDeleted } from '../core/account-deletion.ts'
import { publishableAccounts, type NetworkFeatures, type PostRight } from '../core/networks.ts'
import type { KeywordTargets, KeywordTrigger } from '../core/keyword-targets.ts'
export type { AccountStatus, GroupColor, Platform }
// Plateformes : registre partagé (src/core/platforms.ts) ; ces exports restent pour les écrans qui les importent d'ici.
/** Les plateformes, dans l'ordre du registre. */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
/** Nom affiché (jamais traduit). */
export const PLATFORM_LABEL = Object.fromEntries(PLATFORM_IDS.map(p => [p, platformDef(p).label])) as Record<Platform, string>
/** Plateformes connectées par les routes /api/cm/<plateforme>/… (Instagram, Threads, Pages Facebook, LinkedIn). */
export const META_PLATFORMS: Platform[] = platformsWhere(d => d.oauth === 'meta')
/** Nature d'une publication : vidéo (toutes), image et texte (Threads, Facebook, LinkedIn), carrousel (Threads, LinkedIn). */
export type { PostKind }
export const POST_KINDS: PostKind[] = ['video', 'image', 'text', 'carousel']

export interface Me { id: number; email: string; name: string; avatar_url?: string | null; auth_source?: 'local' | 'google' | string; twofa_enabled?: boolean; email_verified?: boolean }
export interface TwoFAChallenge { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } }

export interface Stats {
  followers: number | null; views: number | null; likes: number | null; videos: number | null
  updated_at: string | null; error: string | null; delta_followers?: number | null; delta_views?: number | null
}
export interface Account extends PostRight {
  platform: Platform; id: number; name: string | null; avatar_url: string | null
  needs_reconnect: boolean; can_publish: boolean; stats_available: boolean; connected_at: string | null
  mode: 'api' | 'routine'; can_direct?: boolean; can_draft?: boolean; handle?: string | null; username?: string; public_domain_only?: boolean
  /** Instagram, Threads, Facebook : permissions que l'app demande maintenant et que ce compte n'a pas encore données (reconnecter). */
  missing_scopes?: string[]
  /** Page Facebook : identifiant et catégorie de la Page (son nom est `name`, `username` peut manquer). */
  page_id?: string | null; category?: string | null
  /** État (serveur à jour) : connecté, droits à mettre à jour, expiré, ou déconnecté (gardé jusqu'à « Supprimer les données »). */
  status?: AccountStatus; disconnected_at?: string | null
  /** Périmètre combiné (docs §10) : espace du compte, propriétaire, mien ?, groupes, mon rôle. */
  org_id?: number | null; owner?: string | null; mine?: boolean; groups?: number[]; role?: CmRole
  /** Chaîne YouTube : vidéos de plus de 15 min permises (relevé de la chaîne ; null : pas encore relevé). */
  long_uploads?: LongUploads
  stats: Stats | null
}
export interface Video {
  id: number; platform: Platform; account_id: number; account_name: string | null; external_id: string
  title: string | null; url: string | null; thumbnail_url: string | null; published_at: string | null
  duration_sec: number | null; views: number | null; likes: number | null; comments: number | null
  shares: number | null; saves: number | null; via_chapote: boolean
}
/** Un jour : cumul (`views`, `followers`) et gain du jour (`*_gained`, calculé compte par compte : null le jour où un
 *  compte apparaît). Les gains sont absents d'une API plus ancienne. */
export interface SeriesValues { views: number | null; followers: number | null; views_gained?: number | null; followers_gained?: number | null }
export interface SeriesPoint extends SeriesValues { day: string; by_platform: Partial<Record<Platform, SeriesValues>> }
export interface Overview {
  days: number
  totals: { views: number | null; followers: number | null; likes: number | null; views_gained: number | null
    accounts: number; upcoming: number; published: number; failed_recent: number }
  series: SeriesPoint[]; accounts: Account[]; top_videos: Video[]
}
export type TargetStatus = 'DRAFT' | 'SCHEDULED' | 'DISPATCHING' | 'PUBLISHING' | 'AWAITING_ROUTINE' | 'ROUTINE_CLAIMED'
  | 'PUBLISHED' | 'INBOX' | 'FAILED' | 'CANCELLED' | 'MANUAL' | 'PAUSED'
export interface Target {
  id: number; post_id: number; platform: Platform; account_id: number; account_name: string | null
  scheduled_at: string; options: Record<string, unknown>; status: TargetStatus; external_id: string | null
  url: string | null; fail_reason: string | null; error_message: string | null; notice: string | null
  published_at: string | null; can_edit: boolean; can_retry: boolean; can_cancel?: boolean; is_draft?: boolean; is_manual?: boolean
  /** PATCH /targets/{id} accepté (pas encore partie, ou publiée sur une plateforme modifiable en ligne). */
  can_modify?: boolean
}
export interface Post {
  id: number; title: string; caption: string | null; file_name: string | null; video_size: number
  duration_sec: number | null; status: string; has_media: boolean; created_at: string; targets: Target[]
  rights?: Rights | null; rights_note?: string | null; rights_warning?: string | null
  /** Nature (absent : vidéo, serveur plus ancien) ; carrousel : nombre d'éléments. */
  kind?: PostKind; item_count?: number | null
  /** Fichier principal : type, lisible (serveur, bibliothèque ou Drive) ; carrousel : ses diapos ; miniature en base.
   *  Absents : serveur plus ancien, replis de core/post-preview.ts. */
  mime_type?: string | null; media_available?: boolean | null; items?: PostMediaItem[] | null; preview?: PostPreviewImage | null
  has_cover?: boolean; asset_id?: number | null; draft_at?: string | null; archive?: { video_id?: string | null } | null
  /** GET /posts/{id} : cibles sur des comptes que cette personne ne voit pas (tiroir partagé). */
  hidden_targets?: number
  /** Références de la publication ({clé: valeur}, ex. url_music), citées par les mots-clés ({url_music}) ;
   *  absent : serveur plus ancien. Lecture seule dans l'app (modifiables sur le site). */
  references?: Record<string, string | null>
  /** Fichier retiré du stockage, et actions qui relisent le média permises par le serveur (core/post-preview.ts). */
  media_removed?: MediaRemoved | null; can_retry?: boolean; can_add_targets?: boolean; can_download?: boolean; blocked_reason?: string | null
}
/** Droits d'auteur de l'œuvre jouée (absent = non précisés). */
export type Rights = 'public_domain' | 'protected' | 'unknown'
export const RIGHTS_LABEL: Record<Rights, string> = { public_domain: 'Domaine public', protected: 'Œuvre protégée', unknown: 'Droits inconnus' }
export const RIGHTS_WARNING = '⚠️ Œuvre protégée : risque de réclamation de droits d’auteur (Content ID, son coupé, vidéo bloquée).'
export const isRisky = (r: Rights | null | undefined) => r === 'protected' || r === 'unknown'
export type CmRole = 'admin' | 'editor' | 'viewer'
/** Tiroir de comptes (GET /api/cm/spaces) : le mien (`org_id: null`), puis un par personne qui me partage des groupes
 *  (`org_id: -N`, nom « Comptes de <nom> »). Règles communes : ../core/spaces.ts. */
export interface Space { org_id: number | null; name: string | null; role: string | null; cm_role?: CmRole; group_ids?: number[] | null; owner?: boolean; owner_name?: string | null; accounts?: number; storage?: Storage | null }
/** État d'un stockage (docs/CM_ROUTINES.md §9). */
export type StorageState = 'ok' | 'almost_full' | 'full' | 'missing'
export type Retention = 'keep' | 'delete_after_publish' | 'delete_after_days'
/** Stockage d'un tiroir : `state`, `used_bytes`, `quota_bytes`, `unlimited`, `rotation_next` sont ceux du stockage
 *  Chapote (core/types.ts, StorageInfo) ; le Drive, s'il y en a un, est dans `drive_*`, `connected`, `email`,
 *  `quota_gb`, `retention`. Les champs facultatifs manquent sur un serveur qui ne connaît que le Drive. */
export interface Storage extends Partial<Omit<StorageInfo, 'state' | 'used_bytes'>> {
  state: StorageState; used_bytes: number | null
  connected: boolean; email: string | null; quota_gb: number | null; drive_free_bytes: number | null
  drive_state?: StorageState | null; drive_used_bytes?: number | null
  retention: Retention; delete_after_days: number | null; max_quota_gb?: number | null
  /** Tiroir partagé avec moi : sa place est l'affaire de son propriétaire. */
  not_needed?: boolean
}
export const getStorage = (org: number | null) => call<Storage>(`/api/cm/drive/storage${q(org)}`)
/** Durée de conservation des médias publiés de mon tiroir (null : jamais). */
export const putRetention = (retention_days: RetentionDays | null) => send<StorageInfo>('PUT', '/api/cm/storage/retention', { retention_days })
export const putStorage = (org: number | null, body: { quota_gb: number | null; retention: Retention; delete_after_days?: number | null }) =>
  send<Storage>('PUT', `/api/cm/drive/storage${q(org)}`, body)
/** Plusieurs stockages par espace (docs/CM_ROUTINES.md §9). */
export interface DriveStorage {
  id: number; name: string | null; position: number; email: string | null; folder_url: string | null
  assign: { accounts?: [Platform, number][]; groups?: number[] } | null; state: StorageState; error?: string | null
}
export const getStorages = (org: number | null) => call<Storage & { storages: DriveStorage[] }>(`/api/cm/drive/storages${q(org)}`)
export const GROUP_COLORS: GroupColor[] = ['blue', 'sky', 'cyan', 'teal', 'emerald', 'green', 'lime', 'amber', 'orange', 'brown', 'red', 'rose', 'pink', 'purple', 'indigo', 'slate']
/** Groupe de comptes : appartient à une personne (`org_id` : null = à moi, -N = à la personne N), photo
 *  (`avatar_url`, par défaut celle du premier compte), titre et description. Règles communes : ../core/groups.ts. */
export interface Group {
  id: number; name: string; color: GroupColor | null; accounts: { platform: Platform; id: number }[]
  org_id?: number | null; avatar_url?: string | null; description?: string | null; mine?: boolean; owner_name?: string | null
}
/** Périmètre affiché : un espace et, éventuellement, un groupe de comptes OU un seul compte ("tiktok:12"). */
export interface Scope { org: number | null; group: number | null; account?: string | null; sel?: string[] | null }

/** Nature de la publication d'un élément du calendrier (absente : serveur plus ancien, ou vidéo publiée hors Chapote)
 *  et nombre d'éléments d'un carrousel : marque de nature sur les cartes du planning. */
interface CalendarKind {
  post_kind?: PostKind | null; item_count?: number | null
  /** KPI prédictifs (GET /calendar?predictions=1) : lecture seule, écrits par les routines ou le MCP (core/forecast.ts). */
  forecast?: Forecast | null
}
export type CalendarItem =
  | (Video & CalendarKind & { kind: 'video'; at: string; group?: string })
  | (Target & CalendarKind & { kind: 'target'; at: string; title: string; group?: string; rights?: Rights | null; variant_of?: number | null
      /** Fichier de la publication retiré du stockage. */
      media_removed?: MediaRemoved | null })
export interface CalendarDay { day: string; followers: number | null; views: number | null; followers_delta: number | null; views_delta: number | null }
export interface Calendar { start: string; end: string; items: CalendarItem[]; days: CalendarDay[] }

export type Metric = 'followers' | 'views' | 'likes' | 'comments' | 'shares' | 'saves'
export interface StatRow {
  posts: number; views: number | null; likes: number | null; comments: number | null; shares: number | null
  saves: number | null; interactions: number | null; engagement_rate: number | null; avg_views: number | null
  followers: number | null; followers_delta: number | null
}
export interface PlatformStats extends StatRow { platform: Platform; accounts: number; metrics: Metric[] }
export interface AccountStats extends StatRow { platform: Platform; id: number; name: string | null; avatar_url: string | null; stats_available: boolean }
/** Tableau « Par groupe » de /stats : chiffres des comptes du périmètre additionnés par groupe. */
export interface GroupStats extends StatRow { id: number; name: string; color: GroupColor | null; avatar_url: string | null; accounts: number; platforms: Platform[] }
export interface DetailedStats {
  days: number; totals: StatRow & { accounts: number }; platforms: PlatformStats[]; accounts: AccountStats[]
  /** Absent sur une API plus ancienne. */
  groups?: GroupStats[]
  posts: { platform: Platform; published_at: string; views: number | null; interactions: number }[]
  metrics: Record<Platform, Metric[]>
}
export interface Config {
  tiktok: boolean; youtube: boolean; instagram_api: boolean; max_upload_bytes: number; part_size: number
  tiktok_title_max: number; youtube_title_max: number; youtube_max_duration_sec: number; youtube_daily_posts: number
  /** Durée maximale d'une vidéo YouTube longue (absente : Shorts seulement). */
  youtube_long_max_duration_sec?: number
  instagram_caption_max: number; instagram_max_duration_sec: number; tiktok_stats: boolean
  /** Threads et Pages Facebook (absents : serveur plus ancien, connexion indisponible). */
  threads?: boolean; facebook?: boolean; threads_text_max?: number; threads_max_duration_sec?: number
  threads_poll_choices_max?: number; threads_long_text_max?: number; threads_thread_max?: number
  threads_image_max_bytes?: number; threads_carousel_max?: number; facebook_description_max?: number
  facebook_reel_max_sec?: number; facebook_image_max_bytes?: number
  /** Profil LinkedIn (absent : serveur sans LinkedIn, connexion indisponible) et ses limites. */
  linkedin?: boolean; linkedin_text_max?: number; linkedin_max_duration_sec?: number; linkedin_image_max_bytes?: number
  linkedin_carousel_max?: number
  /** Émissions de podcast (absent : serveur sans la plateforme podcast, connexion indisponible). */
  podcast?: boolean
  /** Nature de publication → plateformes qui l'acceptent. */
  post_kinds?: Partial<Record<PostKind, Platform[]>>
  /** Chiffres que l'API relève pour chaque plateforme (comme GET /stats → metrics) ; absent : ceux du registre. */
  stats_metrics?: Partial<Record<Platform, Metric[]>>
  /** Fonctions ouvertes à la personne ; ig_trials_unlimited : pas de plafond de versions d'essai (Administration → Utilisateurs). */
  features?: NetworkFeatures & YouTubeFeatures & { flags?: boolean; ig_trials_unlimited?: boolean; references?: boolean }
  /** Apps de cm ouvertes à la personne ; absent (API sans lanceur) : la maison seule. */
  apps?: AppsConfig
}
export interface Creator {
  nickname: string | null; username: string | null; avatar_url: string | null; privacy_level_options: string[]
  comment_disabled: boolean; duet_disabled: boolean; stitch_disabled: boolean; max_video_post_duration_sec: number | null
}
export interface CreatorInfo { can_post: boolean; reason_code?: string; message?: string; creator: Creator | null }

type ScopeArg = Scope | number | null
const q = (scope: ScopeArg, extra: Record<string, string | number | undefined> = {}) => {
  const p = new URLSearchParams()
  const org = typeof scope === 'object' && scope !== null ? scope.org : scope
  const group = typeof scope === 'object' && scope !== null ? scope.group : null
  const account = typeof scope === 'object' && scope !== null ? scope.account : null
  const sel = typeof scope === 'object' && scope !== null ? scope.sel : null
  if (sel && sel.length) p.set('scope', sel.join(','))   // périmètre combiné (lecture seule)
  else {
    if (org != null) p.set('org_id', String(org))
    if (account) p.set('account', account)
    else if (group != null) p.set('group_id', String(group))
  }
  for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

// Compte
export const getMe = () => call<Me>('/api/auth/me')

// Lancement (bêta privée, liste d'attente, maintenance : api/src/services/cm_launch.py), comme cm/src/api.ts.
export type LaunchAccess = 'ok' | 'waitlist' | 'maintenance'
export interface LaunchStatus {
  available: boolean; maintenance: boolean; maintenance_end: string | null
  /** Ouverture programmée (CM_APP_OPEN_AT) ; vrai nombre d'inscrits, affiché à partir d'un seuil (sinon null). */
  opens_at?: string | null; waitlist_count?: number | null
}
export type BetaRole = 'cm' | 'createur' | 'agence' | 'marque' | 'autre'
export type BetaAccounts = '1' | '2-5' | '6-20' | '20+'
/** Prix prêt à payer par mois (« nsp » : ne sait pas encore). */
export type BetaPrice = 'gratuit' | '0-5' | '5-10' | '10-20' | '20-50' | '50+' | 'nsp'
export interface BetaForm {
  role: BetaRole | null; accounts: BetaAccounts | null; price: BetaPrice | null
  instagram: string | null; tiktok: string | null; youtube: string | null
  android: boolean; play_email: string | null; notify: boolean; message: string | null
}
export interface BetaEntry extends BetaForm { created_at: string | null; invited_at: string | null; filled_at: string | null }
export interface LaunchMe extends LaunchStatus {
  access: LaunchAccess; staff: boolean; beta: boolean; entry: BetaEntry | null
  position: number | null; total: number; play_test_url: string | null
  /** Faux : adresse pas confirmée, pas de numéro (`position` null). Absent si l'API ne l'envoie pas ; à rendre
   *  obligatoire quand la version minimale de l'API l'envoie. */
  email_confirmed?: boolean
}
export const getLaunchStatus = () => fetchLaunchStatus<LaunchStatus>()
export const getLaunchMe = () => call<LaunchMe>('/api/cm/launch/me')
export const saveBetaForm = (f: BetaForm & { name?: string }) => call<LaunchMe>('/api/cm/launch/me', { method: 'PUT', body: JSON.stringify({ ...f, lang: getLang() }) })
export const leaveWaitlist = () => call<LaunchMe>('/api/cm/launch/me', { method: 'DELETE' })
export const login = (email: string, password: string) => send<Me | TwoFAChallenge>('POST', '/api/auth/login', { email, password })
export const register = (name: string, email: string, password: string) =>
  send<Me>('POST', '/api/auth/register', { name, email, password, account_type: 'perso', invites: [] })
export const googleLogin = (credential: string) => send<Me | TwoFAChallenge>('POST', '/api/auth/google', { credential })
export const totpLogin = (challenge: string, code: string, recovery = false) =>
  send<Me>('POST', recovery ? '/api/auth/2fa/login/recovery' : '/api/auth/2fa/login/totp', { challenge, code })
export const forgotPassword = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
export const logout = () => send<{ ok: boolean }>('POST', '/api/auth/logout', {})
/** « Supprimer mon compte » : mot de passe d'un compte à mot de passe, rien pour Google ou Apple. Erreur : ApiError, à
 *  lire par `deletionErrorOutcome` de core/account-deletion.ts. */
export const deleteAccount = (password?: string) =>
  send<AccountDeleted>('DELETE', '/api/auth/me', password ? { password } : undefined)
export const publicConfig = () => getPublic<PublicConfig>('/api/cm/public-config')

// cm
export const getConfig = () => call<Config>('/api/cm/config')
export const getSpaces = () => call<Space[]>('/api/cm/spaces')
export type Order = 'asc' | 'desc'
/** Recherche et tri faits par l'API (jamais en mémoire côté navigateur). */
export interface ListOpts { q?: string; sort?: string; order?: Order }
// Mesure d'audience : une liste relue termine une connexion de réseau commencée dans l'app (lib/analytics.ts).
export const getAccounts = (s: ScopeArg, opts: ListOpts = {}) =>
  call<Account[]>(`/api/cm/accounts${q(s, { ...opts })}`).then(list => { comptesVus(list); return publishableAccounts(list) })
export const syncAccount = (org: number | null, a: Account) => send<Account>('POST', `/api/cm/accounts/${a.platform}/${a.id}/sync${q(org)}`)
export const getOverview = (s: ScopeArg, days: number) => call<Overview>(`/api/cm/overview${q(s, { days })}`)
export const getVideos = (s: ScopeArg, opts: { platform?: string; sort?: string; order?: Order; limit?: number; days?: number }) =>
  call<Video[]>(`/api/cm/videos${q(s, opts)}`)
export const getPosts = (s: ScopeArg, start: Date, end: Date, opts: { q?: string; status?: 'upcoming' | 'published' | 'failed' | 'inbox' | 'action'; order?: Order; limit?: number } = {}) =>
  call<Post[]>(`/api/cm/posts${q(s, { start: start.toISOString(), end: end.toISOString(), ...opts })}`)
export const getVideosPage = (s: ScopeArg, opts: { platform?: string; sort?: string; order?: Order; q?: string; limit?: number; cursor?: string | null }) =>
  callPage<Video>(`/api/cm/videos${q(s, { ...opts, cursor: opts.cursor || undefined })}`)
/** `predictions` : joint la prévision de chaque publication qui en a une (`forecast`, bouton « Prévisions »). */
export const getCalendar = (s: ScopeArg, start: Date, end: Date, search?: string, predictions?: boolean) =>
  call<Calendar>(`/api/cm/calendar${q(s, { start: start.toISOString(), end: end.toISOString(), ...(search ? { q: search } : {}), ...(predictions ? { predictions: 1 } : {}) })}`)
export const getStats = (s: ScopeArg, days: number, opts: ListOpts = {}) => call<DetailedStats>(`/api/cm/stats${q(s, { days, ...opts })}`)

// Groupes de comptes
type GroupBody = {
  name?: string; color?: GroupColor; description?: string; accounts?: { platform: Platform; account_id: number }[]
  /** Adresse https d'une image, ou null pour revenir à la photo du premier compte. */
  avatar_url?: string | null
}
export const getGroups = (org: number | null) => call<Group[]>(`/api/cm/groups${q(org)}`)
/** Tous mes groupes et ceux partagés avec moi, chacun avec son tiroir (org_id : null = à moi, -N). */
export const getAllGroups = () => call<(Group & { org_id: number | null })[]>('/api/cm/groups?scope=all')
export const createGroup = (org: number | null, body: GroupBody) => send<Group>('POST', '/api/cm/groups', { org_id: org, ...body })
export const updateGroup = (org: number | null, id: number, body: GroupBody) => send<Group>('PATCH', `/api/cm/groups/${id}${q(org)}`, body)
export const deleteGroup = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}${q(org)}`)
/** « Ajouter à un groupe » en lot (page Comptes) : groupe existant ou nouveau (par son nom), un résultat par compte. */
export type GroupAddStatus = 'added' | 'already' | 'not_yours' | 'not_found' | 'full'
export interface GroupAddResult {
  group: Group & { org_id?: number | null; can_share?: boolean; can_rename?: boolean }; created: boolean
  results: { platform: Platform; account_id: number; status: GroupAddStatus }[]; counts: Record<GroupAddStatus, number>
}
export const addAccountsToGroup = (org: number | null, target: { group_id: number } | { group_name: string }, accounts: { platform: Platform; account_id: number }[]) =>
  send<GroupAddResult>('POST', `/api/cm/groups/add-accounts${q(org)}`, { ...target, accounts })
/** Question « Supprimer et publier ? » posée quand le dépôt demande de retirer des médias déjà publiés. */
export type RotationAsk = (q: RotationQuestion) => Promise<boolean>
/** Création d'une publication ; `ask` : accord demandé sur un 409 rotation_required avant de renvoyer la requête. */
export const createPost = (body: object, ask?: RotationAsk) => withRotationConsent(confirm => send<{ post_id: number; part_size?: number; part_count?: number; ready?: boolean
  /** Carrousel : nombre de morceaux de chaque élément (PUT /posts/{id}/items/{index}/parts/{n}). */
  items?: { index: number; part_count: number }[] }>('POST', '/api/cm/posts', withRotationBody(body, confirm)), ask)
export const submitPost = (id: number) => send<Post>('POST', `/api/cm/posts/${id}/submit`)
/** Annule ce qui n'est pas encore parti. `onlyTargets` : seulement ces cibles (celles que la personne a confirmées) ;
 *  `deleted` : plus rien n'est à venir, le fichier est effacé. */
export const deletePost = (id: number, onlyTargets?: readonly number[]) =>
  send<{ ok: boolean; deleted?: boolean }>('DELETE', `/api/cm/posts/${id}${onlyTargets ? `?only_targets=${onlyTargets.join(',')}` : ''}`)
/** `others` : autres cibles du même post qui reçoivent les mêmes changements (texte, titre, miniature, heure). */
export const patchTarget = (id: number, body: { scheduled_at?: string; options?: Record<string, unknown>; others?: number[] }) =>
  send<Target & { others?: AppliedOther[] }>('PATCH', `/api/cm/targets/${id}`, body)
export const publishNow = (id: number) => send<Target>('POST', `/api/cm/targets/${id}/publish-now`)
export const cancelTarget = (id: number) => send<Target>('POST', `/api/cm/targets/${id}/cancel`)
/** Supprimer une publication en ligne : retirée du calendrier seulement (elle reste en ligne chez la plateforme). */
export interface RemovedOnline { platform: string }
export const removePublished = (targetId: number) => send<RemovedOnline>('DELETE', `/api/cm/targets/${targetId}/published`)
export const removeVideo = (videoId: number) => send<RemovedOnline>('DELETE', `/api/cm/videos/${videoId}`)
export const getPost = (id: number) => call<Post>(`/api/cm/posts/${id}`)
// Brouillons : publication prête dont les cibles restent DRAFT (rien ne part tant qu'on ne la programme pas).
/** Programmée → brouillon (`onlyTargets` : seulement ces cibles). */
export const holdPost = (id: number, onlyTargets?: readonly number[]) =>
  send<Post>('POST', `/api/cm/posts/${id}/hold${onlyTargets ? `?only_targets=${onlyTargets.join(',')}` : ''}`)
/** Brouillon → programmée : à `scheduled_at`, ou tout de suite (`now`), sinon chaque cible garde son heure future. */
export const scheduleDraft = (id: number, body: { scheduled_at?: string; now?: boolean }) => send<Post>('POST', `/api/cm/posts/${id}/schedule`, body)
export const getDrafts = (s: ScopeArg) => call<{ items: Post[] }>(`/api/cm/drafts${q(s)}`)
export const getDraftCount = (s: ScopeArg) => call<{ n: number }>(`/api/cm/drafts/count${q(s)}`)
/** Lien signé (10 min) d'un fichier : principal (`video`, quelle que soit la nature), miniature, ou diapo `index`. */
export const downloadLink = (id: number, kind: 'video' | 'thumbnail' | 'item', index?: number) =>
  send<{ url: string }>('POST', `/api/cm/posts/${id}/download-link?kind=${kind}${kind === 'item' ? `&index=${index ?? 0}` : ''}`)
export const patchPost = (id: number, body: { rights?: Rights; rights_note?: string }) => send<Post>('PATCH', `/api/cm/posts/${id}`, body)
export const setYoutubeAccount = (org: number | null, id: number, body: { public_domain_only: boolean }) =>
  send<Account>('PATCH', `/api/cm/accounts/youtube/${id}${q(org)}`, body)
export const retryTarget = (id: number) => send<Target>('POST', `/api/cm/targets/${id}/retry`, {})
/** Brouillon TikTok publié à la main dans l'app (lien facultatif). */
export const markPublished = (id: number, url?: string) => send<Target>('POST', `/api/cm/targets/${id}/published`, url ? { url } : {})
/** Publiée à la main (prévue, ratée ou brouillon) : ne partira plus. */
export const publishedByHand = (id: number, url?: string) => send<Target>('POST', `/api/cm/targets/${id}/published-by-hand`, url ? { url } : {})
/** Lien d'une publication publiée, corrigé (vide = retiré). */
export const fixLink = (id: number, url: string) => send<Target>('PUT', `/api/cm/targets/${id}/link`, { url })
/** Brouillon TikTok supprimé dans l'app : renvoyé (même vidéo, même légende). */
export const resendDraft = (id: number) => send<Target>('POST', `/api/cm/targets/${id}/resend-draft`)
/** Sous-titres YouTube d'une langue retirés de la vidéo (l'app ne fait que les retirer ; l'ajout se fait sur le site). */
export const deleteCaptions = (targetId: number, language: string) => send<Target>('DELETE', targetCaptionsPath(targetId, language))
/** Vidéo d'une publication envoyée de nouveau : PUT /posts/{id}/video, morceaux, puis validation. `replace` : remplace une
 *  vidéo encore présente, refusé (409 `already_released`) dès qu'une cible est partie ; sinon redépôt d'un fichier
 *  retiré du stockage. `onProgress` : part envoyée, de 0 à 1. */
export async function uploadPostVideo(postId: number, file: { uri: string; size: number },
  o: { replace?: boolean; ask?: RotationAsk; onProgress?: (p: number) => void } = {}): Promise<Post> {
  const plan = await withRotationConsent(confirm => send<{ part_size: number; part_count: number }>('PUT', `/api/cm/posts/${postId}/video`,
    withRotationBody({ video_size: file.size, ...(o.replace ? { replace: true } : {}) }, confirm)), o.ask)
  const handle = new File(file.uri).open()
  try {
    for (const p of partPlan(file.size, plan.part_size)) {
      handle.offset = p.start
      await putBytes(`/api/cm/posts/${postId}/video/parts/${p.index}`, await handle.readBytes(p.length))
      o.onProgress?.((p.index + 1) / plan.part_count)
    }
  } finally {
    handle.close()
  }
  return send<Post>('POST', `/api/cm/posts/${postId}/video/complete`)
}

// Connexion des comptes
export const startOAuth = (platform: Platform, org: number | null) => {
  // Mesure d'audience : début de la connexion d'un réseau ; adresse d'autorisation refusée = échec (lib/analytics.ts).
  connexionDebut(platform)
  return send<{ authorize_url: string }>('POST', oauthPath(platform, 'start'), platformDef(platform).oauth === 'meta' ? { org_id: org } : { org_id: org, app: 'cm' })
    .catch(e => { connexionEchec(platform, e); throw e })
}
/** Ouvre l'autorisation de la plateforme dans le navigateur du téléphone, connecté d'abord au compte de
 * l'app (lien à usage unique) : sinon la page de retour du site échoue si le navigateur est connecté à
 * un autre compte Chapote, ou à aucun. */
export async function openAuthorize(authorizeUrl: string) {
  let url = authorizeUrl
  try {
    const { path } = await send<{ path: string }>('POST', '/api/cm/mobile/web-link', { next: authorizeUrl })
    url = `${API_URL}${path}`
  } catch { /* serveur pas encore à jour : ancienne ouverture directe */ }
  await WebBrowser.openBrowserAsync(url)
}
/** Échange du code dans l'app (TikTok, YouTube, Instagram, Threads, LinkedIn). Pages Facebook : jamais ici, la page
 *  web de cm.chapote.fr termine la connexion (choix des Pages). */
export const exchangeOAuth = (platform: Platform, code: string, state: string) =>
  send<{ account: unknown; org_id: number | null }>('POST',
    oauthPath(platform, 'exchange'), { code, state })
/** Connexion Instagram ou Threads refusée pendant la phase de test : erreur du retour et pseudo envoyés aux admins. */
export const reportTesterFailure = (platform: TesterPlatform, body: TesterFailureBody) =>
  send<TesterFailureResult>('POST', testerFailurePath(platform), body)
export const addRoutineAccount = (org: number | null, username: string) =>
  send<Account>('POST', '/api/cm/instagram/routine-accounts', { org_id: org, username })
export const disconnect = (org: number | null, a: Account) => {
  const d = platformDef(a.platform).disconnect
  return send<{ ok: boolean; warning: string | null }>('DELETE', `${d.path(a.id)}${d.withOrg ? q(org) : ''}`)
}
export const creatorInfo = (accountId: number) => call<CreatorInfo>(`/api/tiktok/accounts/${accountId}/creator-info`)

// Bibliothèque : dossiers Google Drive partagés avec le robot de Chapote
export interface Source {
  id: number; provider: 'gdrive'; folder_id: string; name: string | null; url: string
  role: 'reader' | 'writer' | null; can_organize: boolean; can_upload?: boolean | null; shared_by: string | null; verified: boolean
  group_id: number | null; move_published: boolean; last_scan_at: string | null; last_error: string | null
  videos: number; new: number; created_at: string; scan?: { ok: boolean; videos?: number; added?: number; error?: string }
  auto_drafts?: boolean; recipe?: Recipe | null
}

// Brouillons automatiques (recette par dossier)
export type DatePattern = 'ymd_hm' | 'ymd' | 'dmy_hm' | 'dmy' | 'compact' | 'none'
export interface Recipe {
  version: 1
  account: { from: 'source' | 'folder'; level: number; map: Record<string, string[]> }
  when: { pattern: DatePattern; default_time: string; timezone: string }
  title: { from: 'folder' | 'file' | 'txt_first_line' }
  caption: { from: 'txt' | 'none' }
  cover: { from: 'image' | 'none' }
}
export interface RecipeExample {
  asset_id: number; path: string; accounts: string[]; folder: string | null; scheduled_at: string | null
  when_from: 'path' | 'date' | null; title: string; caption: string | null; cover: boolean
}
export interface Analysis {
  engine: 'gemini' | 'regles'; recipe: Recipe; explanation: string | null; examples: RecipeExample[]; folders: Record<'1' | '2' | '3', string[]>
  accounts: { key: string; name: string }[]; groups: { key: string; name: string }[]; patterns: Record<DatePattern, string>; videos: number
}
export interface Proposal {
  id: number; status: 'open' | 'used' | 'dismissed'; title: string | null; caption: string | null
  scheduled_at: string | null; when_from: 'path' | 'date' | null
  accounts: { key: string; name: string | null; platform: Platform }[]; asset: Asset | null; created_at: string
  /** Réglages par compte (« tiktok:12 » -> options de l'API), préparés par l'assistant. */
  options?: Record<string, Record<string, unknown>> | null; origin?: string | null
}
/** « Lancer la programmation » d'un brouillon de l'assistant : le lien signé, mêmes vérifications qu'à la main. */
export const launchProposal = (id: number, s: string) => send<{ post_id?: number; id?: number }>('POST', `/api/cm/proposals/${id}/launch`, { s })
/** Jeton court de l'assistant « mes données » (null : accord IA pas donné, le bot reste en mode public). */
export async function assistantToken(): Promise<{ token: string; aliases: Record<string, string> } | null> {
  try {
    const r = await fetch(`${API_URL}/api/cm/assistant/token`, { credentials: 'omit', headers: await authHeaders() })
    if (r.status !== 200) return null
    return await r.json() as { token: string; aliases: Record<string, string> }
  } catch { return null }
}
export const analyzeSource = (org: number | null, id: number) => send<Analysis>('POST', `/api/cm/sources/${id}/analyze${q(org)}`)
export const previewRecipe = (org: number | null, id: number, recipe: Recipe) =>
  send<{ recipe: Recipe; examples: RecipeExample[] }>('POST', `/api/cm/sources/${id}/recipe/preview${q(org)}`, { recipe })
export const saveRecipe = (org: number | null, id: number, recipe: Recipe, auto_drafts: boolean, backlog: boolean) =>
  send<{ source: Source; proposed: number }>('PUT', `/api/cm/sources/${id}/recipe${q(org)}`, { recipe, auto_drafts, backlog })
export const getProposalsPage = (s: ScopeArg, cursor?: string | null) =>
  callPage<Proposal>(`/api/cm/proposals${q(s, { limit: 30, cursor: cursor || undefined })}`)
export const getProposalCount = (s: ScopeArg) => call<{ open: number; by_group?: Record<string, number> }>(`/api/cm/proposals/count${q(s)}`)
export const getProposal = (org: number | null, id: number) => call<Proposal>(`/api/cm/proposals/${id}${q(org)}`)
export const archiveProposals = (s: ScopeArg, sourceId?: number) =>
  send<{ archived: number }>('POST', `/api/cm/proposals/archive${q(s)}`, { source_id: sourceId ?? null })
export const dismissProposal = (org: number | null, id: number) => send<{ ok: boolean }>('POST', `/api/cm/proposals/${id}/dismiss${q(org)}`)
export interface Asset {
  id: number; source_id: number; source_name: string | null; group_id: number | null; name: string; title: string
  caption: string | null; caption_from: 'txt' | 'user' | null; folder: string | null; mime_type: string | null
  size: number | null; duration_sec: number | null; width: number | null; height: number | null
  drive_created_at: string | null; thumbnail: string | null; drive_url: string; removed: boolean; has_cover?: boolean; kind?: 'published' | 'routine' | 'reserve' | 'waiting' | null; ref?: string | null; links?: Partial<Record<Platform, string>>; folder_url?: string | null; stream?: string
  moved_published: boolean; scheduled: number; published: number; last_published_at: string | null
}
export type AssetState = 'all' | 'new' | 'used'
// Drive d'archivage des publications de l'outil (connexion Google « drive.file »)
export type DriveArchive = { oauth_enabled: boolean; connected: boolean; email: string | null; error: string | null; folder_url: string | null; folder_name: string }
export const getDriveArchive = (org: number | null) => call<DriveArchive>(`/api/cm/drive/archive${q(org)}`)
export const startDriveOAuth = (org: number | null, name?: string) =>
  send<{ authorize_url: string }>('POST', '/api/cm/drive/oauth/start', name ? { org_id: org, name } : { org_id: org })
export const exchangeDriveOAuth = (code: string, state: string) =>
  send<DriveArchive & { org_id: number | null }>('POST', '/api/cm/drive/oauth/exchange', { code, state })
export const disconnectDriveArchive = (org: number | null) => send<DriveArchive>('DELETE', `/api/cm/drive/archive${q(org)}`)
export const getRobot = () => call<{ enabled: boolean; email: string | null }>('/api/cm/library/robot')
export const getSources = (org: number | null) => call<Source[]>(`/api/cm/sources${q(org)}`)
export const addSource = (org: number | null, url: string, group_id: number | null) =>
  send<Source>('POST', '/api/cm/sources', { org_id: org, url, group_id })
export const patchSource = (org: number | null, id: number, body: { group_id?: number; clear_group?: boolean; move_published?: boolean }) =>
  send<Source>('PATCH', `/api/cm/sources/${id}${q(org)}`, body)
export const scanSource = (org: number | null, id: number) => send<Source>('POST', `/api/cm/sources/${id}/scan${q(org)}`)
export const removeSource = (org: number | null, id: number) => send<{ ok: boolean; hint: string }>('DELETE', `/api/cm/sources/${id}${q(org)}`)
/** Sous-dossiers d'un dossier relié (vue « comme dans le Drive »). `path` vide : la racine du dossier relié. */
export interface FolderView { source_id: number; name: string | null; path: string; videos: number; folders: { name: string; path: string; videos: number }[] }
export const getFolders = (org: number | null, sourceId: number, path: string) =>
  call<FolderView>(`/api/cm/sources/${sourceId}/folders${q(org, { path: path || undefined })}`)
/** Espaces de la personne qui ont des vidéos (bibliothèque vide dans l'espace affiché). */
/** `folder` : vidéos posées directement dans ce sous-dossier (« / » = à la racine du dossier relié). */
export const getAssetsPage = (org: number | null, opts: { source_id?: number; state?: AssetState; q?: string; sort?: string; order?: Order; limit?: number; cursor?: string | null; folder?: string }) =>
  callPage<Asset>(`/api/cm/assets${q(org, { ...opts, cursor: opts.cursor || undefined })}`)
export const getAsset = (org: number | null, id: number) => call<Asset>(`/api/cm/assets/${id}${q(org)}`)
export const patchAsset = (org: number | null, id: number, body: { title?: string; caption?: string }) =>
  send<Asset>('PATCH', `/api/cm/assets/${id}${q(org)}`, body)
export interface Identities { account_email: string; identities: { id: number; email: string; created_at: string }[] }
export const getIdentities = () => call<Identities>('/api/cm/google-identities')
export const addIdentity = (credential: string) => send<Identities>('POST', '/api/cm/google-identities', { credential })
export const removeIdentity = (id: number) => send<Identities>('DELETE', `/api/cm/google-identities/${id}`)

// Transferts de comptes
export interface Transfer { id: number; platform: Platform; account_id: number; account_name: string | null; to_email: string; from: string | null; status: string; expires_at: string; created_at: string }
export const transferAccount = (org: number | null, a: Account, body: { to_email: string }) =>
  send<{ pending: boolean; message: string }>('POST', `/api/cm/accounts/${a.platform}/${a.id}/transfer`, { org_id: org, ...body })
export const getTransfers = () => call<{ incoming: Transfer[]; outgoing: Transfer[] }>('/api/cm/transfers')
export const acceptTransfer = (id: number, org_id: number | null) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/transfers/${id}/accept`, { org_id })
export const declineTransfer = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/transfers/${id}/decline`)
export const cancelTransfer = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/transfers/${id}`)
// Demande de reprise d'un compte relié ailleurs : l'espace actuel accepte ou refuse ; sinon réclamation au support.
export interface AccountRequest {
  id: number; platform: Platform; account_id: number; account_name: string | null; message: string | null
  status: 'pending' | 'accepted' | 'declined' | 'cancelled' | 'expired'; disputed: boolean; can_dispute: boolean
  expires_at: string; created_at: string; requester?: { name: string | null; email: string | null }
}
export const getAccountRequests = () => call<{ incoming: AccountRequest[]; outgoing: AccountRequest[] }>('/api/cm/account-requests')
export const requestAccount = (claim_token: string, org_id: number | null, message?: string) =>
  send<{ request: AccountRequest; message: string }>('POST', '/api/cm/account-requests', { claim_token, org_id, message: message || undefined })
export const acceptAccountRequest = (id: number) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/account-requests/${id}/accept`)
export const declineAccountRequest = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/account-requests/${id}/decline`)
export const cancelAccountRequest = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/account-requests/${id}`)
export const disputeAccountRequest = (id: number, message: string) => send<{ ok: boolean; message: string }>('POST', `/api/cm/account-requests/${id}/dispute`, { message })

// Boîte de réception (commentaires, mot-clé, messages Instagram et Messenger des Pages Facebook)
export interface InboxAccount {
  platform: Platform; id: number; name: string | null; new: number; read: boolean; reply: boolean; hide: boolean
  private_reply: boolean; messages: boolean; source: 'api' | 'routine' | null; notice: string | null
}
export type CommentStatus = 'new' | 'replied' | 'hidden' | 'ignored' | 'contacted'
export interface Comment {
  id: number; platform: Platform; account_id: number; account_name: string | null; media_id: string | null
  video_title: string | null; video_url: string | null; external_id: string; parent_id: string | null
  author: string | null; text: string | null; like_count: number | null; published_at: string | null
  status: CommentStatus; reply_text: string | null; replied_at: string | null; private_replied_at: string | null
  pending: 'reply' | 'hide' | 'private_reply' | null; error: string | null; profile_url: string | null; dm_url: string | null
  count?: number; can_private_reply?: boolean; video_id?: number | null; video_thumb?: string | null
  /** « Traité MCP » : traité par un agent (jeton de service ou client MCP), indépendant de `status` (« Traité
   *  interface », changé seulement par une personne ou par cm). null : pas encore ; absent : serveur plus ancien. */
  agent?: CommentAgent | null
  /** Références de la publication du commentaire ({clé: valeur}). */
  video_refs?: Record<string, string | null>
  /** Règle de mot-clé qui concerne ce commentaire et son état (will_send, queued, sent, missing_reference:<clé>…). */
  keyword?: { rule_id: number; state: string } | null
  /** Liste « À contacter » d'une règle (GET /inbox/keyword?rule_id=) : message prêt à envoyer, rendu par le serveur
   *  (pseudo, références) ; missing_refs : références sans valeur, rien ne peut partir (ni copie, ni réponse privée). */
  message?: string | null; missing_refs?: string[]
}
/** « Traité MCP » d'un commentaire : type et libellés communs (../core/references.ts). */
export type { AgentAction, CommentAgent } from '../core/references.ts'
export interface Conversation { id: string; with: string | null; with_id: string | null; updated_at: string | null; last: string | null; last_from_me: boolean }
export interface DmMessage { id: string; text: string | null; at: string | null; from_me: boolean; from: string | null }
export const getInboxAccounts = (s: ScopeArg) => call<InboxAccount[]>(`/api/cm/inbox/accounts${q(s)}`)
export const getCommentsPage = (s: ScopeArg, opts: { status?: string; q?: string; sort?: string; order?: Order; cursor?: string | null; videos?: string }) =>
  callPage<Comment>(`/api/cm/inbox/comments${q(s, { ...opts, limit: 30, cursor: opts.cursor || undefined })}`)
export const syncInbox = (org: number | null) => send<{ comments: number; notices: string[] }>('POST', `/api/cm/inbox/sync${q(org)}`)
export const commentAction = (org: number | null, id: number, action: 'reply' | 'hide' | 'private-reply' | 'ignore' | 'contacted' | 'reopen', text?: string) =>
  send<Comment>('POST', `/api/cm/comments/${id}/${action}${q(org)}`, text ? { text } : undefined)
export const getKeyword = (s: ScopeArg, word: string) => call<Comment[]>(`/api/cm/inbox/keyword${q(s, { word })}`)
export const getRulePeople = (org: number | null, rule_id: number) => call<Comment[]>(`/api/cm/inbox/keyword${q(org, { rule_id })}`)
// Réponses automatiques par mot-clé (comme cm/src/api.ts) : variantes tirées au hasard, une fois par personne ;
// comptes et groupes visés toujours choisis ; can_edit = permission « mots-clés » sur tout ce qu'elle vise.
export interface KeywordRule {
  id: number; words: string[]; messages: string[]; public_replies: string[]; public_replies_new: string[]
  accounts: string[]; groups: number[]; auto: boolean; sent: number; failed: number; last_sent_at: string | null
  created_at: string | null; can_edit: boolean
  /** Réglages du site (absents : serveur plus ancien) : « exact » = le commentaire n'est que le mot ; étiquettes qui
   *  déclenchent aussi la règle (mots alors facultatifs) ; une fois par personne et par publication ; clés de
   *  références citées par les messages ({url_music}). L'app ne les modifie pas (règle en lecture seule, ruleWebOnly). */
  match?: 'word' | 'exact'; flags?: string[]; per_post?: boolean; references?: string[]
  /** Ce qui déclenche la règle (absent : les commentaires seulement, ../core/keyword-targets.ts → ruleTriggers). */
  triggers?: string[]
}
/** `messages` facultatif : une règle peut ne répondre qu'en public ; `triggers` absent d'une modification : gardés. */
export type KeywordRuleIn = Pick<KeywordRule, 'words' | 'public_replies' | 'public_replies_new' | 'auto' | 'accounts' | 'groups'>
  & { messages?: string[]; triggers?: KeywordTrigger[] }
export interface KeywordSend { id: number; author: string | null; comment_id: number | null; comment: string | null; account: string; sent_at: string; error: string | null; first_contact: boolean | null
  /** Absent : commentaire. */
  trigger?: KeywordTrigger }
export const getKeywordRules = (org: number | null) => call<KeywordRule[]>(`/api/cm/inbox/keyword-rules${q(org)}`)
export const getKeywordTargets = (org: number | null) => call<KeywordTargets>(`/api/cm/inbox/keyword-targets${q(org)}`)
export const createKeywordRule = (org: number | null, body: KeywordRuleIn) => send<KeywordRule>('POST', `/api/cm/inbox/keyword-rules${q(org)}`, body)
export const updateKeywordRule = (org: number | null, id: number, body: Partial<KeywordRuleIn>) =>
  send<KeywordRule>('PATCH', `/api/cm/inbox/keyword-rules/${id}${q(org)}`, body)
export const deleteKeywordRule = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/inbox/keyword-rules/${id}${q(org)}`)
export const getKeywordSends = (org: number | null, id: number) => call<KeywordSend[]>(`/api/cm/inbox/keyword-rules/${id}/sends${q(org)}`)
export const getRefSlots = (org: number | null, query: RefSlotsQuery) => call<RefSlots>(refSlotsPath({ ...query, org_id: org }))
/** Une liste vide n'est pas envoyée : le serveur la refuse (422). */
export const putRefValues = async (org: number | null, items: RefValueItem[]): Promise<RefValueResult[]> =>
  items.length ? send<RefValueResult[]>('PUT', REF_VALUES_PATH, { org_id: org, items }) : []
/** Messages privés : Instagram (par défaut) ou Messenger d'une Page Facebook (capacité `dm` du registre partagé). */
export type DmPlatform = PlatformWith<'dm'>
/** Messages d'Instagram par défaut : valeur par défaut du paramètre `platform` de l'API des messages, pas une règle
 *  d'affichage (même valeur dans cm/src/api.ts). */
export const DM_DEFAULT: DmPlatform = 'instagram'
export const DM_PLATFORMS = platformsWhere(d => d.dm) as DmPlatform[]
export const isDmPlatform = (p: Platform): p is DmPlatform => isPlatformWith(p, 'dm')
export const getConversations = (org: number | null, accountId: number, platform: DmPlatform = DM_DEFAULT) =>
  call<Conversation[]>(`/api/cm/inbox/conversations${q(org, { platform, account_id: accountId })}`)
export const getConversation = (org: number | null, accountId: number, id: string, platform: DmPlatform = DM_DEFAULT) =>
  call<{ messages: DmMessage[]; can_write: boolean; seen_at?: number | null }>(`/api/cm/inbox/conversations/${encodeURIComponent(id)}${q(org, { platform, account_id: accountId })}`)
/** Le dernier message envoyé (le plus récent « à moi ») a-t-il été lu ? (accusé de lecture Instagram) */
export function seenId(messages: DmMessage[], seenAt?: number | null): string | null {
  const mine = messages[0]       // du plus récent au plus ancien : « Vu » seulement si le dernier message est le mien
  if (!mine?.from_me || !seenAt || !mine.at) return null
  return Date.parse(mine.at.replace(/\+0000$/, 'Z')) / 1000 <= seenAt + 1 ? mine.id : null
}
/** Notifications (même liste que la cloche du site) : 50 dernières, lues ou non. */
export type NotifKind = 'published' | 'failed' | 'draft' | 'manual' | 'comments' | 'messages' | 'storage' | 'reconnect' | 'drafts_ready' | 'new_login' | 'invitation' | 'beta_signup' | 'protocut' | 'chain' | 'keyword_blocked' | 'paused' | 'meta_tester'
export interface Notif {
  id: number; kind: NotifKind; title: string; body: string | null; read: boolean; created_at: string
  state?: NotifState
  closed_at?: string | null
  /** `links` : brut du serveur, à lire par `notifLinks` (filtre des adresses). */
  data: { link?: string; platform?: Platform; post_id?: number; comment_id?: number; account_id?: number; video_id?: number; type?: string
    links?: Pick<NotifLink, 'label' | 'url'>[] }
}
export const getNotifications = () => call<{ items: Notif[]; unread: number }>('/api/cm/notifications')
export const readNotifications = (ids?: number[]) => send<{ ok: boolean; unread: number }>('POST', '/api/cm/notifications/read', ids ? { ids } : {})
/** Compteur de l'onglet Commentaires ; `off` = réglages de notifications coupés sur ce téléphone. */
export const getUnread = (off?: string[]) =>
  call<{ comments: number; messages: number; total: number }>(`/api/cm/inbox/unread${off && off.length ? `?off=${encodeURIComponent(off.join(','))}` : ''}`)
export const markMessagesSeen = (accountId?: number) =>
  send<{ ok: boolean }>('POST', `/api/cm/inbox/messages/seen${accountId != null ? `?account_id=${accountId}` : ''}`)
/** Attente longue (25 s) : rend dès qu'un message privé arrive sur le compte (webhook Meta). */
export const waitDm = (org: number | null, accountId: number, since: number, platform: DmPlatform = DM_DEFAULT) =>
  call<{ at: number; changed: boolean }>(`/api/cm/inbox/wait${q(org, { platform, account_id: accountId, since })}`)
export const sendDm = (org: number | null, accountId: number, id: string, recipient_id: string, text: string, platform: DmPlatform = DM_DEFAULT) =>
  send<{ ok: boolean }>('POST', `/api/cm/inbox/conversations/${encodeURIComponent(id)}/send${q(org, { platform, account_id: accountId })}`, { recipient_id, text })

// Fiche vidéo (la même vidéo sur chaque plateforme)
export interface SheetVideo extends Video { embed: string | null; comments_stored: number }
export interface VideoSheet {
  id: number; title: string | null; caption: string | null; post_id: number | null; videos: SheetVideo[]
  totals: { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null }
  asset: Asset | null
}
export const getVideoSheet = (org: number | null, id: number) => call<VideoSheet>(`/api/cm/videos/${id}/sheet${q(org)}`)

// Périmètre (docs/CM_ROUTINES.md §10) : droits par compte, invitations, partage par groupe, espace perso.
export interface Capability { key: string; platform: Platform; id: number; org_id: number | null; role: CmRole; owner: string | null; mine: boolean }
export const getCapabilities = () => call<{ can_publish_any: boolean; accounts: Capability[] }>('/api/cm/me/capabilities')
export interface Invitation {
  id: number; group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string
  group_avatar_url?: string | null; group_description?: string | null
  owner: string | null; invited_by: string | null; accounts: number | { platform: Platform; id: number; name?: string | null }[]; created_at: string
  /** Adresse pas encore confirmée : accepter est refusé (on propose de renvoyer l'e-mail de confirmation). */
  needs_verification?: boolean
}
export const requestEmailVerification = () => send<{ ok?: boolean }>('POST', '/api/auth/verify-email/request', {})
export const getInvitations = () => call<Invitation[]>('/api/cm/invitations')
export const acceptInvitation = (id: number) => send<{ org_id: number }>('POST', `/api/cm/invitations/${id}/accept`)
export const declineInvitation = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/invitations/${id}/decline`)
/** Profil : nom de l'espace perso et apparence commune au site et à l'app (`prefs_rev` : numéro de l'apparence). */
export interface Profile { perso_name: string | null; palette?: 'warm' | 'ocean' | 'forest'; theme?: 'system' | 'light' | 'dark'; language?: 'system' | 'fr' | 'en'; prefs_rev?: number }
export const getProfile = () => call<Profile>('/api/cm/profile')
export const patchAppearance = (body: { palette?: Profile['palette']; theme?: Profile['theme']; language?: Profile['language'] }) => send<Profile>('PATCH', '/api/cm/profile', body)
/** Choix de l'app ouverte au lancement, commun au site et à l'app (PATCH partiel). */
export const getAppsPrefs = () => call<AppsPrefs>(profileAppsPath())
export const patchAppsPrefs = (body: Partial<AppsPrefs>) => send<AppsPrefs>('PATCH', profileAppsPath(), body)
/** Types indisponibles masqués dans la grille de Nouvelle publication : préférence du compte, commune au site et à
 *  l'app, rangée avec les préférences d'interface. */
export const getHideUnavailableKinds = () => call<unknown>(profileAppsPath()).then(hideUnavailableKinds)
export const saveHideUnavailableKinds = (hide: boolean) => send<unknown>('PATCH', profileAppsPath(), { hide_unavailable_kinds: hide })

// Inscription dans l'app : informations, conditions, âge minimum (api/src/routers/cm_mobile.py)
export interface Identity {
  done: boolean; first_name: string | null; last_name: string | null; birth_date: string | null
  terms_version: string | null; terms_current: string; terms_ok: boolean; min_age: number; blocked_until: string | null
  legal: { cgu: string; cgv: string; privacy: string }
}
export const getIdentity = () => call<Identity>('/api/cm/mobile/identity')
export const putIdentity = (body: { first_name: string; last_name: string; birth_date: string; accept_terms: boolean }) =>
  send<Identity>('PUT', '/api/cm/mobile/identity', body)

// Lien d'invitation à un groupe, à envoyer par message (api/src/routers/cm_invite_links.py)
export interface InviteLink { token: string; url: string; role: CmRole; role_label: string; expires_at: string; group_name: string }
export const createInviteLink = (org: number | null, groupId: number, role: CmRole) =>
  send<InviteLink>('POST', `/api/cm/groups/${groupId}/invite-link${q(org)}`, { role })
export const revokeInviteLinks = (org: number | null, groupId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${groupId}/invite-link${q(org)}`)
/** Jeton d'un lien collé (https://cm.chapote.fr/api/cm/join?t=…, chapotecm://join?t=…) ou du jeton seul. */
export function inviteToken(text: string): string | null {
  const t = text.trim()
  const m = /[?&]t=([A-Za-z0-9_-]{16,100})/.exec(t)
  if (m) return m[1]
  return /^[A-Za-z0-9_-]{16,100}$/.test(t) ? t : null
}

// Question courte au moment d'un abandon (api/src/routers/cm_mobile.py). Chaque avis part avec la version de
// l'app, son build, la mise à jour en cours et le téléphone (app-info.ts) ; le serveur ajoute la sienne.
export type AbandonReason = 'no_video' | 'too_complex' | 'when' | 'accounts' | 'other'
export const sendFeedback = (reason: AbandonReason, text?: string) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/feedback', { context: 'new_post_abandon', reason, text: text || undefined, client: appClient() })
/** « Donner mon avis » (Réglages → Aide et avis), comme sur le site : copie par e-mail à l'équipe. */
export const sendGeneralFeedback = (text: string) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/feedback', { context: 'general', text, client: appClient() })
/** Version de l'API (GET /api/version, ex. « v1.1.2 ») ; null si elle ne répond pas. */
export const getApiVersion = () => call<{ version: string }>('/api/version').then(r => r.version, () => null)

// Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md) : accord IA et permissions par compte. 404 = fonction éteinte.
export type AiKind = 'stats' | 'planning' | 'captions'
export interface AiConsent { enabled: boolean; stats: boolean; planning: boolean; captions: boolean; excluded_accounts: string[]; policy_version: string | null; provider: string | null }
export interface AiAccount {
  key: string; platform: Platform; alias: string; name: string | null; owner: boolean; role: CmRole; groups: string[]
  permissions: Record<AiKind, boolean> | null; excluded: boolean
}
export interface AiStatus {
  provider: string | null; policy_version: string; consent: AiConsent; active: boolean; needs_review: boolean
  old_enough: boolean; platforms: Platform[]; accounts: AiAccount[]
}
export const getAiStatus = () => call<AiStatus>('/api/cm/assistant/status')
/** L'assistant est-il proposé ? (sans erreur 404 quand il ne l'est pas ; même appel que le site). */
export const getAiPublic = () => call<{ enabled: boolean }>('/api/cm/assistant/public')
export const putAiConsent = (change: Partial<Pick<AiConsent, 'enabled' | AiKind | 'excluded_accounts'>> & { source?: 'mobile' }) =>
  send<AiStatus>('PUT', '/api/cm/assistant/consent', change)
export const putAiPermissions = (platform: Platform, id: number, perms: Record<AiKind, boolean>) =>
  send<AiStatus>('PUT', `/api/cm/assistant/accounts/${platform}/${id}/permissions`, perms)
export const eraseAiConversations = () => send<{ deleted: number }>('POST', '/api/cm/assistant/conversations/erase')

// Clés d'accès du compte (les mêmes que sur le site, liste dans /api/auth/2fa/status) : retirer.
export const deletePasskey = (id: number) => send<{ ok: boolean }>('DELETE', `/api/auth/2fa/webauthn/credentials/${id}`)

// Empreinte gérée par l'app (clé secrète dans la puce sécurisée) : à la place du code de double authentification.
export interface BioKey { id: number; name: string | null; created_at: string; last_used_at: string | null }
export const bioEnable = (name: string) => send<BioKey & { secret: string; recovery_codes: string[] | null }>('POST', '/api/cm/mobile/biometric/enable', { name })
export const getBioKeys = () => call<BioKey[]>('/api/cm/mobile/biometric/keys')
export const deleteBioKey = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/mobile/biometric/keys/${id}`)

