import { useEffect } from 'react'
import { t } from '../i18n'
import { useSession } from '../session'
import '../landing.css'
import '../landing/test-accueil-result/test-accueil.css'
import PiedDePage from '../landing/PiedDePage'
import Controle from '../landing/test-accueil-result/Controle'
import Createur from '../landing/test-accueil-result/Createur'
import Entete from '../landing/test-accueil-result/Entete'
import EtAussi from '../landing/test-accueil-result/EtAussi'
import Fin from '../landing/test-accueil-result/Fin'
import Fonctions from '../landing/test-accueil-result/Fonctions'
import PremierEcran from '../landing/test-accueil-result/PremierEcran'
import Promesse from '../landing/test-accueil-result/Promesse'
import Questions from '../landing/test-accueil-result/Questions'

export default function TestAccueilResult() {
  const { appUrl } = useSession()
  // Même titre que le pré-rendu (scripts/prerender.mjs → META).
  useEffect(() => { document.title = t('Chapote CM · Programme tes vidéos YouTube, LinkedIn, TikTok') }, [])
  // Page d'essai : hors des moteurs de recherche, et ses liens ne sont pas suivis par ceux qui exécutent le script.
  useEffect(() => {
    const m = document.createElement('meta'); m.name = 'robots'; m.content = 'noindex,nofollow'
    document.head.append(m)
    return () => { m.remove() }
  }, [])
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
