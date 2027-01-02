// Appels de Content : publications et cibles, brouillons, planning, statistiques, bibliothèque (Drive, propositions).
import type { AppliedOther } from '../../core/apps/content/composer/apply-others.ts'
import { hideUnavailableKinds } from '../../core/apps/content/composer/post-kinds-prefs.ts'
import { trialStatsPath, type TrialComparison } from '../../core/apps/content/composer/trial-compare.ts'
import { profileAppsPath, targetCaptionsPath } from '../../core/socle/api-paths.ts'
import { withRotationBody, withRotationConsent } from '../../core/socle/storage.ts'
import type { Account, Identities, ListOpts, Order, Rights, ScopeArg } from '../../core/socle/types-accounts.ts'
import type { Analysis, Asset, AssetState, FolderView, Proposal, Recipe, RecipeExample, RemovedOnline, RotationAsk, Source, Video, VideoSheet } from '../../core/socle/types-library.ts'
import type { Calendar, Post, Target } from '../../core/socle/types-posts.ts'
import type { DetailedStats, Overview } from '../../core/socle/types-stats.ts'
import { ApiError, appHeaders, call, callPage, putChunk, scopeQuery, send } from '../../lib/http'
import { t } from '../../lib/i18n'
import type { VideoAnalytics } from './insights/youtube-analytics.ts'

const q = scopeQuery

/** Fichiers d'une publication, lus avec la session : fichier principal (vidéo, image ou son), diapo, miniature. */
export const postMediaPath = (id: number) => `/api/cm/posts/${id}/video`
export const postItemPath = (id: number, index: number) => `/api/cm/posts/${id}/items/${index}`
export const postThumbnailPath = (id: number) => `/api/cm/posts/${id}/thumbnail`
/** Lien signé (10 minutes) d'un fichier lourd : le navigateur l'écrit sur le disque en flux, sans le garder en mémoire. */
export const postDownloadLink = (id: number, link: { kind: 'video' | 'item'; index?: number }) =>
  send<{ url: string }>('POST', `/api/cm/posts/${id}/download-link?kind=${link.kind}${link.index != null ? `&index=${link.index}` : ''}`)
/** Vidéo TikTok avec la couverture importée : `ready` faux tant qu'elle se prépare (redemander), puis son lien signé. */
export const tiktokVideo = (id: number) => send<{ ready: boolean; url?: string }>('POST', `/api/cm/posts/${id}/tiktok-video`)
export const RIGHTS_LABEL: Record<Rights, string> = { public_domain: 'Domaine public', protected: 'Œuvre protégée', unknown: 'Droits inconnus' }
export const RIGHTS_WARNING = '⚠️ Œuvre protégée : risque de réclamation de droits d’auteur (Content ID, son coupé, vidéo bloquée).'
/** `references` : fusion (null efface une clé), à tout statut comme les droits. */
export const patchPost = (id: number, body: { title?: string; rights?: Rights; rights_note?: string; references?: Record<string, string | null> }) =>
  send<Post>('PATCH', `/api/cm/posts/${id}`, body)
/** Types indisponibles masqués dans la grille de Nouvelle publication : préférence du compte, commune au site et à
 *  l'app, rangée avec les préférences d'interface. */
export const getHideUnavailableKinds = () => call<unknown>(profileAppsPath()).then(hideUnavailableKinds)
export const saveHideUnavailableKinds = (hide: boolean) => send<unknown>('PATCH', profileAppsPath(), { hide_unavailable_kinds: hide })
export const getOverview = (s: ScopeArg, days: number) => call<Overview>(`/api/cm/overview${q(s, { days })}`)
export const getVideos = (s: ScopeArg, opts: { platform?: string; sort?: string; order?: Order; limit?: number; days?: number }) =>
  call<Video[]>(`/api/cm/videos${q(s, opts)}`)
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
export const getTrialStats = (postId: number) => call<TrialComparison>(trialStatsPath(postId))
// Brouillons (page Brouillons) : publication prête, rien ne part (cibles DRAFT) jusqu'à « Programmer ».
export const getDrafts = (s: ScopeArg) => call<{ items: Post[] }>(`/api/cm/drafts${q(s)}`)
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
/** « Lancer la programmation » depuis le lien signé de l'Assistant. */
export const launchProposal = (id: number, s: string) => send<{ post_id?: number }>('POST', `/api/cm/proposals/${id}/launch`, { s })
export const analyzeSource = (org: number | null, id: number) => send<Analysis>('POST', `/api/cm/sources/${id}/analyze${q(org)}`)
export const previewRecipe = (org: number | null, id: number, recipe: Recipe) =>
  send<{ recipe: Recipe; examples: RecipeExample[] }>('POST', `/api/cm/sources/${id}/recipe/preview${q(org)}`, { recipe })
export const saveRecipe = (org: number | null, id: number, recipe: Recipe, auto_drafts: boolean, backlog: boolean) =>
  send<{ source: Source; proposed: number }>('PUT', `/api/cm/sources/${id}/recipe${q(org)}`, { recipe, auto_drafts, backlog })
export const getProposalsPage = (s: ScopeArg, cursor?: string | null) =>
  callPage<Proposal>(`/api/cm/proposals${q(s, { limit: 30, cursor: cursor || undefined })}`)
export const getProposal = (org: number | null, id: number) => call<Proposal>(`/api/cm/proposals/${id}${q(org)}`)
export const archiveProposals = (s: ScopeArg, sourceId?: number) =>
  send<{ archived: number }>('POST', `/api/cm/proposals/archive${q(s)}`, { source_id: sourceId ?? null })
export const dismissProposal = (org: number | null, id: number) => send<{ ok: boolean }>('POST', `/api/cm/proposals/${id}/dismiss${q(org)}`)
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
/** `folder` : vidéos posées directement dans ce sous-dossier (« / » = à la racine du dossier relié). */
export const getAssetsPage = (org: number | null, opts: { source_id?: number; state?: AssetState; q?: string; sort?: string; order?: Order; limit?: number; cursor?: string | null; folder?: string }) =>
  callPage<Asset>(`/api/cm/assets${q(org, { ...opts, cursor: opts.cursor || undefined })}`)
export const getAsset = (org: number | null, id: number) => call<Asset>(`/api/cm/assets/${id}${q(org)}`)
export const patchAsset = (org: number | null, id: number, body: { title?: string; caption?: string }) =>
  send<Asset>('PATCH', `/api/cm/assets/${id}${q(org)}`, body)
export const getIdentities = () => call<Identities>('/api/cm/google-identities')
export const addIdentity = (credential: string) => send<Identities>('POST', '/api/cm/google-identities', { credential })
export const removeIdentity = (id: number) => send<Identities>('DELETE', `/api/cm/google-identities/${id}`)
// Fiche vidéo (la même vidéo sur chaque plateforme)
export const getVideoSheet = (org: ScopeArg, id: number) => call<VideoSheet>(`/api/cm/videos/${id}/sheet${q(org)}`)
/** Analytics YouTube d'une vidéo de nos chaînes (rétention, durée moyenne regardée, sources) : youtube-analytics.ts. */
export const getVideoAnalytics = (id: number, refresh = false) =>
  call<VideoAnalytics>(`/api/cm/videos/${id}/analytics${refresh ? '?refresh=true' : ''}`)
