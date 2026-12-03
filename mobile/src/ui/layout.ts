// Brique de mise en page responsive (une seule pour toute l'app) : `useWide()` dit si l'on est en mise en page
// large (web à partir de 1 024 px : barre latérale, voir features/AppFrame.web.tsx), `useContentBox()` donne la
// colonne de contenu centrée (820 px comme avant sous le seuil, plus large à côté de la barre latérale).
// Android et iOS : `useWide()` vaut toujours false, le rendu ne change pas (règles : lib/layout-logic.ts).
import { Platform, useWindowDimensions, type ViewStyle } from 'react-native'
import { contentMax, isWide } from '../lib/layout-logic'

export { CONTENT_MAX, CONTENT_MAX_WIDE, SIDEBAR_W, WIDE_MIN } from '../lib/layout-logic'

export function useWide(): boolean {
  const { width } = useWindowDimensions()
  return isWide(Platform.OS, width)
}

/** Largeur maximale du contenu (nombre) : pour un calcul (largeur d'un carrousel…). */
export function useContentMax(): number {
  return contentMax(useWide())
}

/** Colonne de contenu centrée : à mettre dans le `contentContainerStyle` d'une liste ou d'un défilement. */
export function useContentBox(): ViewStyle {
  const max = useContentMax()
  return { width: '100%', maxWidth: max, alignSelf: 'center' }
}
