// Composants qu'une app prête à une autre (docs/ARCHITECTURE.md §3, pas d'import entre deux apps) : la coque enregistre
// ceux des manifestes, l'app qui affiche les demande par leur nom.
import { lazy, type ComponentType } from 'react'

export interface AppParts {
  /** Commentaires des vidéos `ids` (« plateforme:compte:média » séparés par des virgules) ; `counted` : une plateforme
   *  en compte, même si Chapote ne peut pas encore les lire. */
  videoComments: { ids: string; canEdit: boolean; counted: boolean }
}

export type PartLoaders = { [K in keyof AppParts]?: () => Promise<{ default: ComponentType<AppParts[K]> }> }

const loaders: PartLoaders = {}
const parts = new Map<keyof AppParts, unknown>()

export function provideParts(given: PartLoaders) {
  Object.assign(loaders, given)
}

/** Composant prêté sous ce nom, chargé à la demande ; null si aucune app ne le fournit. */
export function appPart<K extends keyof AppParts>(name: K): ComponentType<AppParts[K]> | null {
  const load = loaders[name]
  if (!load) return null
  if (!parts.has(name)) parts.set(name, lazy(load))
  return parts.get(name) as ComponentType<AppParts[K]>
}
