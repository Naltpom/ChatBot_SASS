// Saisie de la Nouvelle publication gardée sur le téléphone (appel, notification, app fermée) : ce qui se reprend à
// la réouverture.
import type { PostKind, Rights } from '../../../lib/api'
import type { PickedVideo } from './compose-pickers'
import { isThreadsTextKind, threadsKindHasContent, type ThreadsKindState } from './threads-kind.ts'

export const DRAFT_MAX_AGE_MS = 7 * 864e5

export interface ComposeDraft {
  title: string
  caption: string
  picked: string[]
  when: 'now' | 'at'
  at: string
  sameTime: boolean
  video: PickedVideo | null
  rights: Rights | ''
  rightsNote: string
  savedAt: number
  step?: 1 | 2 | 3
  kids?: '' | 'yes' | 'no'
  ai?: boolean
  kind?: PostKind
  image?: PickedVideo | null
  items?: PickedVideo[]
  sound?: PickedVideo | null
  /** Fichier d'une story ou d'un document. */
  attachment?: PickedVideo | null
  threads?: ThreadsKindState
}

/** Une saisie par personne sur le téléphone. */
export const draftKeyOf = (userId: number | undefined) => `cm.draft.new.${userId ?? 0}`

/** Brouillon à reprendre : moins de 7 jours, et un texte, un fichier ou une saisie Threads. */
export function draftUsable(d: ComposeDraft, now: number): boolean {
  if (now - d.savedAt > DRAFT_MAX_AGE_MS) return false
  return !!(d.title || d.caption || d.video || d.image || d.sound || d.items?.length || d.attachment || (d.kind && isThreadsTextKind(d.kind) && threadsKindHasContent(d.threads)))
}

/** Étape où reprendre (null : rester à la première) ; celle des réglages reprend aux comptes. */
export function draftStep(d: ComposeDraft): 1 | 2 | null {
  if (!d.step) return null
  const media = d.video || d.image || d.sound || d.items?.length || d.attachment || d.kind === 'text' || (d.kind && isThreadsTextKind(d.kind))
  if (!media) return null
  return d.step === 3 ? 2 : d.step
}
