// FICHIER COPIÉ depuis shared/cm-core/types-inbox.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { PlatformWith } from './platforms.ts'

export type CommentStatus = 'new' | 'replied' | 'hidden' | 'ignored' | 'contacted'
export interface Conversation { id: string; with: string | null; with_id: string | null; updated_at: string | null; last: string | null; last_from_me: boolean }
export interface DmMessage { id: string; text: string | null; at: string | null; from_me: boolean; from: string | null }
/** Plateformes à messages privés (capacité `dm` du registre commun : Instagram, Pages Facebook). */
export type DmPlatform = PlatformWith<'dm'>
