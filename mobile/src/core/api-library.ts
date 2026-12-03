// FICHIER COPIÉ depuis shared/cm-core/api-library.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Bibliothèque : dossiers Google Drive partagés avec le robot de Chapote, vidéos qu'ils contiennent, brouillons
// automatiques (recette par dossier, propositions), identités Google reliées. Types et appels communs au site
// (cm/src/api.ts) et à l'app (mobile/src/lib/api.ts) : chaque projet passe son transport
// (`libraryCalls({ call, callPage })`). L'adresse de lecture d'une vidéo est dans api-paths.ts (assetStreamPath).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, scopeQuery as q, type Order, type ScopeArg, type Transport } from './api-base.ts'
import type { Platform } from './platforms.ts'

/** Dossier relié (Google Drive). */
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
/** Brouillon proposé (dossier relié ou assistant). Le serveur donne toujours `options` ({} par défaut) et `origin`
 *  (« auto » par défaut) : api/src/routers/cm_library.py. */
export interface Proposal {
  id: number; org_id?: number | null; status: 'open' | 'used' | 'dismissed'; title: string | null; caption: string | null
  scheduled_at: string | null; when_from: 'path' | 'date' | null
  accounts: { key: string; name: string | null; platform: Platform }[]; asset: Asset | null; created_at: string
  /** Réglages par compte (« plateforme:id » → options de cible) ; origine : auto (dossier) ou assistant. */
  options?: Record<string, Record<string, unknown>>; origin?: 'auto' | 'assistant'
}
/** Vidéo d'un dossier relié. */
export interface Asset {
  id: number; source_id: number; source_name: string | null; group_id: number | null; name: string; title: string
  caption: string | null; caption_from: 'txt' | 'user' | null; folder: string | null; mime_type: string | null
  size: number | null; duration_sec: number | null; width: number | null; height: number | null
  drive_created_at: string | null; thumbnail: string | null; drive_url: string; removed: boolean; has_cover?: boolean
  kind?: 'published' | 'routine' | 'reserve' | 'waiting' | null; ref?: string | null; links?: Partial<Record<Platform, string>>
  folder_url?: string | null; stream?: string
  moved_published: boolean; scheduled: number; published: number; last_published_at: string | null
}
export type AssetState = 'all' | 'new' | 'used'
/** Sous-dossiers d'un dossier relié (vue « comme dans le Drive »). `path` vide : la racine du dossier relié. */
export interface FolderView { source_id: number; name: string | null; path: string; videos: number; folders: { name: string; path: string; videos: number }[] }
/** Comptes Google reliés (connexion « Se connecter avec Google » et partage des dossiers). */
export interface Identities { account_email: string; identities: { id: number; email: string; created_at: string }[] }

/** Filtre et tri des vidéos de la bibliothèque (type littéral : passé tel quel à scopeQuery). `folder` : vidéos posées
 *  directement dans ce sous-dossier (« / » = à la racine du dossier relié). */
export type AssetsOpts = {
  source_id?: number; state?: AssetState; q?: string; sort?: string; order?: Order; limit?: number; cursor?: string | null; folder?: string
}

/** Appels de la bibliothèque, sur le transport du projet. */
export function libraryCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getRobot: () => t.call<{ enabled: boolean; email: string | null }>('/api/cm/library/robot'),
    getSources: (org: number | null) => t.call<Source[]>(`/api/cm/sources${q(org)}`),
    addSource: (org: number | null, url: string, group_id: number | null) =>
      send<Source>('POST', '/api/cm/sources', { org_id: org, url, group_id }),
    patchSource: (org: number | null, id: number, body: { group_id?: number; clear_group?: boolean; move_published?: boolean }) =>
      send<Source>('PATCH', `/api/cm/sources/${id}${q(org)}`, body),
    scanSource: (org: number | null, id: number) => send<Source>('POST', `/api/cm/sources/${id}/scan${q(org)}`),
    removeSource: (org: number | null, id: number) => send<{ ok: boolean; hint: string }>('DELETE', `/api/cm/sources/${id}${q(org)}`),
    getFolders: (org: number | null, sourceId: number, path: string) =>
      t.call<FolderView>(`/api/cm/sources/${sourceId}/folders${q(org, { path: path || undefined })}`),
    getAssetsPage: (org: number | null, opts: AssetsOpts) =>
      t.callPage<Asset>(`/api/cm/assets${q(org, { ...opts, cursor: opts.cursor || undefined })}`),
    getAsset: (org: number | null, id: number) => t.call<Asset>(`/api/cm/assets/${id}${q(org)}`),
    patchAsset: (org: number | null, id: number, body: { title?: string; caption?: string }) =>
      send<Asset>('PATCH', `/api/cm/assets/${id}${q(org)}`, body),

    // Brouillons automatiques
    analyzeSource: (org: number | null, id: number) => send<Analysis>('POST', `/api/cm/sources/${id}/analyze${q(org)}`),
    previewRecipe: (org: number | null, id: number, recipe: Recipe) =>
      send<{ recipe: Recipe; examples: RecipeExample[] }>('POST', `/api/cm/sources/${id}/recipe/preview${q(org)}`, { recipe }),
    saveRecipe: (org: number | null, id: number, recipe: Recipe, auto_drafts: boolean, backlog: boolean) =>
      send<{ source: Source; proposed: number }>('PUT', `/api/cm/sources/${id}/recipe${q(org)}`, { recipe, auto_drafts, backlog }),
    getProposalsPage: (s: ScopeArg, cursor?: string | null) =>
      t.callPage<Proposal>(`/api/cm/proposals${q(s, { limit: 30, cursor: cursor || undefined })}`),
    getProposalCount: (s: ScopeArg) => t.call<{ open: number; by_group?: Record<string, number> }>(`/api/cm/proposals/count${q(s)}`),
    getProposal: (org: number | null, id: number) => t.call<Proposal>(`/api/cm/proposals/${id}${q(org)}`),
    archiveProposals: (s: ScopeArg, sourceId?: number) =>
      send<{ archived: number }>('POST', `/api/cm/proposals/archive${q(s)}`, { source_id: sourceId ?? null }),
    dismissProposal: (org: number | null, id: number) => send<{ ok: boolean }>('POST', `/api/cm/proposals/${id}/dismiss${q(org)}`),
    /** « Lancer la programmation » depuis le lien signé de l'assistant : mêmes vérifications qu'à la main ; rend la
     *  réponse de la création de la publication (post_id). */
    launchProposal: (id: number, s: string) => send<{ post_id?: number; id?: number }>('POST', `/api/cm/proposals/${id}/launch`, { s }),

    // Identités Google
    getIdentities: () => t.call<Identities>('/api/cm/google-identities'),
    addIdentity: (credential: string) => send<Identities>('POST', '/api/cm/google-identities', { credential }),
    removeIdentity: (id: number) => send<Identities>('DELETE', `/api/cm/google-identities/${id}`),
  }
}
