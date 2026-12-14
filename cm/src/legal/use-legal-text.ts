import { useEffect, useState } from 'react'
import { legalText, loadLegalText } from './texts'

/** Texte légal `file` (null : pas de texte, ou en cours de chargement) ; la page se redessine quand il arrive. */
export function useLegalText(file: string | null | undefined): string | null {
  const text = file ? legalText(file) : null
  const [, setLoaded] = useState(0)
  useEffect(() => {
    if (file && text == null) void loadLegalText(file).then(() => setLoaded(n => n + 1))
  }, [file, text])
  return text
}
