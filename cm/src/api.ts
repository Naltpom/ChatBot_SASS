import { getLang, t } from './i18n'
import { isAuthFlow } from './securite-logic'
import { webClient } from './version'
// Appels à l'API, sur la même origine (cm.chapote.fr) : /api/cm/... (planning, chiffres,
// Instagram), /api/tiktok/... et /api/youtube/... (comptes, options du créateur), /api/auth/...
// (compte partagé avec chapote.fr). Le cookie de session est posé par l'API (httpOnly).

// Types communs au site et à l'app : module partagé (src/core, copie de shared/cm-core).
import type { AccountStatus, GroupColor, MediaRemoved, Platform, RetentionDays, StorageInfo, StorageState } from './core/types.ts'
import { withRotationBody, withRotationConsent, type RotationQuestion } from './core/storage.ts'
import {
  oauthPath, platformDef, PLATFORM_IDS, PLATFORMS as PLATFORM_DEFS, PLATFORMS_HEADER, PLATFORMS_HEADER_VALUE, platformsWhere, type PlatformWith,
  type PostKind,
} from './core/platforms.ts'
import type { CommentFlag, ReplyMode } from './core/flags.ts'
import type { CommentAgent, RefKind } from './core/references.ts'
import type { KeywordTargets, KeywordTrigger } from './core/keyword-targets.ts'
import type { AppliedOther } from './core/apply-others.ts'
import { launcherPrefs, type AppsConfig, type AppsPrefs } from './core/apps.ts'
import { hideUnavailableKinds } from './core/post-kinds-prefs.ts'
import { profileAppsPath, targetCaptionsPath, twitchAccountsPath, twitchOAuthPath } from './core/api-paths.ts'
import type { TwitchAccounts, TwitchExchange } from './core/twitch.ts'
import type { LongUploads, YouTubeFeatures } from './core/youtube.ts'
import { publishableAccounts, type NetworkFeatures, type PostRight } from './core/networks.ts'
import { APPLE_LOGIN_PATH, appleLoginBody, ssoExtras, type PublicConfig, type SignupGuard, type SsoExtras } from './core/sso.ts'
import type { AccountDeleted } from './core/account-deletion.ts'
import { trialStatsPath, type TrialComparison } from './core/trial-compare.ts'
import type { PostMediaItem, PostPreviewImage } from './core/post-preview.ts'
import { cleanPath, track } from './analytics'
export type { AccountStatus, GroupColor, Platform, PostKind }
/** Les plateformes, dans l'ordre du registre commun (core/platforms.ts). */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
/** Noms affichés (« TikTok »), non traduits : registre commun. */
export const PLATFORM_LABEL = Object.fromEntries(PLATFORM_DEFS.map(d => [d.id, d.label])) as Record<Platform, string>

/** Adhésion à une app Chapote (un compte Chapote, une adhésion par app : cm, chapote, music…). */
export interface Membership { app: string; status: 'active' | 'waitlist' | 'blocked'; role: 'member' | 'admin' | 'service' }
/** `is_superadmin` : admin de cm (l'app de la requête), pas de chapote.fr ; `is_platform_owner` : propriétaire de la
 *  plateforme ; `app` : « cm » sur ce site. Champs récents facultatifs (API plus ancienne). */
export interface Me {
  id: number; email: string; name: string; avatar_url?: string | null; auth_source?: 'local' | 'google' | 'apple'; is_superadmin?: boolean; email_verified?: boolean
  app?: string; is_platform_owner?: boolean; memberships?: Membership[]
  nickname?: string | null; first_name?: string | null; last_name?: string | null; birth_date?: string | null
}
export interface TwoFAChallenge { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } }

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
export interface Video {
  id: number; platform: Platform; account_id: number; account_name: string | null; external_id: string
  title: string | null; url: string | null; thumbnail_url: string | null; published_at: string | null
  duration_sec: number | null; views: number | null; likes: number | null; comments: number | null
  shares: number | null; saves: number | null; via_chapote: boolean
}
/** Un jour : cumul (`views`, `followers`) et gain du jour (`*_gained`, calculé compte par compte : null le jour où un
 *  compte apparaît, abonnés négatifs possibles). */
export interface SeriesValues { views: number | null; followers: number | null; views_gained: number | null; followers_gained: number | null
  // Vidéos publiées : ce jour-là, et cumul depuis le début de la série (absent : plateforme sans vidéo sur la période).
  posts?: number | null; posts_gained?: number | null }
export interface SeriesPoint extends SeriesValues { day: string; by_platform: Partial<Record<Platform, SeriesValues>> }
export interface Overview {
  days: number
  totals: { views: number | null; followers: number | null; likes: number | null; views_gained: number | null; followers_gained?: number | null
    accounts: number; upcoming: number; published: number; failed_recent: number }
  series: SeriesPoint[]; accounts: Account[]; top_videos: Video[]
}
export type TargetStatus = 'DRAFT' | 'SCHEDULED' | 'DISPATCHING' | 'PUBLISHING' | 'AWAITING_ROUTINE' | 'ROUTINE_CLAIMED'
  | 'PUBLISHED' | 'INBOX' | 'FAILED' | 'CANCELLED' | 'MANUAL' | 'PAUSED'
export interface Target {
  id: number; post_id: number; platform: Platform; account_id: number; account_name: string | null
  scheduled_at: string; options: Record<string, unknown>; status: TargetStatus; external_id: string | null
  url: string | null; fail_reason: string | null; error_message: string | null; notice: string | null
  published_at: string | null; can_edit: boolean; can_retry: boolean; can_cancel?: boolean; is_draft?: boolean
  /** PATCH /targets/{id} accepté (pas encore partie, ou publiée sur une plateforme modifiable en ligne). */
  can_modify?: boolean
  /** À publier à la main : publication programmée coupée pour la plateforme (Administration → Diffusion). */
  is_manual?: boolean
}
export interface Post {
  id: number; org_id?: number | null; title: string; caption: string | null; file_name: string | null; video_size: number
  duration_sec: number | null; status: string; has_media: boolean; created_at: string; targets: Target[]
  rights?: Rights | null; rights_note?: string | null; rights_warning?: string | null
  kind?: PostKind; item_count?: number | null
  /** Brouillon : mis de côté le … (null : publication ordinaire). */
  draft_at?: string | null
  /** GET /posts/{id} : cibles sur des comptes que cette personne ne voit pas (tiroir partagé). */
  hidden_targets?: number
  /** Valeurs des références de la publication ({clé: valeur}), citées par les mots-clés ({url_music}). */
  references?: Record<string, string>
  /** Version d'essai Instagram : la publication principale (ses références valent pour celle-ci tant qu'elle n'a pas
   *  les siennes). */
  variant_of?: number | null
  has_cover?: boolean
  /** Vidéo de la bibliothèque ; `archive.video_id` : fichier principal archivé dans le Drive. */
  asset_id?: number | null; archive?: { video_id?: string | null } | null
  /** Fichier principal : type, et lisible sur le serveur, dans la bibliothèque ou dans le Drive. Diapos d'un carrousel
   *  (`items`) et miniature gardée en base (`preview`). Absents si l'API ne les rend pas : replis de core/post-preview.ts. */
  mime_type?: string | null; media_available?: boolean; items?: PostMediaItem[]; preview?: PostPreviewImage | null
  /** Fichier retiré du stockage et actions qui relisent le média (core/post-preview.ts, mediaRemovedState). */
  media_removed?: MediaRemoved | null; can_retry?: boolean | null; can_add_targets?: boolean | null; can_download?: boolean | null
  blocked_reason?: string | null
}
/** Fichiers d'une publication, lus avec la session : fichier principal (vidéo, image ou son), diapo, miniature. */
export const postMediaPath = (id: number) => `/api/cm/posts/${id}/video`
export const postItemPath = (id: number, index: number) => `/api/cm/posts/${id}/items/${index}`
export const postThumbnailPath = (id: number) => `/api/cm/posts/${id}/thumbnail`
/** Lien signé (10 minutes) d'un fichier lourd : le navigateur l'écrit sur le disque en flux, sans le garder en mémoire. */
export const postDownloadLink = (id: number, link: { kind: 'video' | 'item'; index?: number }) =>
  send<{ url: string }>('POST', `/api/cm/posts/${id}/download-link?kind=${link.kind}${link.index != null ? `&index=${link.index}` : ''}`)
/** Fichier lu en entier pour être enregistré ; `disposition` : en-tête Content-Disposition (nom proposé). */
export async function fetchFile(path: string): Promise<{ blob: Blob; disposition: string | null }> {
  let res: Response
  try {
    res = await fetch(path, { credentials: 'same-origin', headers: appHeaders() })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401) sessionLost?.()
  if (!res.ok) throw new ApiError(res.status, t('Erreur {status}', { status: res.status }))
  return { blob: await res.blob(), disposition: res.headers.get('Content-Disposition') }
}
export type Rights = 'public_domain' | 'protected' | 'unknown'
export const RIGHTS_LABEL: Record<Rights, string> = { public_domain: 'Domaine public', protected: 'Œuvre protégée', unknown: 'Droits inconnus' }
export const RIGHTS_WARNING = '⚠️ Œuvre protégée : risque de réclamation de droits d’auteur (Content ID, son coupé, vidéo bloquée).'
/** `references` : fusion (null efface une clé), à tout statut comme les droits. */
export const patchPost = (id: number, body: { rights?: Rights; rights_note?: string; references?: Record<string, string | null> }) =>
  send<Post>('PATCH', `/api/cm/posts/${id}`, body)
export const setYoutubeAccount = (org: number | null, id: number, body: { public_domain_only: boolean }) =>
  send<Account>('PATCH', `/api/cm/accounts/youtube/${id}${q(org)}`, body)
export type CmRole = 'admin' | 'editor' | 'viewer'
export type Retention = 'keep' | 'delete_after_publish' | 'delete_after_days'
export type { StorageState }
/** Réglages d'un Google Drive relié (premier stockage Drive repris à plat dans le résumé). */
interface DriveSettings {
  connected: boolean; email: string | null; folder_url?: string | null; quota_gb: number | null; drive_free_bytes: number | null
  retention: Retention | null; delete_after_days: number | null; max_quota_gb?: number | null
}
/** Stockage d'un tiroir (GET /api/cm/spaces → storage, GET /api/cm/drive/storage(s)) : `state`, `used_bytes`,
 *  `quota_bytes`… sont ceux du stockage Chapote (core/types.ts StorageInfo) ; ceux du Drive sont préfixés `drive_`. */
export interface Storage extends DriveSettings, Partial<Pick<StorageInfo, 'provider' | 'quota_bytes' | 'unlimited' | 'drive_available' | 'rotation_next' | 'rotation_after' | 'retention_days'>> {
  used_bytes: number; state: StorageState
  drive_state?: StorageState | null; drive_used_bytes?: number | null
  /** Tiroir partagé avec moi : sa place est l'affaire de son propriétaire. */
  not_needed?: boolean
}
/** Tiroir de comptes (GET /api/cm/spaces) : le mien (`org_id: null`), puis un par personne qui m'a partagé un groupe
 *  (`org_id: -N`, nom « Comptes de <nom> »). Règles communes : ./core/spaces.ts. */
export interface Space { org_id: number | null; name: string | null; role: string | null; cm_role?: CmRole; group_ids?: number[] | null; owner?: boolean; owner_name?: string | null; accounts?: number; storage?: Storage }
export const GROUP_COLORS: GroupColor[] = ['blue', 'sky', 'cyan', 'teal', 'emerald', 'green', 'lime', 'amber', 'orange', 'brown', 'red', 'rose', 'pink', 'purple', 'indigo', 'slate']
/** Groupe de comptes : appartient à une personne (`org_id` : null = à moi, -N = à la personne N), photo
 *  (`avatar_url`, par défaut celle du premier compte), titre et description. Règles communes : ./core/groups.ts. */
export interface Group {
  id: number; org_id?: number | null; name: string; color: GroupColor | null; accounts: { platform: Platform; id: number }[]
  avatar_url?: string | null; description?: string | null
  /** À moi ; sinon le nom de sa propriétaire. */
  mine?: boolean; owner_name?: string | null
}
/** Périmètre affiché : un espace et, éventuellement, un groupe de comptes OU un seul compte ("tiktok:12").
 *  `scope` (« all », « group:3,group:5 »…) : vue combinée de plusieurs espaces, en lecture seule ; prime sur le reste. */
export interface Scope { org: number | null; group: number | null; account?: string | null; scope?: string | null }
export const ALL: Scope = { org: null, group: null, scope: 'all' }

/** `post_kind` / `item_count` : nature de la publication Chapote (image, texte, carrousel…) et nombre d'éléments,
 *  quand l'API les donne (absent : inconnue ; vidéo relevée hors Chapote : absent). */
import type { Forecast } from './core/forecast'
export type CalendarItem =
  | (Video & { kind: 'video'; at: string; group?: string; post_kind?: PostKind | null; item_count?: number | null; forecast?: Forecast })
  | (Target & { kind: 'target'; at: string; title: string; group?: string; rights?: Rights | null; variant_of?: number | null
      post_kind?: PostKind | null; item_count?: number | null; forecast?: Forecast; media_removed?: MediaRemoved | null })
/** KPI prédictif d'une publication (GET /calendar?predictions=1 → `forecast`) : types communs du site et de l'app. */
export type { Forecast, ForecastKpi, ForecastMetric } from './core/forecast'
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
/** Tableau « Par groupe » : chiffres des comptes du périmètre additionnés par groupe (un compte de deux groupes compte
 *  dans les deux). */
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
  /** Vidéo YouTube longue (au-delà de `youtube_max_duration_sec`, celle des Shorts) ; absent : Shorts seulement. */
  youtube_long_max_duration_sec?: number
  instagram_caption_max: number; instagram_max_duration_sec: number; tiktok_stats: boolean
  threads?: boolean; facebook?: boolean; threads_text_max?: number; threads_max_duration_sec?: number
  threads_poll_choices_max?: number; threads_long_text_max?: number; threads_thread_max?: number
  threads_image_max_bytes?: number; threads_carousel_max?: number; facebook_description_max?: number
  // Photos, carrousels et stories Instagram (absents d'une API plus ancienne : replis 8 Mo, 10 éléments, 60 s).
  instagram_image_max_bytes?: number; instagram_carousel_max?: number; instagram_story_max_sec?: number
  facebook_reel_max_sec?: number; facebook_image_max_bytes?: number
  /** Profil LinkedIn (absent : serveur sans LinkedIn, connexion indisponible) et ses limites. */
  linkedin?: boolean; linkedin_text_max?: number; linkedin_max_duration_sec?: number; linkedin_image_max_bytes?: number
  linkedin_carousel_max?: number; linkedin_document_max_bytes?: number
  /** Émissions de podcast (absent : serveur sans la plateforme podcast, connexion indisponible). */
  podcast?: boolean
  /** Nature de publication → plateformes qui l'acceptent. */
  post_kinds?: Partial<Record<PostKind, Platform[]>>
  /** Chiffres relevés par plateforme (miroir de GET /stats → metrics), s'il est donné ; sinon le registre commun. */
  stats_metrics?: Partial<Record<Platform, Metric[]>>
  /** Fonctions ouvertes à la personne connectée ; `flags` : étiquettes des commentaires (docs/CM_FLAGS.md). Absent :
   *  fermé. */
  features?: NetworkFeatures & YouTubeFeatures & {
    flags?: boolean
    /** Références des publications ({url_music}… dans les mots-clés : GET /references, PATCH /posts references). */
    references?: boolean
    /** « Traité MCP » (agent_*) séparé du statut « Traité interface » : champ `agent`, filtre `agent=done|todo`. */
    agent_status?: boolean
    /** Essais Instagram sans limite (Administration → Utilisateurs) : pas de plafond de versions d'essai. */
    ig_trials_unlimited?: boolean
  }
  /** Apps du lanceur ouvertes à la personne ; absent : la maison seule (core/apps.ts). */
  apps?: AppsConfig
}
export interface Creator {
  nickname: string | null; username: string | null; avatar_url: string | null; privacy_level_options: string[]
  comment_disabled: boolean; duet_disabled: boolean; stitch_disabled: boolean; max_video_post_duration_sec: number | null
}
export interface CreatorInfo { can_post: boolean; reason_code?: string; message?: string; creator: Creator | null }

export type ApiErrorData = { code?: string; message?: string; claim_token?: string; detail?: string | { code?: string; message?: string }; [key: string]: unknown }

export class ApiError extends Error {
  /** `data` : détail structuré renvoyé par l'API (ex. { code: 'account_taken', claim_token }). */
  constructor(public status: number, message: string, public data?: ApiErrorData) { super(message) }
}

// Session perdue en cours d'usage (expirée, ou déconnectée depuis un autre appareil) : tout appel répond 401.
// La session (session.tsx) est prévenue une fois et renvoie vers la connexion, qui ramène ensuite à la page.
// Pas pendant les étapes de connexion : un 401 y veut dire « mauvais mot de passe ou code ».
let sessionLost: (() => void) | null = null
export const onSessionLost = (fn: (() => void) | null) => { sessionLost = fn }

/** Identité du site pour l'API : langue affichée (messages des réponses ; les routes qui enregistrent la langue
 *  reçoivent celle du réglage, api/notifications.ts), et plateformes que le site sait afficher. */
const appHeaders = () => ({ 'X-Chapote-App': 'cm', 'X-Chapote-Lang': getLang(), [PLATFORMS_HEADER]: PLATFORMS_HEADER_VALUE })

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  return (await callRaw<T>(path, init)).body
}

export async function callRaw<T>(path: string, init?: RequestInit): Promise<{ body: T; res: Response }> {
  let res: Response
  try {
    res = await fetch(path, {
      ...init,
      credentials: 'same-origin',
      // Fichiers (FormData) : le navigateur pose lui-même l'en-tête multipart et sa limite.
      headers: { ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), ...appHeaders(), ...(init?.headers || {}) },
    })
  } catch {
    track('erreur_api', { chemin: cleanPath(path), statut: 0 })
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401 && !isAuthFlow(path)) sessionLost?.()
  if (res.status >= 500) track('erreur_api', { chemin: cleanPath(path), statut: res.status })
  if (!res.ok) {
    // Bêta privée ou maintenance (services/cm_launch.py) : la session relit l'état et affiche la bonne page.
    const access = res.headers.get('X-Cm-Access')
    if (access && typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('cm-access', { detail: access }))
    let message = t('Erreur {status}', { status: res.status })
    let data: ApiErrorData | undefined
    try {
      const body = await res.json()
      const d = body?.detail
      if (typeof d === 'string') message = d
      else if (d && typeof d === 'object' && !Array.isArray(d) && d.message) { message = d.message; data = d }
      else if (Array.isArray(d) && d[0]?.msg) message = t('Champ invalide : {detail}', { detail: d[0].msg })
      else if (body?.message) message = body.message
    } catch { /* corps non JSON */ }
    throw new ApiError(res.status, message, data)
  }
  return { body: (res.status === 204 ? null : await res.json()) as T, res }
}

/** Une page de résultats et le curseur de la suivante (en-tête X-Next-Cursor). */
export interface Page<T> { items: T[]; next: string | null }
export async function callPage<T>(path: string): Promise<Page<T>> {
  const { body, res } = await callRaw<T[]>(path)
  return { items: body, next: res.headers.get('X-Next-Cursor') }
}

export type ScopeArg = Scope | number | null
const q = (scope: ScopeArg, extra: Record<string, string | number | undefined> = {}) => {
  const p = new URLSearchParams()
  const org = typeof scope === 'object' && scope !== null ? scope.org : scope
  const group = typeof scope === 'object' && scope !== null ? scope.group : null
  const account = typeof scope === 'object' && scope !== null ? scope.account : null
  const multi = typeof scope === 'object' && scope !== null ? scope.scope : null
  if (multi) p.set('scope', multi)
  else if (org != null) p.set('org_id', String(org))
  if (multi) { /* périmètre combiné : rien d'autre */ }
  else if (account) p.set('account', account)
  else if (group != null) p.set('group_id', String(group))
  for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })
/** Paramètres du périmètre (espace, groupe, compte ou vue combinée) et autres, pour les modules de ./api/. */
export const scopeQuery = q

// Compte
/** Visiteur sans cookie de session : 204 plutôt que 401 (pas d'erreur dans sa console), même issue pour la session. */
export async function getMe(): Promise<Me> {
  const { body } = await callRaw<Me | null>('/api/auth/me?optional=true')
  if (!body) throw new ApiError(401, t('Authentification requise'))
  return body
}

// Lancement (bêta privée, liste d'attente, maintenance) : routes jamais bloquées par la garde.
// « provisional » : compte provisoire d'un parcours d'inscription (pages/parcours) ; `journey` dit lequel.
export type LaunchAccess = 'ok' | 'waitlist' | 'maintenance' | 'provisional'
export interface LaunchStatus {
  available: boolean; maintenance: boolean; maintenance_end: string | null
  /** Ouverture programmée (CM_APP_OPEN_AT) ; vrai nombre d'inscrits, affiché à partir d'un seuil (sinon null). */
  opens_at?: string | null; waitlist_count?: number | null
}
export type BetaRole = 'cm' | 'createur' | 'agence' | 'marque' | 'autre'
export type BetaAccounts = '1' | '2-5' | '6-20' | '20+'
/** Prix prêt à payer par mois (« nsp » : ne sait pas encore). */
export type BetaPrice = 'gratuit' | '0-5' | '5-10' | '10-20' | '20-50' | '50+' | 'nsp'
export type BetaNetwork = 'instagram' | 'tiktok' | 'youtube' | 'threads' | 'facebook'
/** Un compte indiqué dans le questionnaire (pseudo sans @, @chaîne ou lien YouTube, nom ou lien de Page Facebook). */
export interface BetaNet { p: BetaNetwork; h: string }
export interface BetaForm {
  role: BetaRole | null; accounts: BetaAccounts | null; price: BetaPrice | null
  instagram: string | null; tiktok: string | null; youtube: string | null; networks: BetaNet[]
  android: boolean; ios: boolean; play_email: string | null; notify: boolean; message: string | null
}
/** Chrono du questionnaire : temps actif (onglet visible) en tout et par écran, temps avant le premier geste, retours
 *  en arrière, pauses, modifications depuis le ticket. L'API le borne et le fige à la finalisation. */
export type BetaScreen = 'intro' | 'role' | 'accounts' | 'networks' | 'price' | 'tests' | 'message'
export interface BetaTiming {
  active_ms: number; steps: Partial<Record<BetaScreen, { ms: number; first_ms: number | null; visits: number }>>
  backs: number; resumes: number; edits: number; finished_at?: string | null
}
/** `step` : dernière étape franchie du questionnaire, de 0 (compte créé) à 7 (demande finalisée). */
export interface BetaEntry extends BetaForm {
  created_at: string | null; invited_at: string | null; filled_at: string | null; step: number; timing?: BetaTiming | null
}
/** Envoi du questionnaire : `final` faux = brouillon d'une étape ; vrai = demande finalisée (e-mail du ticket). */
export type BetaSave = Partial<BetaForm> & { name?: string; step?: number; final?: boolean; timing?: BetaTiming }
export interface LaunchMe extends LaunchStatus {
  access: LaunchAccess; journey?: 'classique' | 'planifier' | 'discussion'; staff: boolean; beta: boolean; entry: BetaEntry | null
  position: number | null; total: number; play_test_url: string | null
  /** « Plus rapide que X % des inscrits » (demande finalisée, à partir de 5 chronos). */
  speed?: { faster_than: number; count: number } | null
  /** Faux : adresse pas confirmée, pas de numéro (`position` null). */
  email_confirmed: boolean
}
export type BetaRiskLevel = 'low' | 'watch' | 'suspect'
export type BetaRiskCode = 'guard_would_reject' | 'unprotected_client' | 'no_captcha' | 'disposable_email' | 'same_subnet'
  | 'burst' | 'geo_mismatch' | 'automation_ua'
/** Relevé anti-fraude d'un compte (création du compte, ou arrivée sur la liste d'attente pour un compte plus ancien),
 *  sans l'adresse IP : préfixe tronqué seulement. `suspect` : marquage d'un superadmin (`suspect_source: 'admin'`),
 *  sinon score de 4 ou plus (`'score'`). Pays et ville : base DB-IP City Lite (CC BY 4.0), null sans base. */
export interface BetaRisk {
  level: BetaRiskLevel; score: number; reasons: { code: BetaRiskCode; points: number }[]
  suspect: boolean; suspect_source: 'admin' | 'score' | null
  kind: 'signup' | 'join'; method: 'email' | 'google' | 'apple'; app: string | null
  country: string | null; city: string | null; ip_prefix: string | null
  ua: { browser: string | null; os: string | null; device: 'app' | 'mobile' | 'tablet' | 'desktop' | null }
  langs: string[]; tz: string | null; origin: string | null; select_by: string | null; azp: string | null
  captcha: 'verified' | 'failed' | 'absent' | 'unconfigured' | null; elapsed_ms: number | null
  /** Autres comptes créés sur le même sous-réseau dans les 24 h autour de celui-ci. */
  same_subnet_24h: number
  created_at: string | null
}
export interface BetaRow extends BetaEntry {
  user_id: number; email: string; name: string; cm_access: 'beta' | 'actif' | null
  signup_at: string | null; lang: string | null; notified_at: string | null; active_ms?: number | null
  auth_source?: string; email_confirmed?: boolean
  /** null : compte sans relevé. */
  risk?: BetaRisk | null
}
export interface BetaAdmin extends LaunchStatus {
  stats: {
    total: number; android: number; android_beta?: number; ios?: number; finished?: number; notify: number; beta: number; to_notify: number
    /** Lignes de comptes non confirmés, hors des autres chiffres. */
    unconfirmed?: number
    /** Lignes marquées suspectes (superadmin ou score), confirmées ou non. */
    suspect?: number
    prices: Record<BetaPrice, number>; steps?: number[]
    timing?: {
      steps: Record<BetaScreen, { median_ms: number | null; first_ms: number | null; n: number }>
      total_median_ms: number | null; finished: number; backs_avg: number | null
    }
  }
  rows: BetaRow[]; play_test_url: string | null
}
export const getLaunchStatus = () => call<LaunchStatus>('/api/cm/launch/status')
export const getLaunchMe = () => call<LaunchMe>('/api/cm/launch/me')
export const saveBetaForm = (f: BetaSave) => send<LaunchMe>('PUT', '/api/cm/launch/me', { ...f, lang: getLang() })
/** Le chrono seul. `keepalive` : part même si l'onglet se ferme (envoyé quand la page se cache). */
export const sendTiming = (tm: BetaTiming, keepalive = false) =>
  fetch('/api/cm/launch/me/timing', {
    method: 'POST', keepalive, credentials: 'same-origin', body: JSON.stringify(tm),
    headers: { 'Content-Type': 'application/json', ...appHeaders() },
  }).then(() => undefined, () => undefined)
export const leaveWaitlist = () => send<LaunchMe>('DELETE', '/api/cm/launch/me')
export const getBetaAdmin = (p: { q?: string; only?: 'android' | 'waiting' | 'beta' | 'suspect' } = {}) => {
  const u = new URLSearchParams()
  if (p.q) u.set('q', p.q)
  if (p.only) u.set('only', p.only)
  const s = u.toString()
  return call<BetaAdmin>(`/api/cm/launch/admin${s ? `?${s}` : ''}`)
}
export const setBetaAccess = (userId: number, access: 'beta' | 'actif' | null, email = true) =>
  send<{ user_id: number; cm_access: string | null }>('POST', `/api/cm/launch/admin/${userId}/access`, { access, email })
/** « Suspect » / « Pas suspect » : prime sur le score. 404 `no_signals` : compte sans relevé. */
export const setBetaSuspect = (userId: number, suspect: boolean) =>
  send<{ user_id: number; risk: BetaRisk }>('POST', `/api/cm/launch/admin/${userId}/suspect`, { suspect })
/** « Retirer » : ferme le compte (purgé au ménage suivant), sans e-mail. 409 `not_removable` : le compte a autre chose
 *  que la liste d'attente (équipe, compte connecté, publication, achat, accès bêta, staff). */
export const removeBetaUser = (userId: number) =>
  send<{ user_id: number; removed: true }>('POST', `/api/cm/launch/admin/${userId}/remove`, {})
export const notifyOpening = () => send<{ sent: number }>('POST', '/api/cm/launch/admin/notify-open')
/** « Donner mon avis » : texte libre, lu par l'administration. La version du site part avec (version.ts). */
export const sendFeedback = (text: string) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/feedback', { context: 'general', text, client: webClient() })

/** « Donner mon avis » sans compte : formulaire public (anti-robot Turnstile). */
export const getContactConfig = () => send<{ enabled: boolean; turnstile_site_key: string | null }>('GET', '/api/cm/mobile/contact-config')
export const sendContact = (body: { name: string; email: string; message: string; website: string; elapsed_ms: number; turnstile_token: string | null }) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/contact', { ...body, client: webClient() })

/** Version de l'API (GET /api/version, ex. « v1.1.2 ») ; null si elle ne répond pas. */
export const getApiVersion = () => call<{ version: string }>('/api/version').then(r => r.version, () => null)

export const login = (email: string, password: string) => send<Me | TwoFAChallenge>('POST', '/api/auth/login', { email, password })
/** `guard` : anti-robot exigé par l'API pour une inscription depuis le site, et contexte d'inscription (core/sso.ts). */
export const register = (name: string, email: string, password: string, guard?: SignupGuard) =>
  send<Me>('POST', '/api/auth/register', { name, email, password, account_type: 'perso', invites: [], ...guard })
/** `extras` : contexte d'inscription et jeton Turnstile, lus seulement si le compte est créé (core/sso.ts). */
export const googleLogin = (credential: string, extras?: SsoExtras) =>
  send<Me | TwoFAChallenge>('POST', '/api/auth/google', { credential, ...ssoExtras(extras) })
/** « Continuer avec Apple » : jeton d'Apple, nonce brut, nom donné à la première autorisation, code d'autorisation
 *  (révocation chez Apple à la suppression du compte), contexte d'inscription et jeton Turnstile : core/sso.ts. */
export const appleLogin = (idToken: string, rawNonce: string, name?: string | null, code?: string | null, extras?: SsoExtras) =>
  send<Me | TwoFAChallenge>('POST', APPLE_LOGIN_PATH, appleLoginBody(idToken, rawNonce, name, code, extras))
export const forgotPassword = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
export const logout = () => send<{ ok: boolean }>('POST', '/api/auth/logout', {})
/** Se déconnecter de partout : la session de ce site et celles de ce navigateur sur les autres apps Chapote
 *  (chapote.fr, music, emails). `closed` : nombre de sessions fermées. */
export const logoutAll = () => send<{ ok: boolean; closed: number }>('POST', '/api/auth/logout-all', {})
export const publicConfig = () => call<PublicConfig>('/api/cm/public-config')

// cm
export const getConfig = () => call<Config>('/api/cm/config')
export const getSpaces = () => call<Space[]>('/api/cm/spaces')
/** Préférences d'ouverture des apps, communes au site et à l'app ; `patchAppsPrefs` n'envoie que les champs changés. */
export const getAppsPrefs = () => call<unknown>(profileAppsPath()).then(launcherPrefs)
export const patchAppsPrefs = (patch: Partial<AppsPrefs>) => send<unknown>('PATCH', profileAppsPath(), patch).then(launcherPrefs)
/** Types indisponibles masqués dans la grille de Nouvelle publication : préférence du compte, commune au site et à
 *  l'app, rangée avec les préférences d'interface. */
export const getHideUnavailableKinds = () => call<unknown>(profileAppsPath()).then(hideUnavailableKinds)
export const saveHideUnavailableKinds = (hide: boolean) => send<unknown>('PATCH', profileAppsPath(), { hide_unavailable_kinds: hide })
export type Order = 'asc' | 'desc'
/** Recherche et tri faits par l'API (jamais en mémoire côté navigateur). */
export interface ListOpts { q?: string; sort?: string; order?: Order }
export const getAccounts = (s: ScopeArg, opts: ListOpts = {}) => call<Account[]>(`/api/cm/accounts${q(s, { ...opts })}`).then(publishableAccounts)
export const syncAccount = (org: number | null, a: Account) => send<Account>('POST', `/api/cm/accounts/${a.platform}/${a.id}/sync${q(org)}`)
export const getOverview = (s: ScopeArg, days: number) => call<Overview>(`/api/cm/overview${q(s, { days })}`)
export const getVideos = (s: ScopeArg, opts: { platform?: string; sort?: string; order?: Order; limit?: number; days?: number }) =>
  call<Video[]>(`/api/cm/videos${q(s, opts)}`)
export const getPosts = (s: ScopeArg, start: Date, end: Date, opts: { q?: string; status?: 'upcoming' | 'published' | 'failed' | 'inbox' | 'action'; order?: Order; limit?: number } = {}) =>
  call<Post[]>(`/api/cm/posts${q(s, { start: start.toISOString(), end: end.toISOString(), ...opts })}`)
export const getVideosPage = (s: ScopeArg, opts: { platform?: string; sort?: string; order?: Order; q?: string; limit?: number; cursor?: string | null }) =>
  callPage<Video>(`/api/cm/videos${q(s, { ...opts, cursor: opts.cursor || undefined })}`)
export const getCalendar = (s: ScopeArg, start: Date, end: Date, search?: string, predictions = false) =>
  call<Calendar>(`/api/cm/calendar${q(s, { start: start.toISOString(), end: end.toISOString(), ...(search ? { q: search } : {}), ...(predictions ? { predictions: 1 } : {}) })}`)
export const getStats = (s: ScopeArg, days: number, opts: ListOpts = {}) => call<DetailedStats>(`/api/cm/stats${q(s, { days, ...opts })}`)

/** Chiffres d'une période d'export TikTok Studio (jours importés). */
export interface FunnelRow {
  views: number | null; profile_views: number | null; followers_gained: number | null; likes: number | null
  comments: number | null; shares: number | null; viewers: number | null; new_viewers: number | null; returning_viewers: number | null
}
export interface Funnel {
  days: number; totals: FunnelRow | null; series: (FunnelRow & { day: string })[]
  accounts: (FunnelRow & { id: number; name: string | null; first_day: string; last_day: string; updated_at: string; followers: number | null })[]
}
export interface ExportImport {
  sheets: { file: string; kind: 'overview' | 'followers' | 'viewers' | 'content'; label: string; rows: number }[]
  ignored: string[]; first_day: string | null; last_day: string | null; days: number; snapshots: number
  videos: number; videos_kept: number; account: Account
}
export const getFunnel = (s: ScopeArg, days: number) => call<Funnel>(`/api/cm/stats/funnel${q(s, { days })}`)
/** Exports TikTok Studio (.zip tels quels, .xlsx ou .csv) d'un compte TikTok. */
export function importTikTokExport(org: number | null, accountId: number, files: File[]) {
  const body = new FormData()
  for (const f of files) body.append('files', f, f.name)
  return call<ExportImport>(`/api/cm/accounts/tiktok/${accountId}/export${q(org)}`, { method: 'POST', body })
}

// Groupes de comptes
type GroupBody = {
  name?: string; color?: GroupColor; description?: string; accounts?: { platform: Platform; account_id: number }[]
  /** Adresse https d'une image, ou null pour revenir à la photo du premier compte. */
  avatar_url?: string | null
}
export const getGroups = (s: ScopeArg) => call<Group[]>(`/api/cm/groups${q(s)}`)
export const createGroup = (org: number | null, body: GroupBody) => send<Group>('POST', '/api/cm/groups', { org_id: org, ...body })
export const updateGroup = (org: number | null, id: number, body: GroupBody) => send<Group>('PATCH', `/api/cm/groups/${id}${q(org)}`, body)
export const deleteGroup = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}${q(org)}`)
/** Envoie la photo d'un groupe (corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus) ; le groupe revient avec sa
 *  nouvelle `avatar_url` (GET /api/cm/groups/{id}/avatar, même contrôle d'accès que le groupe). */
export const uploadGroupAvatar = (id: number, file: File) =>
  call<Group>(`/api/cm/groups/${id}/avatar`, { method: 'PUT', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' } })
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
export const createPost = (body: object, ask?: RotationAsk) => withRotationConsent(confirm =>
  send<{ post_id: number; part_size?: number; part_count?: number; ready?: boolean; items?: { index: number; part_count: number }[] }>('POST', '/api/cm/posts', withRotationBody(body, confirm)), ask)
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
export const getTrialStats = (postId: number) => call<TrialComparison>(trialStatsPath(postId))
// Brouillons (page Brouillons) : publication prête, rien ne part (cibles DRAFT) jusqu'à « Programmer ».
export const getDrafts = (s: ScopeArg) => call<{ items: Post[] }>(`/api/cm/drafts${q(s)}`)
export const getDraftCount = (s: ScopeArg) => call<{ n: number }>(`/api/cm/drafts/count${q(s)}`)
/** Mettre en brouillon (planning) : les cibles programmées (`onlyTargets` : seulement celles-ci) ne partent plus. */
export const holdPost = (id: number, onlyTargets?: readonly number[]) =>
  send<Post>('POST', `/api/cm/posts/${id}/hold${onlyTargets ? `?only_targets=${onlyTargets.join(',')}` : ''}`)
/** Programmer un brouillon : à `scheduled_at`, tout de suite (`now`), ou à l'heure prévue si elle est à venir. */
export const scheduleDraft = (id: number, body: { scheduled_at?: string; now?: boolean } = {}) =>
  send<Post>('POST', `/api/cm/posts/${id}/schedule`, body)
export const retryTarget = (id: number) => send<Target>('POST', `/api/cm/targets/${id}/retry`, {})
/** Brouillon TikTok publié à la main dans l'app (lien facultatif). */
export const markPublished = (id: number, url?: string) => send<Target>('POST', `/api/cm/targets/${id}/published`, url ? { url } : {})
/** Publiée à la main (prévue, ratée ou brouillon) : ne partira plus. */
export const publishedByHand = (id: number, url?: string) => send<Target>('POST', `/api/cm/targets/${id}/published-by-hand`, url ? { url } : {})
/** Lien d'une publication publiée, corrigé (vide = retiré). */
export const fixLink = (id: number, url: string) => send<Target>('PUT', `/api/cm/targets/${id}/link`, { url })
/** Brouillon TikTok supprimé dans l'app : renvoyé (même vidéo, même légende). */
export const resendDraft = (id: number) => send<Target>('POST', `/api/cm/targets/${id}/resend-draft`)

/** Couverture personnalisée (JPEG ou PNG, 8 Mo max) : couverture Instagram et miniature d'une vidéo YouTube longue. */
export async function putCover(postId: number, image: File): Promise<void> {
  const res = await fetch(`/api/cm/posts/${postId}/cover`, {
    method: 'PUT', body: image, credentials: 'same-origin',
    headers: { 'Content-Type': image.type || 'application/octet-stream', ...appHeaders() },
  })
  if (!res.ok) {
    let msg = t('Couverture refusée ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') msg = b.detail } catch { /* corps non JSON */ }
    throw new ApiError(res.status, msg)
  }
}

/** `item` : élément d'un carrousel (PUT /posts/{id}/items/{item}/parts/{n}). */
export async function putPart(postId: number, index: number, bytes: Blob, item?: number): Promise<void> {
  await putChunk(item == null ? `/api/cm/posts/${postId}/parts/${index}` : `/api/cm/posts/${postId}/items/${item}/parts/${index}`, bytes)
}

async function putChunk(path: string, bytes: Blob): Promise<void> {
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await fetch(path, {
        method: 'PUT', body: bytes, credentials: 'same-origin',
        headers: { 'Content-Type': 'application/octet-stream', ...appHeaders() },
      })
    } catch {
      if (attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
      throw new ApiError(0, t('Envoi interrompu : vérifiez votre connexion et relancez.'))
    }
    if (res.ok) return
    if (res.status >= 500 && attempt < 3) { await new Promise(r => setTimeout(r, 1500 * (attempt + 1))); continue }
    let message = t('Envoi refusé ({status})', { status: res.status })
    try { const b = await res.json(); if (typeof b?.detail === 'string') message = b.detail } catch { /* */ }
    throw new ApiError(res.status, message)
  }
}

/** Redépôt de la vidéo d'une publication : PUT /posts/{id}/video (accord `ask` sur un 409 rotation_required), morceaux,
 *  puis validation (efface `media_removed`). `onProgress` : part envoyée, de 0 à 1. `replace` : remplace une vidéo
 *  encore présente, tant qu'aucune cible n'est partie (409 `already_released` sinon). */
export async function reuploadVideo(postId: number, file: File, ask: RotationAsk, onProgress?: (p: number) => void,
  { replace = false }: { replace?: boolean } = {}): Promise<Post> {
  const body = { video_size: file.size, ...(replace ? { replace: true } : {}) }
  const plan = await withRotationConsent(confirm =>
    send<{ part_size: number; part_count: number }>('PUT', `/api/cm/posts/${postId}/video`, withRotationBody(body, confirm)), ask)
  for (let i = 0; i < plan.part_count; i++) {
    await putChunk(`/api/cm/posts/${postId}/video/parts/${i}`, file.slice(i * plan.part_size, Math.min(file.size, (i + 1) * plan.part_size)))
    onProgress?.((i + 1) / plan.part_count)
  }
  return send<Post>('POST', `/api/cm/posts/${postId}/video/complete`)
}

/** Sous-titres d'une cible YouTube (.srt ou .vtt, 2 Mo au plus), un fichier par langue : corps = le fichier. */
export const putCaptions = (targetId: number, language: string, file: File) =>
  call<Target>(`${targetCaptionsPath(targetId)}?${new URLSearchParams({ language, name: file.name })}`,
    { method: 'PUT', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' } })
export const deleteCaptions = (targetId: number, language: string) => send<Target>('DELETE', targetCaptionsPath(targetId, language))

// Connexion des comptes
/** Plateformes connectées par /api/cm/{plateforme}/... (Meta et LinkedIn ; les autres : /api/{plateforme}/...) : registre commun. */
export const META_PLATFORMS: Platform[] = platformsWhere(d => d.oauth === 'meta')
export const startOAuth = (platform: Platform, org: number | null, opts: { commentsTest?: boolean } = {}) =>
  (track('compte_connexion_debut', { plateforme: platform }), send<{ authorize_url: string }>('POST', oauthPath(platform, 'start'), platformDef(platform).oauth === 'meta' ? { org_id: org }
    : { org_id: org, app: 'cm', ...(opts.commentsTest ? { comments_test: true } : {}) }))
/** Pas pour une plateforme à choix de Pages (`pagePicker`, Facebook) : son échange ne connecte rien, il rend les Pages
 *  à choisir (exchangeFacebook, `selection` valable 15 min, une fois). */
export const exchangeOAuth = (platform: Platform, code: string, state: string) =>
  connectTracked(platform, send<{ account: unknown; org_id: number | null }>('POST', oauthPath(platform, 'exchange'), { code, state }))
/** Mesure d'audience : réseau connecté, ou l'échec (statut et code seulement, jamais le message). */
function connectTracked<T>(platform: Platform, p: Promise<T>): Promise<T> {
  return p.then(r => { track('compte_connecte', { plateforme: platform }); return r },
    e => { track('compte_connexion_echec', { plateforme: platform, statut: (e as ApiError)?.status ?? null, code: (e as ApiError)?.data?.code ?? null }); throw e })
}
export interface FacebookPageChoice {
  id: string; name: string; username: string | null; category: string | null; picture_url: string | null
  tasks: string[]; can_publish: boolean; connected: boolean; account_id: number | null
}
export interface FacebookRefused { id: string; name: string | null; message: string; code?: string }
export const exchangeFacebook = (code: string, state: string) =>
  send<{ selection: string; pages: FacebookPageChoice[]; missing_scopes: string[] }>('POST', '/api/cm/facebook/oauth/exchange', { code, state })
export const connectFacebookPages = (selection: string, page_ids: string[]) =>
  connectTracked('facebook', send<{ accounts: Account[]; refused: FacebookRefused[]; org_id: number | null }>('POST', '/api/cm/facebook/pages/connect', { selection, page_ids }))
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
  id: number; org_id?: number | null; status: 'open' | 'used' | 'dismissed'; title: string | null; caption: string | null
  scheduled_at: string | null; when_from: 'path' | 'date' | null
  accounts: { key: string; name: string | null; platform: Platform }[]; asset: Asset | null; created_at: string
  /** Réglages par compte (« plateforme:id » → options de cible) ; origine : auto (dossier) ou assistant. */
  options?: Record<string, Record<string, unknown>>; origin?: 'auto' | 'assistant'
}
/** « Lancer la programmation » depuis le lien signé de l'Assistant. */
export const launchProposal = (id: number, s: string) => send<{ post_id?: number }>('POST', `/api/cm/proposals/${id}/launch`, { s })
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
  send<{ authorize_url: string }>('POST', '/api/cm/drive/oauth/start', { org_id: org, ...(name ? { name } : {}) })
/** Un stockage Google Drive : `state` et `used_bytes` sont ceux de ce Drive. */
export interface StorageItem extends DriveSettings {
  id: number; name: string; position: number; room_bytes: number | null; error: string | null
  used_bytes: number; state: StorageState
  assign: { accounts?: [Platform, number][]; groups?: number[] } | null
}
export type Storages = Storage & { storages: StorageItem[] }
export const getStorages = (org: number | null) => call<Storages>(`/api/cm/drive/storages${q(org)}`)
/** Durée de conservation des médias publiés de mon tiroir (null : jamais). */
export const putRetention = (retention_days: RetentionDays | null) => send<StorageInfo>('PUT', '/api/cm/storage/retention', { retention_days })
export const addStorage = (org: number | null, from_id: number, name: string) => send<Storages>('POST', `/api/cm/drive/storages${q(org)}`, { from_id, name })
export const patchStorage = (org: number | null, id: number, body: Record<string, unknown>) => send<Storages>('PATCH', `/api/cm/drive/storages/${id}${q(org)}`, body)
export const removeStorage = (org: number | null, id: number) => send<Storages>('DELETE', `/api/cm/drive/storages/${id}${q(org)}`)
export const exchangeDriveOAuth = (code: string, state: string) =>
  send<DriveArchive & { org_id: number | null }>('POST', '/api/cm/drive/oauth/exchange', { code, state })
// Chaînes Twitch de Clip Maker (docs/CM.md, « Twitch »)
export const startTwitchOAuth = () => send<{ authorize_url: string }>('POST', twitchOAuthPath('start'))
export const exchangeTwitchOAuth = (code: string, state: string) => send<TwitchExchange>('POST', twitchOAuthPath('exchange'), { code, state })
export const getTwitchAccounts = () => call<TwitchAccounts>(twitchAccountsPath())
export const disconnectTwitch = (id: number) => send<{ ok: boolean }>('DELETE', twitchAccountsPath(id))
export const disconnectDriveArchive = (org: number | null) => send<DriveArchive>('DELETE', `/api/cm/drive/archive${q(org)}`)
export const getStorage = (org: number | null) => call<Storage>(`/api/cm/drive/storage${q(org)}`)
export const putStorage = (org: number | null, body: { quota_gb: number | null; retention: Retention; delete_after_days?: number | null }) =>
  send<Storage>('PUT', `/api/cm/drive/storage${q(org)}`, body)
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


// Boîte de réception (commentaires, mot-clé, messages Instagram)
export interface InboxAccount {
  platform: Platform; id: number; name: string | null; new: number; read: boolean; reply: boolean; hide: boolean
  private_reply: boolean; messages: boolean; source: 'api' | 'routine' | null; notice: string | null
  /** Étiquettes ouvertes pour l'espace de ce compte (fonction en bêta ; absent : serveur plus ancien). */
  flags_open?: boolean
}
export type CommentStatus = 'new' | 'replied' | 'hidden' | 'ignored' | 'contacted'
export interface Comment {
  id: number; platform: Platform; account_id: number; account_name: string | null; media_id: string | null
  video_title: string | null; video_url: string | null; external_id: string; parent_id: string | null
  author: string | null; text: string | null; like_count: number | null; published_at: string | null
  status: CommentStatus; reply_text: string | null; replied_at: string | null; private_replied_at: string | null
  pending: 'reply' | 'hide' | 'private_reply' | null; error: string | null; profile_url: string | null; dm_url: string | null
  count?: number; can_private_reply?: boolean; video_id?: number | null; video_thumb?: string | null
  /** Étiquettes posées (actives seulement ; vide si la fonction est fermée) : docs/CM_FLAGS.md, ./api/etiquettes.ts. */
  flags?: CommentFlag[]
  /** Mode de réponse le plus strict de ses étiquettes (null sans étiquette). */
  reply_mode?: ReplyMode | null
  classified_at?: string | null
  /** Écrit par l'un de mes comptes connectés : jamais d'étiquette. */
  own?: boolean
  /** « Traité MCP » : dernière action d'un agent (jeton de service, MCP) ; null : pas encore. Indépendant de `status`
   *  (« Traité interface », changé seulement par une personne ou par cm). */
  agent?: CommentAgent | null
  /** Références de la publication du commentaire ({url_music: …}). */
  video_refs?: Record<string, string>
  /** Règle de mot-clé qui le concerne et son état (core/references.ts → keywordState). */
  keyword?: { rule_id: number; state: string } | null
  /** Liste « À contacter » d'une règle : message prêt à envoyer (rendu par le serveur), ou null si des références
   *  manquent (`missing_refs`). */
  message?: string | null
  missing_refs?: string[]
}
export type { AgentAction, CommentAgent, RefKind } from './core/references.ts'
export interface Conversation { id: string; with: string | null; with_id: string | null; updated_at: string | null; last: string | null; last_from_me: boolean }
export interface DmMessage { id: string; text: string | null; at: string | null; from_me: boolean; from: string | null }
/** Compteur de l'onglet Commentaires ; `off` = réglages de notifications coupés (« messages », « instagram:9:comments »…). */
export const getUnread = (off?: string[]) =>
  call<{ comments: number; messages: number; total: number }>(`/api/cm/inbox/unread${off && off.length ? `?off=${encodeURIComponent(off.join(','))}` : ''}`)
export const markMessagesSeen = (accountId?: number) =>
  send<{ ok: boolean }>('POST', `/api/cm/inbox/messages/seen${accountId != null ? `?account_id=${accountId}` : ''}`)
export const getCommentThread = (org: number | null, id: number) => call<Comment[]>(`/api/cm/inbox/comments/${id}/thread${q(org)}`)
export const getInboxAccounts = (s: ScopeArg) => call<InboxAccount[]>(`/api/cm/inbox/accounts${q(s)}`)
/** Filtres d'étiquettes : `flags` (au moins une de ces clés, séparées par des virgules), `no_flags` (aucune de
 *  celles-ci), `unclassified=1` (à classer), `unconfirmed=1` (une pose d'IA à confirmer). */
export interface FlagFilter { flags?: string; no_flags?: string; unclassified?: '1'; unconfirmed?: '1' }
/** `todo` : pas encore « Traité MCP » (case « Masquer les traités MCP ») ; `done` : traités par un agent. */
export type AgentFilter = 'todo' | 'done'
export const getCommentsPage = (s: ScopeArg, opts: { status?: string; q?: string; sort?: string; order?: Order; cursor?: string | null; videos?: string; media?: string; agent?: AgentFilter
  /** '1' : seulement les comptes aux étiquettes ouvertes ; '0' : seulement les autres. */
  flags_open?: '1' | '0' } & FlagFilter) =>
  callPage<Comment>(`/api/cm/inbox/comments${q(s, { ...opts, limit: 30, cursor: opts.cursor || undefined })}`)
/** Vidéo qui a des commentaires à traiter (vue « Par vidéo », tri « Un par un ») ; `media` = clé de filtre
 *  (« plateforme:compte:média ») pour getCommentsPage et markCommentsRead. */
export interface InboxVideo {
  media: string; platform: Platform; account_id: number; account_name: string | null; media_id: string; new: number
  last_at: string | null; video_id: number | null; title: string | null; thumbnail_url: string | null; url: string | null; published_at: string | null
}
export const getInboxVideos = (s: ScopeArg, agent?: AgentFilter) => call<InboxVideo[]>(`/api/cm/inbox/videos${q(s, { agent })}`)
/** « Lu » en lot sur le périmètre affiché (comptes où je peux agir) : `ids`, une vidéo (`media`), et `before` = heure du
 *  chargement de la liste (un commentaire arrivé depuis reste à traiter). `filter` : le filtre d'étiquettes du fil
 *  (« Tout marquer comme lu » sur un filtre), envoyé dans le corps et, à l'identique, dans l'adresse. */
export const markCommentsRead = (s: ScopeArg, body: { ids?: number[]; media?: string; before?: string; agent?: AgentFilter } = {}, filter: FlagFilter = {}) =>
  send<{ count: number }>('POST', `/api/cm/inbox/comments/read${q(s, { ...filter })}`, {
    ...body,
    ...(filter.flags ? { flags: filter.flags } : {}), ...(filter.no_flags ? { no_flags: filter.no_flags } : {}),
    ...(filter.unclassified ? { unclassified: true } : {}), ...(filter.unconfirmed ? { unconfirmed: true } : {}),
  })
/** Le compteur de l'onglet Commentaires (Layout) se relit tout de suite : après « Lu », une réponse… */
export const UNREAD_EVENT = 'cm-unread'
export const refreshUnread = () => { if (typeof window !== 'undefined') window.dispatchEvent(new Event(UNREAD_EVENT)) }
export const syncInbox = (org: number | null) => send<{ comments: number; notices: string[] }>('POST', `/api/cm/inbox/sync${q(org)}`)
export const commentAction = (org: number | null, id: number, action: 'reply' | 'hide' | 'private-reply' | 'ignore' | 'contacted' | 'reopen', text?: string) =>
  send<Comment>('POST', `/api/cm/comments/${id}/${action}${q(org)}`, text ? { text } : undefined)
    .then(r => { track('commentaire_action', { action }); if (action === 'reply' || action === 'private-reply') track('commentaire_repondu', { prive: action === 'private-reply' }); return r })
export const getKeyword = (s: ScopeArg, word: string) => call<Comment[]>(`/api/cm/inbox/keyword${q(s, { word })}`)
export const getRulePeople = (org: number | null, rule_id: number) => call<Comment[]>(`/api/cm/inbox/keyword${q(org, { rule_id })}`)
// Réponses automatiques par mot-clé : variantes tirées au hasard, une fois par personne ; comptes et groupes visés toujours choisis.
/** `word` : le mot n'importe où dans le commentaire (mot entier) ; `exact` : le commentaire n'est que ce mot (sans
 *  @mentions, émojis, ponctuation ni « please, svp, merci… »). */
export type KeywordMatch = 'word' | 'exact'
export interface KeywordRule {
  id: number; words: string[]; messages: string[]; public_replies: string[]; public_replies_new: string[]; accounts: string[]; groups: number[]; auto: boolean
  sent: number; failed: number; last_sent_at: string | null; created_at: string | null
  /** Permission « mots-clés » sur tout ce qu'elle vise (sinon lecture seule) */
  can_edit: boolean
  /** Absents d'un serveur plus ancien : word, [], false. */
  match?: KeywordMatch
  /** Étiquettes qui déclenchent aussi la règle (mots OU étiquette posée). */
  flags?: string[]
  /** Une fois par personne ET par publication (sinon une fois par personne). */
  per_post?: boolean
  /** Références citées par ses messages ({url_music}…). */
  references?: string[]
  /** Absent : les commentaires seulement (core/keyword-targets.ts → ruleTriggers). */
  triggers?: string[]
}
/** `messages` facultatif : une règle peut ne répondre qu'en public ; `triggers` absent d'une modification : gardés. */
export type KeywordRuleIn = Pick<KeywordRule, 'words' | 'public_replies' | 'public_replies_new' | 'auto' | 'accounts' | 'groups'>
  & { match?: KeywordMatch; flags?: string[]; per_post?: boolean; messages?: string[]; triggers?: KeywordTrigger[] }
export interface KeywordSend { id: number; author: string | null; comment_id: number | null; comment: string | null; account: string; sent_at: string; error: string | null
  /** true : jamais écrit avant (message dans ses « demandes de messages ») ; null : inconnu */
  first_contact: boolean | null
  /** Règle « par publication » : le média concerné. */
  scope?: string | null
  /** Absent : commentaire. */
  trigger?: KeywordTrigger }
/** Ce que la règle enverrait maintenant (rien n'est envoyé) : messages rendus, et les commentaires écartés avec leur
 *  raison (missing_reference:<clé> | reply_never | already_sent…, core/references.ts → skipReason). */
export interface KeywordPreview {
  rule_id: number; auto: boolean
  will_send: (Comment & { message: string })[]
  skipped: (Comment & { reason: string })[]
}
export const getKeywordPreview = (org: number | null, id: number) => call<KeywordPreview>(`/api/cm/inbox/keyword-rules/${id}/preview${q(org)}`)
export const getKeywordRules = (org: number | null) => call<KeywordRule[]>(`/api/cm/inbox/keyword-rules${q(org)}`)
export const createKeywordRule = (org: number | null, body: KeywordRuleIn) => send<KeywordRule>('POST', `/api/cm/inbox/keyword-rules${q(org)}`, body)
export const updateKeywordRule = (org: number | null, id: number, body: Partial<KeywordRuleIn>) =>
  send<KeywordRule>('PATCH', `/api/cm/inbox/keyword-rules/${id}${q(org)}`, body)
export const deleteKeywordRule = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/inbox/keyword-rules/${id}${q(org)}`)
/** Comptes et groupes que je peux viser (permission « mots-clés » du partage), capacités par réseau. */
export const getKeywordTargets = (org: number | null) => call<KeywordTargets>(`/api/cm/inbox/keyword-targets${q(org)}`)
export const getKeywordSends = (org: number | null, id: number) => call<KeywordSend[]>(`/api/cm/inbox/keyword-rules/${id}/sends${q(org)}`)

// Références des publications (docs/CM.md « Références ») : une clé du tiroir, une valeur par publication.
export interface RefKey {
  id: number; key: string; label: string; kind: RefKind; description: string | null
  /** Mots-clés dont un message cite {key} (suppression refusée tant qu'il y en a). */
  used_by_rules: number[]
  /** Publications du tiroir sans valeur. */
  missing_count: number; created_at?: string | null
}
export const getReferences = (org: number | null) => call<RefKey[]>(`/api/cm/references${q(org)}`)
export const createReference = (org: number | null, body: { key: string; label?: string; kind: RefKind; description?: string | null }) =>
  send<RefKey>('POST', `/api/cm/references${q(org)}`, body)
/** Libellé et description seulement : la clé ne change jamais (les messages qui la citent restent valables). */
export const updateReference = (org: number | null, id: number, body: { label?: string; description?: string | null }) =>
  send<RefKey>('PATCH', `/api/cm/references/${id}${q(org)}`, body)
/** 409 reference_in_use {rules} tant qu'un mot-clé la cite. */
export const deleteReference = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/references/${id}${q(org)}`)
/** Messages privés : Instagram (défaut) ou Messenger d'une Page Facebook. */
/** Plateformes à messages privés (capacité `dm` du registre commun : Instagram, Pages Facebook). */
export type DmPlatform = PlatformWith<'dm'>
/** Messages d'Instagram par défaut (l'API n'attend ?platform= que pour les autres) : valeur par défaut du paramètre
 *  `platform` de l'API des messages, pas une règle d'affichage (même valeur dans mobile/src/lib/api.ts). */
export const DM_DEFAULT: DmPlatform = 'instagram'
const dmq = (platform: DmPlatform) => (platform === DM_DEFAULT ? {} : { platform })
export const getConversations = (org: number | null, accountId: number, platform: DmPlatform = DM_DEFAULT) =>
  call<Conversation[]>(`/api/cm/inbox/conversations${q(org, { ...dmq(platform), account_id: accountId })}`)
export const getConversation = (org: number | null, accountId: number, id: string, platform: DmPlatform = DM_DEFAULT) =>
  call<{ messages: DmMessage[]; can_write: boolean; seen_at?: number | null }>(`/api/cm/inbox/conversations/${encodeURIComponent(id)}${q(org, { ...dmq(platform), account_id: accountId })}`)
/** Le dernier message envoyé (le plus récent « à moi ») a-t-il été lu ? (accusé de lecture Instagram) */
export function seenId(messages: DmMessage[], seenAt?: number | null): string | null {
  const mine = messages[0]       // du plus récent au plus ancien : « Vu » seulement si le dernier message est le mien
  if (!mine?.from_me || !seenAt || !mine.at) return null
  return Date.parse(mine.at.replace(/\+0000$/, 'Z')) / 1000 <= seenAt + 1 ? mine.id : null
}
/** Attente longue (25 s) : rend dès qu'un message privé arrive sur le compte (webhook Meta). */
export const waitDm = (org: number | null, accountId: number, since: number, platform: DmPlatform = DM_DEFAULT) =>
  call<{ at: number; changed: boolean }>(`/api/cm/inbox/wait${q(org, { ...dmq(platform), account_id: accountId, since })}`)
export const sendDm = (org: number | null, accountId: number, id: string, recipient_id: string, text: string, platform: DmPlatform = DM_DEFAULT) =>
  send<{ ok: boolean }>('POST', `/api/cm/inbox/conversations/${encodeURIComponent(id)}/send${q(org, { ...dmq(platform), account_id: accountId })}`, { recipient_id, text })

// Fiche vidéo (la même vidéo sur chaque plateforme)
export interface SheetVideo extends Video { embed: string | null; comments_stored: number }
export interface VideoSheet {
  id: number; title: string | null; caption: string | null; post_id: number | null; videos: SheetVideo[]
  totals: { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null }
  asset: Asset | null
}
export const getVideoSheet = (org: ScopeArg, id: number) => call<VideoSheet>(`/api/cm/videos/${id}/sheet${q(org)}`)
/** Analytics YouTube d'une vidéo de nos chaînes (rétention, durée moyenne regardée, sources) : youtube-analytics.ts. */
export const getVideoAnalytics = (id: number, refresh = false) =>
  call<import('./youtube-analytics.ts').VideoAnalytics>(`/api/cm/videos/${id}/analytics${refresh ? '?refresh=true' : ''}`)

// Partage par groupe, invitations reçues, capacités (docs/CM_ROUTINES.md §10 ; page Partage : ./api/partage.ts)
export interface GroupShare { id: number; email: string; name?: string | null; role: CmRole; role_label?: string; status: 'pending' | 'accepted' | 'declined'; created_at?: string
  /** « Peut modifier les mots-clés » (toujours vrai en Admin) */
  keywords?: boolean }
export const getGroupShares = (id: number) => call<GroupShare[]>(`/api/cm/groups/${id}/shares`)
export const addGroupShare = (id: number, email: string, role: CmRole, keywords?: boolean) =>
  send<GroupShare>('POST', `/api/cm/groups/${id}/shares`, keywords === undefined ? { email, role } : { email, role, keywords })
export const removeGroupShare = (id: number, shareId: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}/shares/${shareId}`)
export interface Invitation {
  id: number; group_id: number; group_name: string; group_color: GroupColor | null; role: CmRole; role_label: string
  group_avatar_url?: string | null; group_description?: string | null
  owner: string | null; invited_by: string | null; accounts: number; created_at: string
  /** Adresse pas encore confirmée : accepter est refusé (on propose de renvoyer l'e-mail de confirmation). */
  needs_verification?: boolean
}
export const requestEmailVerification = () => send<{ ok?: boolean }>('POST', '/api/auth/verify-email/request')
/** Lien du mail de confirmation (page /confirmer-email) : 401 si le jeton est invalide, expiré ou d'une autre adresse. */
export const confirmEmail = (token: string) => send<{ verified: boolean }>('POST', '/api/auth/verify-email/confirm', { token })
export const getInvitations = () => call<Invitation[]>('/api/cm/invitations')
export const acceptInvitation = (id: number) => send<{ org_id?: number | null }>('POST', `/api/cm/invitations/${id}/accept`)
export const declineInvitation = (id: number) => send<{ status: string }>('POST', `/api/cm/invitations/${id}/decline`)
export interface Capabilities { can_publish_any: boolean; accounts: { key: string; platform: Platform; id: number; org_id: number | null; role: CmRole; owner: string | null; mine: boolean }[] }
export const getCapabilities = () => call<Capabilities>('/api/cm/me/capabilities')

// Mon compte (même compte que chapote.fr) : nom, mot de passe. Sécurité et connexion (appareils, vérification en
// deux étapes, clés d'accès) : api/securite.ts ; l'état de la vérification sert aussi au sommaire des Réglages.
export interface Passkey { id: number; name: string | null; created_at: string | null; last_used_at: string | null }
export interface TwoFAStatus { totp_enabled: boolean; passkeys: Passkey[]; recovery_remaining: number; required: boolean; enabled: boolean }
export const saveName = (name: string) => send<Me>('PATCH', '/api/auth/me', { name })
export const changePassword = (current_password: string, new_password: string) => send<unknown>('POST', '/api/auth/password', { current_password, new_password })
export const forgotPasswordFor = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
/** « Supprimer mon compte » : mot de passe d'un compte à mot de passe, rien pour Google ou Apple. Erreur : ApiError, à
 *  lire par `deletionErrorOutcome` de core/account-deletion.ts. */
export const deleteAccount = (password?: string) =>
  send<AccountDeleted>('DELETE', '/api/auth/me', password ? { password } : undefined)
export const get2fa = () => call<TwoFAStatus>('/api/auth/2fa/status')

// Cloche, notifications du navigateur et réglages des notifications : ./api/notifications.ts

// Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md). 404 / enabled:false = fonction éteinte.
export type AiKind = 'stats' | 'planning' | 'captions'
export interface AiPublic { enabled: boolean; provider?: string | null; policy_version?: string; retention_days?: number; min_age?: number }
export interface AiConsent { enabled: boolean; stats: boolean; planning: boolean; captions: boolean; excluded_accounts: string[]; policy_version: string | null; provider: string | null }
export interface AiAccount {
  key: string; platform: Platform; alias: string; name: string | null; owner: boolean; role: CmRole; groups: string[]
  permissions: Record<AiKind, boolean> | null; excluded: boolean
}
export interface AiStatus {
  provider: string | null; policy_version: string; consent: AiConsent; active: boolean; needs_review: boolean
  old_enough: boolean; platforms: Platform[]; accounts: AiAccount[]
}
export type AiSource = 'inscription' | 'profil' | 'chat' | 'mobile'
export const getAiPublic = () => call<AiPublic>('/api/cm/assistant/public')
export const getAiStatus = () => call<AiStatus>('/api/cm/assistant/status')
export const putAiConsent = (change: Partial<Pick<AiConsent, 'enabled' | AiKind | 'excluded_accounts'>> & { source?: AiSource }) =>
  send<AiStatus>('PUT', '/api/cm/assistant/consent', change)
export const putAiPermissions = (platform: Platform, id: number, perms: Record<AiKind, boolean>) =>
  send<AiStatus>('PUT', `/api/cm/assistant/accounts/${platform}/${id}/permissions`, perms)
export const eraseAiConversations = () => send<{ deleted: number }>('POST', '/api/cm/assistant/conversations/erase')
