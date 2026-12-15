// FICHIER COPIÉ depuis shared/cm-core/socle/types-library.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { RotationQuestion } from './storage.ts'
import type { Platform } from './types.ts'

export interface Video {
  id: number; platform: Platform; account_id: number; account_name: string | null; external_id: string
  title: string | null; url: string | null; thumbnail_url: string | null; published_at: string | null
  duration_sec: number | null; views: number | null; likes: number | null; comments: number | null
  shares: number | null; saves: number | null; via_chapote: boolean
}
export type Retention = 'keep' | 'delete_after_publish' | 'delete_after_days'
/** Question « Supprimer et publier ? » posée quand le dépôt demande de retirer des médias déjà publiés. */
export type RotationAsk = (q: RotationQuestion) => Promise<boolean>
/** Supprimer une publication en ligne : retirée du calendrier seulement (elle reste en ligne chez la plateforme). */
export interface RemovedOnline { platform: string }
export interface Source {
  id: number; provider: 'gdrive'; folder_id: string; name: string | null; url: string
  role: 'reader' | 'writer' | null; can_organize: boolean; can_upload?: boolean | null; shared_by: string | null; verified: boolean
  group_id: number | null; move_published: boolean; last_scan_at: string | null; last_error: string | null
  videos: number; new: number; created_at: string; scan?: { ok: boolean; videos?: number; added?: number; error?: string }
  auto_drafts?: boolean; recipe?: Recipe | null
}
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
export interface Asset {
  id: number; source_id: number; source_name: string | null; group_id: number | null; name: string; title: string
  caption: string | null; caption_from: 'txt' | 'user' | null; folder: string | null; mime_type: string | null
  size: number | null; duration_sec: number | null; width: number | null; height: number | null
  drive_created_at: string | null; thumbnail: string | null; drive_url: string; removed: boolean; has_cover?: boolean; kind?: 'published' | 'routine' | 'reserve' | 'waiting' | null; ref?: string | null; links?: Partial<Record<Platform, string>>; folder_url?: string | null; stream?: string
  moved_published: boolean; scheduled: number; published: number; last_published_at: string | null
}
export type AssetState = 'all' | 'new' | 'used'
export type DriveArchive = { oauth_enabled: boolean; connected: boolean; email: string | null; error: string | null; folder_url: string | null; folder_name: string }
/** Sous-dossiers d'un dossier relié (vue « comme dans le Drive »). `path` vide : la racine du dossier relié. */
export interface FolderView { source_id: number; name: string | null; path: string; videos: number; folders: { name: string; path: string; videos: number }[] }
export interface SheetVideo extends Video { embed: string | null; comments_stored: number }
export interface VideoSheet {
  id: number; title: string | null; caption: string | null; post_id: number | null; videos: SheetVideo[]
  totals: { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null }
  asset: Asset | null
}

export interface Proposal {
  id: number; org_id?: number | null; status: 'open' | 'used' | 'dismissed'; title: string | null; caption: string | null
  scheduled_at: string | null; when_from: 'path' | 'date' | null
  accounts: { key: string; name: string | null; platform: Platform }[]; asset: Asset | null; created_at: string
  /** Réglages par compte (« plateforme:id » → options de cible) ; origine : auto (dossier) ou assistant. */
  options?: Record<string, Record<string, unknown>>; origin?: 'auto' | 'assistant'
}
