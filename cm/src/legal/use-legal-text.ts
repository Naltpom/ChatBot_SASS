import { useEffect, useState } from 'react'
import { legalText, loadLegalText } from './texts'

/** Texte légal `file` (null : pas de texte, ou en cours de chargement) ; la page se redessine quand il arrive. */
export function useLegalText(file: string | null | undefined): string | null {
  const text = file ? legalText(file) : null
  const [, setLoaded] = useState(0)
  // Échec du chargement : la version publiée, lue à l'API par la page, reste affichée.
  useEffect(() => {
    if (file && text == null) loadLegalText(file).then(() => setLoaded(n => n + 1), () => {})
  }, [file, text])
  return text
}
