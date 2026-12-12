import { Link } from 'react-router-dom'
import { Icon } from '../../components/ui'
import { t } from '../../i18n'
import { localPath } from '../../public-links'
import { useSession } from '../../session'

/** Bêta privée (CM_APP_AVAILABLE=false, lu à l'ouverture de la page) : l'inscription réserve une place sur la liste.
 *  Pré-rendu : app ouverte, faute de réponse de l'API. */
export function useBeta(): boolean {
  const { launchStatus } = useSession()
  return launchStatus ? !launchStatus.available : false
}

/** Seule action principale de la page : vers l'inscription, avec le prix juste dessous. */
export default function Inscription({ compact = false }: { compact?: boolean }) {
  const beta = useBeta()
  if (compact) {
    return <Link to={localPath('/inscription')} className="tr-cta tr-cta-compact">{beta ? t('Rejoindre la bêta') : t('Essayer gratuitement')}</Link>
  }
  return (
    <span className="tr-inscription">
      <Link to={localPath('/inscription')} className="tr-cta">
        {beta ? t('Rejoindre la bêta privée') : t('Créer mon compte gratuit')}
        <Icon name="right" size={20} />
      </Link>
      <small className="tr-cta-note">{t('Gratuit pendant la bêta.')}</small>
    </span>
  )
}
