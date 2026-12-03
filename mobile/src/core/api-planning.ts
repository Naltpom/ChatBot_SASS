// FICHIER COPIÉ depuis shared/cm-core/api-planning.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Publications : cibles (une par compte), calendrier, brouillons, actions sur une cible. Types des réponses de l'API
// et appels, communs au site (cm/src/api.ts) et à l'app (mobile/src/lib/api.ts) : chaque projet passe son transport
// (`planningCalls({ call, callPage })`) et réexporte les fonctions sous les mêmes noms qu'avant. L'envoi des fichiers
// (morceaux, couverture : partPath, coverPath, upload-plan.ts) reste dans chaque projet. Logique pure du calendrier :
// planning-calendar.ts ; menu des cartes : planning-actions.ts.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, scopeQuery as q, type Order, type ScopeArg, type Transport } from './api-base.ts'
import type { Platform, PostKind } from './platforms.ts'
import type { Rights, TargetStatus } from './types.ts'
import type { Video } from './api-stats.ts'

/** Une publication sur un compte. */
export interface Target {
  id: number; post_id: number; platform: Platform; account_id: number; account_name: string | null
  scheduled_at: string; options: Record<string, any>; status: TargetStatus; external_id: string | null
  url: string | null; fail_reason: string | null; error_message: string | null; notice: string | null
  published_at: string | null; can_edit: boolean; can_retry: boolean; can_cancel?: boolean; is_draft?: boolean
  /** À publier à la main : publication programmée coupée pour la plateforme (Administration → Diffusion). */
  is_manual?: boolean
}
/** Publication Chapote (une vidéo, une image, un texte ou un carrousel) et ses cibles. */
export interface Post {
  id: number; org_id?: number | null; title: string; caption: string | null; file_name: string | null; video_size: number
  duration_sec: number | null; status: string; has_media: boolean; created_at: string; targets: Target[]
  rights?: Rights | null; rights_note?: string | null; rights_warning?: string | null
  /** Nature (absent : vidéo, serveur plus ancien) ; carrousel : nombre d'éléments. */
  kind?: PostKind; item_count?: number | null
  /** Brouillon : mis de côté le … (null : publication ordinaire). */
  draft_at?: string | null
  /** GET /posts/{id} : cibles sur des comptes que cette personne ne voit pas (tiroir partagé). */
  hidden_targets?: number
  /** Valeurs des références de la publication ({clé: valeur}, ex. url_music), citées par les mots-clés
   *  ({url_music}) ; le serveur ne rend que des chaînes (une clé effacée disparaît). Absent : serveur plus ancien. */
  references?: Record<string, string>
  /** Version d'essai Instagram : la publication principale (ses références valent pour celle-ci tant qu'elle n'a pas
   *  les siennes). */
  variant_of?: number | null
}
/** Réponse de POST /posts : morceaux attendus de la vidéo (`part_size`, `part_count`), carrousel : morceaux de chaque
 *  élément ; `ready` : rien à envoyer (vidéo de la bibliothèque, texte). */
export interface CreatePostResponse {
  post_id: number; part_size?: number; part_count?: number; ready?: boolean
  /** Carrousel : nombre de morceaux de chaque élément (PUT /posts/{id}/items/{index}/parts/{n}). */
  items?: { index: number; part_count: number }[]
}
/** Supprimer une publication en ligne : retirée du calendrier seulement (elle reste en ligne chez la plateforme). */
export interface RemovedOnline { platform: string }

/** Nature de la publication d'un élément du calendrier (absente : serveur plus ancien, ou vidéo relevée hors
 *  Chapote) et nombre d'éléments d'un carrousel : marque de nature sur les cartes du planning. */
export interface CalendarKind { post_kind?: PostKind | null; item_count?: number | null }
/** Élément du calendrier : vidéo relevée (passé) ou cible (programmée, en échec, publiée). `group` : clé de
 *  regroupement donnée par l'API (« p123 » : même publication). */
export type CalendarItem =
  | (Video & CalendarKind & { kind: 'video'; at: string; group?: string })
  | (Target & CalendarKind & { kind: 'target'; at: string; title: string; group?: string; rights?: Rights | null; variant_of?: number | null })
export interface CalendarDay { day: string; followers: number | null; views: number | null; followers_delta: number | null; views_delta: number | null }
export interface Calendar { start: string; end: string; items: CalendarItem[]; days: CalendarDay[] }

/** Filtre de la liste des publications (GET /posts) : à venir, publiées, en échec, brouillons TikTok, à faire. */
export type PostsStatus = 'upcoming' | 'published' | 'failed' | 'inbox' | 'action'
export type PostsOpts = { q?: string; status?: PostsStatus; order?: Order; limit?: number }

/** « ?only_targets=1,2 » : seulement ces cibles (celles que la personne a confirmées) ; rien sans liste. */
const only = (targets?: readonly number[]) => (targets ? `?only_targets=${targets.join(',')}` : '')

/** Appels des publications, sur le transport du projet. */
export function planningCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getPosts: (s: ScopeArg, start: Date, end: Date, opts: PostsOpts = {}) =>
      t.call<Post[]>(`/api/cm/posts${q(s, { start: start.toISOString(), end: end.toISOString(), ...opts })}`),
    getCalendar: (s: ScopeArg, start: Date, end: Date, search?: string) =>
      t.call<Calendar>(`/api/cm/calendar${q(s, { start: start.toISOString(), end: end.toISOString(), ...(search ? { q: search } : {}) })}`),
    getPost: (id: number) => t.call<Post>(`/api/cm/posts/${id}`),
    createPost: (body: unknown) => send<CreatePostResponse>('POST', '/api/cm/posts', body),
    submitPost: (id: number) => send<Post>('POST', `/api/cm/posts/${id}/submit`),
    /** Annule ce qui n'est pas encore parti. `onlyTargets` : seulement ces cibles ; `deleted` : plus rien n'est à
     *  venir, le fichier est effacé. */
    deletePost: (id: number, onlyTargets?: readonly number[]) =>
      send<{ ok: boolean; deleted?: boolean }>('DELETE', `/api/cm/posts/${id}${only(onlyTargets)}`),
    patchTarget: (id: number, body: { scheduled_at?: string; options?: Record<string, unknown> }) =>
      send<Target>('PATCH', `/api/cm/targets/${id}`, body),
    publishNow: (id: number) => send<Target>('POST', `/api/cm/targets/${id}/publish-now`),
    cancelTarget: (id: number) => send<Target>('POST', `/api/cm/targets/${id}/cancel`),
    removePublished: (targetId: number) => send<RemovedOnline>('DELETE', `/api/cm/targets/${targetId}/published`),
    removeVideo: (videoId: number) => send<RemovedOnline>('DELETE', `/api/cm/videos/${videoId}`),

    // Brouillons : publication prête dont les cibles restent DRAFT (rien ne part tant qu'on ne la programme pas).
    getDrafts: (s: ScopeArg) => t.call<{ items: Post[] }>(`/api/cm/drafts${q(s)}`),
    getDraftCount: (s: ScopeArg) => t.call<{ n: number }>(`/api/cm/drafts/count${q(s)}`),
    /** Programmée → brouillon (`onlyTargets` : seulement ces cibles) : elles ne partent plus. */
    holdPost: (id: number, onlyTargets?: readonly number[]) => send<Post>('POST', `/api/cm/posts/${id}/hold${only(onlyTargets)}`),
    /** Brouillon → programmée : à `scheduled_at`, tout de suite (`now`), sinon à l'heure prévue si elle est à venir. */
    scheduleDraft: (id: number, body: { scheduled_at?: string; now?: boolean } = {}) =>
      send<Post>('POST', `/api/cm/posts/${id}/schedule`, body),

    retryTarget: (id: number) => send<Target>('POST', `/api/cm/targets/${id}/retry`, {}),
    /** Brouillon TikTok publié à la main dans l'app (lien facultatif). */
    markPublished: (id: number, url?: string) => send<Target>('POST', `/api/cm/targets/${id}/published`, url ? { url } : {}),
    /** Publiée à la main (prévue, ratée ou brouillon) : ne partira plus. */
    publishedByHand: (id: number, url?: string) => send<Target>('POST', `/api/cm/targets/${id}/published-by-hand`, url ? { url } : {}),
    /** Lien d'une publication publiée, corrigé (vide = retiré). */
    fixLink: (id: number, url: string) => send<Target>('PUT', `/api/cm/targets/${id}/link`, { url }),
    /** Brouillon TikTok supprimé dans l'app : renvoyé (même vidéo, même légende). */
    resendDraft: (id: number) => send<Target>('POST', `/api/cm/targets/${id}/resend-draft`),
    /** Droits d'auteur et références (`references` : fusion, null efface une clé), à tout statut. L'app ne modifie
     *  pas les références (lecture seule) : elle n'envoie simplement pas ce champ. */
    patchPost: (id: number, body: { rights?: Rights; rights_note?: string; references?: Record<string, string | null> }) =>
      send<Post>('PATCH', `/api/cm/posts/${id}`, body),
    /** Lien signé (10 min) pour télécharger la vidéo ou la miniature d'une publication dans le navigateur. */
    downloadLink: (id: number, kind: 'video' | 'thumbnail') =>
      send<{ url: string }>('POST', `/api/cm/posts/${id}/download-link?kind=${kind}`),
  }
}
