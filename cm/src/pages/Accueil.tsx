// Page d'accueil publique de cm.chapote.fr, vue sans être connecté. Chaque réseau y est montré dans la vue d'une
// personne de la bêta (plateformes-logic). Rien d'inventé : pas d'avis, pas de chiffre d'utilisateurs, pas de prix futur.
import { useEffect } from 'react'
import { t } from '../i18n'
import { useSession } from '../session'
import '../landing/pied-de-page.css'
import '../landing/accueil/accueil.css'
import PiedDePage from '../landing/PiedDePage'
import Controle from '../landing/accueil/Controle'
import Createur from '../landing/accueil/Createur'
import Entete from '../landing/accueil/Entete'
import EtAussi from '../landing/accueil/EtAussi'
import Fin from '../landing/accueil/Fin'
import Fonctions from '../landing/accueil/Fonctions'
import PremierEcran from '../landing/accueil/PremierEcran'
import Promesse from '../landing/accueil/Promesse'
import Questions from '../landing/accueil/Questions'

export default function Accueil() {
  const { appUrl } = useSession()
  // Même titre que le pré-rendu (scripts/prerender.mjs → META).
  useEffect(() => { document.title = t('Chapote CM · Programme ton contenu sur tous tes réseaux') }, [])
  return (
    <div className="tr">
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <Entete />
      <main id="contenu">
        <PremierEcran />
        <Promesse />
        <Fonctions />
        <Controle />
        <EtAussi />
        <Createur />
        <Questions />
        <Fin />
      </main>
      <PiedDePage chapote={appUrl.replace(/\/$/, '')} feedback="/avis" />
    </div>
  )
}
