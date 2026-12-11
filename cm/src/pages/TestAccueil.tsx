import { useEffect } from 'react'
import { t } from '../i18n'
import '../landing/test-accueil/test-accueil.css'
import Benefice from '../landing/test-accueil/Benefice'
import EtAussi from '../landing/test-accueil/EtAussi'
import Fin from '../landing/test-accueil/Fin'
import Fonctions from '../landing/test-accueil/Fonctions'
import Probleme from '../landing/test-accueil/Probleme'
import Produit from '../landing/test-accueil/Produit'
import Promesse from '../landing/test-accueil/Promesse'

export default function TestAccueil() {
  // Même titre que le pré-rendu (scripts/prerender.mjs → META).
  useEffect(() => { document.title = t('Chapote CM · Publie tes vidéos partout, sans tout refaire à la main') }, [])
  // Page d'essai : hors des moteurs de recherche, et ses liens ne sont pas suivis par ceux qui exécutent le script.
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
        <EtAussi />
        <Benefice />
        <Fin />
      </main>
    </div>
  )
}
