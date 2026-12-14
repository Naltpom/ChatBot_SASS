// Pièces communes aux rubriques des Réglages : l'en-tête de la rubrique et la bulle « Enregistré ».
// Sur téléphone, le titre est déjà dans la barre du haut (avec la flèche de retour vers le sommaire) : le h1
// reste pour les lecteurs d'écran (règle .page-head h1 de styles.css).
import { useEffect, useState, type ReactNode } from 'react'
import { Icon } from '../../components/ui'
import { t } from '../../lib/i18n'

export function SetHead({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="page-head"><div><h1>{title}</h1>{children && <p>{children}</p>}</div></div>
}

/** `ok()` après un enregistrement : la bulle « Enregistré » s'affiche deux secondes. */
export function useSaved(): [() => void, ReactNode] {
  const [saved, setSaved] = useState(0)
  useEffect(() => { if (!saved) return; const tm = setTimeout(() => setSaved(0), 1800); return () => clearTimeout(tm) }, [saved])
  return [() => setSaved(Date.now()), saved > 0 ? <div className="toast" role="status"><Icon name="check" size={16} />{t('Enregistré')}</div> : null]
}
