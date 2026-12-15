// Ce qu'une app prête à une autre (docs/ARCHITECTURE.md §3, pas d'import entre deux apps) : apps/parts.ts les fournit
// avant le premier écran, l'app qui les affiche les demande par leur nom.
import type { ComponentType } from 'react'
import type { Comment } from './api'

/** Brouillons de réponse partagés par les cartes d'une même liste (une cellule recyclée garde son texte). */
export type CommentDrafts = object

export interface AppParts {
  /** Carte d'un commentaire, ses brouillons et les modifications appliquées à une liste (Community). */
  comments: {
    Card: ComponentType<{ c: Comment; canEdit: boolean; drafts: CommentDrafts; onChanged: (c: Comment | null) => void }>
    useDrafts: () => CommentDrafts
    applyChanges: (items: Comment[], changed: Record<number, Comment | null>, status: string) => Comment[]
  }
}

const given: Partial<AppParts> = {}

export function provideParts(parts: Partial<AppParts>) {
  Object.assign(given, parts)
}

export function appPart<K extends keyof AppParts>(name: K): AppParts[K] {
  const part = given[name]
  if (!part) throw new Error(`Partie ${name} non fournie`)
  return part
}
