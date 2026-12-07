import { useEffect } from 'react'
import { t } from '../i18n'
import Fonctions from '../landing/test-accueil/Fonctions'
import Probleme from '../landing/test-accueil/Probleme'
import Produit from '../landing/test-accueil/Produit'
import Promesse from '../landing/test-accueil/Promesse'
import '../landing/test-accueil/test-accueil.css'

export default function TestAccueil() {
  // Même titre que le pré-rendu (scripts/prerender.mjs → META).
  useEffect(() => { document.title = t('Chapote CM · Publie tes vidéos partout, sans tout refaire à la main') }, [])
  // Page d'essai : jamais indexée ni suivie, comme son HTML pré-rendu.
  useEffect(() => {
    const m = document.createElement('meta'); m.name = 'robots'; m.content = 'noindex,nofollow'
    document.head.append(m)
    return () => { m.remove() }
  }, [])
  return (
    <div className="ta">
      <main>
        <Probleme />
        <Promesse />
        <Produit />
        <Fonctions />
      </main>
    </div>
  )
}
