// Réseaux de la vue bêta, en tête du panneau de marque (connexion, premiers pas, parcours d'inscription).
import { t } from '../../../lib/i18n'
import { networkLine } from './platforms-logic.ts'

const LINE = networkLine()

export default function NetworksBanner() {
  return (
    <div className="auth-networks">
      {LINE.open}{LINE.soon && <><br />{t('Bientôt : {names}', { names: LINE.soon })}</>}
    </div>
  )
}
