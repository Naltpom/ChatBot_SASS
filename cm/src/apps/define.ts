import type { ComponentType } from 'react'
import type { PartLoaders } from '../lib/app-parts'

export type PageLoader = () => Promise<{ default: ComponentType<never> }>
export interface Where { pathname: string; search: string; hash: string }
type Params = Record<string, string | undefined>

/** Une adresse d'une app. `path` complet (sauf `index`) ; `title` (barre du haut) et `back` (flèche sur téléphone)
 *  valent aussi pour les adresses dessous ; `tabTitle` : titre de l'onglet pour cette adresse exacte. */
export interface AppRoute {
  path?: string
  index?: boolean
  page?: PageLoader
  props?: Record<string, unknown>
  redirect?: string | ((where: Where, params: Params) => string)
  title?: string
  tabTitle?: string
  back?: string | ((params: Params) => string)
  /** Libellé de la flèche qui ramène ici. */
  backLabel?: string
  /** Hors de la garde des apps, dans une app qui en a une. */
  open?: boolean
  children?: AppRoute[]
}

export interface AppManifest {
  id: string
  /** Pages réservées aux apps disponibles pour la personne (garde de la coque). */
  gated?: boolean
  /** Cadre autour des pages de l'app (un composant qui rend <Outlet />). */
  frame?: PageLoader
  /** Titres et retours seulement pour un superadmin ; pour les autres, adresse inconnue. */
  superadminOnly?: boolean
  /** Retour par défaut d'une adresse de l'app sans `back` propre. */
  backOf?: (path: string) => string | null
  /** Libellés de flèche pour des retours qui ne sont pas une adresse de route (requête comprise). */
  backLabels?: Record<string, string>
  routes: AppRoute[]
  /** Composants prêtés aux autres apps (lib/app-parts.ts). */
  parts?: PartLoaders
}

export const defineApp = (m: AppManifest): AppManifest => m
