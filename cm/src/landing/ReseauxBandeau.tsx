// Réseaux de la vue bêta, en tête du panneau de marque (connexion, premiers pas, parcours d'inscription).
import { t } from '../i18n'
import { networkLine } from './plateformes-logic.ts'

const LINE = networkLine()

export default function ReseauxBandeau() {
  return (
    <div className="auth-networks">
      {LINE.open}{LINE.soon && <><br />{t('Bientôt : {names}', { names: LINE.soon })}</>}
    </div>
  )
}
