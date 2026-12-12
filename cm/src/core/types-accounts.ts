// FICHIER COPIÉ depuis shared/cm-core/types-accounts.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { GroupColor, Platform } from './types.ts'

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
