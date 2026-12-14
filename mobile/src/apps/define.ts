import type { TabName } from '../lib/nav-logic.ts'

/** Options d'un écran de la pile : `title` est traduit par la coque (vide : pas de titre). */
export interface ScreenOptions {
  title?: string
  presentation?: 'modal'
  headerShown?: boolean
  headerBackVisible?: boolean
  gestureEnabled?: boolean
  animation?: 'fade'
}
export interface AppScreen { name: string; options: ScreenOptions }

/** Onglet du groupe (tabs), titré par TAB_TITLES de lib/nav-logic. `hideable` : masqué quand l'app ou la fonction
 *  n'est pas ouverte pour la personne ; `raw` : titre déjà dans sa langue (nom d'une app). */
export interface AppTab { name: TabName; hideable?: boolean; raw?: boolean }

export interface AppManifest { id: string; screens: AppScreen[]; tabs: AppTab[] }

export const defineApp = (m: AppManifest): AppManifest => m
