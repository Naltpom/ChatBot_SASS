// Page d'accueil publique de cm.chapote.fr, vue sans être connecté. Chaque réseau y est montré dans la vue d'une
// personne de la bêta (plateformes-logic). Rien d'inventé : pas d'avis, pas de chiffre d'utilisateurs, pas de prix futur.
import { useEffect } from 'react'
import { t } from '../lib/i18n'
import { useSession } from '../lib/session'
import '../landing/home/home.css'
import Footer from '../landing/Footer'
import Controle from '../landing/home/Control'
import Createur from '../landing/home/Creator'
import Entete from '../landing/home/Header'
import EtAussi from '../landing/home/AndMore'
import Fin from '../landing/home/Closing'
import Fonctions from '../landing/home/Features'
import PremierEcran from '../landing/home/Hero'
import Promesse from '../landing/home/Pitch'
import Questions from '../landing/home/Questions'

export default function Home() {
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
      <Footer chapote={appUrl.replace(/\/$/, '')} feedback="/avis" />
    </div>
  )
}
