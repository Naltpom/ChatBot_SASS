// Cadre de l'app autour de la pile d'écrans. Android et iOS (téléphone et tablette) : rien, la barre d'onglets du
// bas reste la navigation, le rendu ne change pas. Le web a sa version (AppFrame.web.tsx) : barre latérale à partir
// de 1 024 px. Pourquoi pas de barre latérale sur tablette native : voir AppFrame.web.tsx.
import type { ReactNode } from 'react'

export function AppFrame({ children }: { children: ReactNode }) {
  return <>{children}</>
}

/** Options d'en-tête d'un écran dans la mise en page large : rien en natif. */
export function useWideScreenOptions(): (routeName: string) => object | null {
  return () => null
}
