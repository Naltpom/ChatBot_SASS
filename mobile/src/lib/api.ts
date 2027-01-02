// Appels à l'API de cm.chapote.fr, les mêmes que le site (copie de cm/src/lib/api.ts), avec la session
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
import type { AccountStatus, GroupColor, Platform, RetentionDays, RetentionPurged, StorageInfo } from '../core/socle/types.ts'
import type { AppliedOther } from '../core/apps/content/composer/apply-others.ts'
import { withRotationBody, withRotationConsent } from '../core/socle/storage.ts'
import { isPlatformWith, oauthPath, PLATFORM_IDS, PLATFORM_LABEL, platformDef, type PostKind } from '../core/socle/platforms.ts'
import { profileAppsPath, targetCaptionsPath } from '../core/socle/api-paths.ts'
import type { AppsPrefs } from '../core/socle/apps.ts'
import { hideUnavailableKinds } from '../core/apps/content/composer/post-kinds-prefs.ts'
import type { PublicConfig } from '../core/socle/sso.ts'
import { testerFailurePath, type TesterFailureBody, type TesterFailureResult, type TesterPlatform } from '../core/apps/espace/accounts/meta-testers.ts'
import type { AccountDeleted } from '../core/apps/espace/settings/account-deletion.ts'
import { publishableAccounts } from '../core/socle/networks.ts'
import type { KeywordTargets } from '../core/socle/keyword-targets.ts'
import type { CmRole, Creator, CreatorInfo, GroupAddStatus, GroupBody, Identities, ListOpts, Order, Rights, TargetStatus, Transfer } from '../core/socle/types-accounts.ts'
export type { CmRole, Creator, CreatorInfo, GroupAddStatus, Identities, ListOpts, Order, Rights, TargetStatus, Transfer }
import type { AiAccount, AiConsent, AiKind, AiStatus } from '../core/socle/types-ai.ts'
export type { AiAccount, AiConsent, AiKind, AiStatus }
import type { CommentStatus, Conversation, DmMessage, DmPlatform } from '../core/socle/types-inbox.ts'
export type { CommentStatus, Conversation, DmMessage, DmPlatform }
import type { BetaAccounts, BetaPrice, BetaRole, LaunchStatus } from '../core/socle/types-launch.ts'
export type { BetaAccounts, BetaPrice, BetaRole, LaunchStatus }
import type { Analysis, Asset, AssetState, DatePattern, DriveArchive, FolderView, Recipe, RecipeExample, RemovedOnline, Retention, RotationAsk, SheetVideo, Source, Video, VideoSheet } from '../core/socle/types-library.ts'
export type { Analysis, Asset, AssetState, DatePattern, DriveArchive, FolderView, Recipe, RecipeExample, RemovedOnline, Retention, RotationAsk, SheetVideo, Source, Video, VideoSheet }
import type { NotifKind } from '../core/socle/types-notifications.ts'
export type { NotifKind }
import type { TwoFAChallenge } from '../core/socle/types-security.ts'
export type { TwoFAChallenge }
import type { AccountStats, CalendarDay, DetailedStats, GroupStats, Metric, PlatformStats, StatRow } from '../core/socle/types-stats.ts'
import type { Account, AccountRequest, Group, Identity, Me, Scope, Space, Stats, Storage } from '../core/socle/types-accounts.ts'
export type { Account, AccountRequest, Group, Identity, Me, Scope, Space, Stats, Storage }
import type { Config } from '../core/socle/types-config.ts'
export type { Config }
import type { Comment, InboxAccount, InboxVideo, KeywordRule, KeywordRuleIn, KeywordSend } from '../core/socle/types-inbox.ts'
export type { Comment, InboxAccount, InboxVideo, KeywordRule, KeywordRuleIn, KeywordSend }
import type { BetaEntry, BetaForm, LaunchAccess, LaunchMe } from '../core/socle/types-launch.ts'
export type { BetaEntry, BetaForm, LaunchAccess, LaunchMe }
import type { Proposal } from '../core/socle/types-library.ts'
export type { Proposal }
import type { Notif } from '../core/socle/types-notifications.ts'
export type { Notif }
import type { CalendarItem, Post, Target } from '../core/socle/types-posts.ts'
export type { CalendarItem, Post, Target }
import type { Invitation, InviteLink } from '../core/socle/types-sharing.ts'
export type { Invitation, InviteLink }
import type { Overview, SeriesPoint, SeriesValues } from '../core/socle/types-stats.ts'
import type { GroupAddResult, ScopeArg } from '../core/socle/types-accounts.ts'
export type { GroupAddResult }
import type { Calendar } from '../core/socle/types-posts.ts'
export type { Calendar }
export type { Overview, SeriesPoint, SeriesValues }
export type { AccountStats, CalendarDay, DetailedStats, GroupStats, Metric, PlatformStats, StatRow }
export type { AccountStatus, GroupColor, Platform }
// Plateformes : registre partagé (src/core/socle/platforms.ts) ; ces exports restent pour les écrans qui les importent d'ici.
/** Les plateformes, dans l'ordre du registre. */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
export { PLATFORM_LABEL }
/** Nature d'une publication : vidéo (toutes), image et texte (Threads, Facebook, LinkedIn), carrousel (Threads, LinkedIn). */
export type { PostKind }
export const POST_KINDS: PostKind[] = ['video', 'image', 'text', 'carousel']

export const RIGHTS_LABEL: Record<Rights, string> = { public_domain: 'Domaine public', protected: 'Œuvre protégée', unknown: 'Droits inconnus' }
export const RIGHTS_WARNING = '⚠️ Œuvre protégée : risque de réclamation de droits d’auteur (Content ID, son coupé, vidéo bloquée).'
export const isRisky = (r: Rights | null | undefined) => r === 'protected' || r === 'unknown'
/** État d'un stockage (docs/CM_ROUTINES.md §9). */
export type StorageState = 'ok' | 'almost_full' | 'full' | 'missing'
export const getStorage = (org: number | null) => call<Storage>(`/api/cm/drive/storage${q(org)}`)
/** Durée de conservation des médias publiés de mon tiroir (null : jamais). */
export const putRetention = (retention_days: RetentionDays | null) => send<StorageInfo>('PUT', '/api/cm/storage/retention', { retention_days })
/** « Vider maintenant » : applique tout de suite la conservation choisie de mon tiroir. */
export const purgeRetention = () => send<RetentionPurged>('POST', '/api/cm/storage/retention/purge')
export const putStorage = (org: number | null, body: { quota_gb: number | null; retention: Retention; delete_after_days?: number | null }) =>
  send<Storage>('PUT', `/api/cm/drive/storage${q(org)}`, body)
/** Plusieurs stockages par espace (docs/CM_ROUTINES.md §9). */
export interface DriveStorage {
  id: number; name: string | null; position: number; email: string | null; folder_url: string | null
  assign: { accounts?: [Platform, number][]; groups?: number[] } | null; state: StorageState; error?: string | null
}
export const getStorages = (org: number | null) => call<Storage & { storages: DriveStorage[] }>(`/api/cm/drive/storages${q(org)}`)
export const GROUP_COLORS: GroupColor[] = ['blue', 'sky', 'cyan', 'teal', 'emerald', 'green', 'lime', 'amber', 'orange', 'brown', 'red', 'rose', 'pink', 'purple', 'indigo', 'slate']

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

export const getLaunchStatus = () => fetchLaunchStatus<LaunchStatus>()
export const getLaunchMe = () => call<LaunchMe>('/api/cm/launch/me')
export const saveBetaForm = (f: BetaForm & { name?: string }) => call<LaunchMe>('/api/cm/launch/me', { method: 'PUT', body: JSON.stringify({ ...f, lang: getLang() }) })
export const leaveWaitlist = () => call<LaunchMe>('/api/cm/launch/me', { method: 'DELETE' })
export const login = (email: string, password: string) => send<Me | TwoFAChallenge>('POST', '/api/auth/login', { email, password })
export const register = (name: string, email: string, password: string) =>
  send<Me>('POST', '/api/auth/register', { name, email, password, account_type: 'perso', invites: [] })
export const logout = () => send<{ ok: boolean }>('POST', '/api/auth/logout', {})
/** « Supprimer mon compte » : mot de passe d'un compte à mot de passe, rien pour Google ou Apple. Erreur : ApiError, à
 *  lire par `deletionErrorOutcome` de core/account-deletion.ts. */
export const deleteAccount = (password?: string) =>
  send<AccountDeleted>('DELETE', '/api/auth/me', password ? { password } : undefined)
export const publicConfig = () => getPublic<PublicConfig>('/api/cm/public-config')

// cm
export const getConfig = () => call<Config>('/api/cm/config')
export const getSpaces = () => call<Space[]>('/api/cm/spaces')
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
export const getGroups = (org: number | null) => call<Group[]>(`/api/cm/groups${q(org)}`)
/** Tous mes groupes et ceux partagés avec moi, chacun avec son tiroir (org_id : null = à moi, -N). */
export const getAllGroups = () => call<(Group & { org_id: number | null })[]>('/api/cm/groups?scope=all')
export const createGroup = (org: number | null, body: GroupBody) => send<Group>('POST', '/api/cm/groups', { org_id: org, ...body })
export const updateGroup = (org: number | null, id: number, body: GroupBody) => send<Group>('PATCH', `/api/cm/groups/${id}${q(org)}`, body)
export const deleteGroup = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/groups/${id}${q(org)}`)
export const addAccountsToGroup = (org: number | null, target: { group_id: number } | { group_name: string }, accounts: { platform: Platform; account_id: number }[]) =>
  send<GroupAddResult>('POST', `/api/cm/groups/add-accounts${q(org)}`, { ...target, accounts })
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
/** Vidéo TikTok avec la couverture importée : `ready` faux tant qu'elle se prépare (redemander), puis son lien signé. */
export const tiktokVideo = (id: number) => send<{ ready: boolean; url?: string }>('POST', `/api/cm/posts/${id}/tiktok-video`)
export const downloadLink = (id: number, kind: 'video' | 'thumbnail' | 'item', index?: number) =>
  send<{ url: string }>('POST', `/api/cm/posts/${id}/download-link?kind=${kind}${kind === 'item' ? `&index=${index ?? 0}` : ''}`)
export const patchPost = (id: number, body: { title?: string; rights?: Rights; rights_note?: string }) => send<Post>('PATCH', `/api/cm/posts/${id}`, body)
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
// Drive d'archivage des publications de l'outil (connexion Google « drive.file »)
export const startDriveOAuth = (org: number | null, name?: string) =>
  send<{ authorize_url: string }>('POST', '/api/cm/drive/oauth/start', name ? { org_id: org, name } : { org_id: org })
export const exchangeDriveOAuth = (code: string, state: string) =>
  send<DriveArchive & { org_id: number | null }>('POST', '/api/cm/drive/oauth/exchange', { code, state })
export const getRobot = () => call<{ enabled: boolean; email: string | null }>('/api/cm/library/robot')
export const getSources = (org: number | null) => call<Source[]>(`/api/cm/sources${q(org)}`)
export const addSource = (org: number | null, url: string, group_id: number | null) =>
  send<Source>('POST', '/api/cm/sources', { org_id: org, url, group_id })
export const patchSource = (org: number | null, id: number, body: { group_id?: number; clear_group?: boolean; move_published?: boolean }) =>
  send<Source>('PATCH', `/api/cm/sources/${id}${q(org)}`, body)
export const scanSource = (org: number | null, id: number) => send<Source>('POST', `/api/cm/sources/${id}/scan${q(org)}`)
export const removeSource = (org: number | null, id: number) => send<{ ok: boolean; hint: string }>('DELETE', `/api/cm/sources/${id}${q(org)}`)
export const getFolders = (org: number | null, sourceId: number, path: string) =>
  call<FolderView>(`/api/cm/sources/${sourceId}/folders${q(org, { path: path || undefined })}`)
/** Espaces de la personne qui ont des vidéos (bibliothèque vide dans l'espace affiché). */
/** `folder` : vidéos posées directement dans ce sous-dossier (« / » = à la racine du dossier relié). */
export const getAssetsPage = (org: number | null, opts: { source_id?: number; state?: AssetState; q?: string; sort?: string; order?: Order; limit?: number; cursor?: string | null; folder?: string }) =>
  callPage<Asset>(`/api/cm/assets${q(org, { ...opts, cursor: opts.cursor || undefined })}`)
export const getAsset = (org: number | null, id: number) => call<Asset>(`/api/cm/assets/${id}${q(org)}`)
export const patchAsset = (org: number | null, id: number, body: { title?: string; caption?: string }) =>
  send<Asset>('PATCH', `/api/cm/assets/${id}${q(org)}`, body)
export const getIdentities = () => call<Identities>('/api/cm/google-identities')
export const removeIdentity = (id: number) => send<Identities>('DELETE', `/api/cm/google-identities/${id}`)

// Transferts de comptes
export const transferAccount = (org: number | null, a: Account, body: { to_email: string }) =>
  send<{ pending: boolean; message: string }>('POST', `/api/cm/accounts/${a.platform}/${a.id}/transfer`, { org_id: org, ...body })
export const getTransfers = () => call<{ incoming: Transfer[]; outgoing: Transfer[] }>('/api/cm/transfers')
export const acceptTransfer = (id: number, org_id: number | null) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/transfers/${id}/accept`, { org_id })
export const declineTransfer = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/transfers/${id}/decline`)
export const cancelTransfer = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/transfers/${id}`)
export const getAccountRequests = () => call<{ incoming: AccountRequest[]; outgoing: AccountRequest[] }>('/api/cm/account-requests')
export const requestAccount = (claim_token: string, org_id: number | null, message?: string) =>
  send<{ request: AccountRequest; message: string }>('POST', '/api/cm/account-requests', { claim_token, org_id, message: message || undefined })
export const acceptAccountRequest = (id: number) => send<{ moved: boolean; moved_targets: number }>('POST', `/api/cm/account-requests/${id}/accept`)
export const declineAccountRequest = (id: number) => send<{ ok: boolean }>('POST', `/api/cm/account-requests/${id}/decline`)
export const cancelAccountRequest = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/account-requests/${id}`)
export const disputeAccountRequest = (id: number, message: string) => send<{ ok: boolean; message: string }>('POST', `/api/cm/account-requests/${id}/dispute`, { message })

/** « Traité MCP » d'un commentaire : type et libellés communs (../core/references.ts). */
export type { AgentAction, CommentAgent } from '../core/socle/references.ts'
export const getInboxAccounts = (s: ScopeArg) => call<InboxAccount[]>(`/api/cm/inbox/accounts${q(s)}`)
export const getCommentsPage = (s: ScopeArg, opts: { status?: string; q?: string; sort?: string; order?: Order; cursor?: string | null; videos?: string; media?: string }) =>
  callPage<Comment>(`/api/cm/inbox/comments${q(s, { ...opts, limit: 30, cursor: opts.cursor || undefined })}`)
export const getInboxVideos = (s: ScopeArg) => call<InboxVideo[]>(`/api/cm/inbox/videos${q(s)}`)
export const syncInbox = (org: number | null) => send<{ comments: number; notices: string[] }>('POST', `/api/cm/inbox/sync${q(org)}`)
export const commentAction = (org: number | null, id: number, action: 'reply' | 'hide' | 'private-reply' | 'ignore' | 'contacted' | 'reopen', text?: string) =>
  send<Comment>('POST', `/api/cm/comments/${id}/${action}${q(org)}`, text ? { text } : undefined)
export const getRulePeople = (org: number | null, rule_id: number) => call<Comment[]>(`/api/cm/inbox/keyword${q(org, { rule_id })}`)
export const getKeywordRules = (org: number | null) => call<KeywordRule[]>(`/api/cm/inbox/keyword-rules${q(org)}`)
export const getKeywordTargets = (org: number | null) => call<KeywordTargets>(`/api/cm/inbox/keyword-targets${q(org)}`)
export const createKeywordRule = (org: number | null, body: KeywordRuleIn) => send<KeywordRule>('POST', `/api/cm/inbox/keyword-rules${q(org)}`, body)
export const updateKeywordRule = (org: number | null, id: number, body: Partial<KeywordRuleIn>) =>
  send<KeywordRule>('PATCH', `/api/cm/inbox/keyword-rules/${id}${q(org)}`, body)
export const deleteKeywordRule = (org: number | null, id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/inbox/keyword-rules/${id}${q(org)}`)
export const getKeywordSends = (org: number | null, id: number) => call<KeywordSend[]>(`/api/cm/inbox/keyword-rules/${id}/sends${q(org)}`)
/** Messages d'Instagram par défaut : valeur par défaut du paramètre `platform` de l'API des messages, pas une règle
 *  d'affichage (même valeur dans cm/src/apps/community/api.ts). */
export const DM_DEFAULT: DmPlatform = 'instagram'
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
export const getVideoSheet = (org: number | null, id: number) => call<VideoSheet>(`/api/cm/videos/${id}/sheet${q(org)}`)

// Périmètre (docs/CM_ROUTINES.md §10) : droits par compte, invitations, partage par groupe, espace perso.
export interface Capability { key: string; platform: Platform; id: number; org_id: number | null; role: CmRole; owner: string | null; mine: boolean }
export const getCapabilities = () => call<{ can_publish_any: boolean; accounts: Capability[] }>('/api/cm/me/capabilities')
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

export const getIdentity = () => call<Identity>('/api/cm/mobile/identity')
export const putIdentity = (body: { first_name: string; last_name: string; birth_date: string; accept_terms: boolean }) =>
  send<Identity>('PUT', '/api/cm/mobile/identity', body)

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

// Question courte au moment d'un abandon (api/src/cm/apps/espace/mobile/router.py). Chaque avis part avec la version de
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

