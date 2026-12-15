import { Link } from 'react-router-dom'
import { Icon } from '../../ui/ui'
import { t } from '../../lib/i18n'
import { localPath } from '../../public-links'
import { useSession } from '../../lib/session'
import { APP_BASE } from '../../lib/app-base'

/** Bêta privée (CM_APP_AVAILABLE=false, lu à l'ouverture de la page) : l'inscription réserve une place sur la liste.
 *  Pré-rendu : app ouverte, faute de réponse de l'API. */
export function useBeta(): boolean {
  const { launchStatus } = useSession()
  return launchStatus ? !launchStatus.available : false
}

/** Session connue sur ce navigateur : l'action principale ouvre l'app (affichée par la CSS de html.cm-session). */
function OpenApp({ compact }: { compact: boolean }) {
  return (
    <a href={APP_BASE} className={`tr-cta tr-session${compact ? ' tr-cta-compact' : ''}`}>
      {t('Ouvrir l’app')}
      {!compact && <Icon name="right" size={20} />}
    </a>
  )
}

/** Seule action principale de la page : vers l'inscription, avec le prix juste dessous ; l'app si une session est connue. */
export default function Signup({ compact = false }: { compact?: boolean }) {
  const beta = useBeta()
  if (compact) {
    return (
      <>
        <Link to={localPath('/inscription')} className="tr-cta tr-cta-compact tr-visiteur">{beta ? t('Rejoindre la bêta') : t('Essayer gratuitement')}</Link>
        <OpenApp compact />
      </>
    )
  }
  return (
    <>
    <OpenApp compact={false} />
    <span className="tr-inscription tr-visiteur">
      <Link to={localPath('/inscription')} className="tr-cta">
        {beta ? t('Rejoindre la bêta privée') : t('Créer mon compte gratuit')}
        <Icon name="right" size={20} />
      </Link>
      <small className="tr-cta-note">{t('Gratuit pendant la bêta.')}</small>
    </span>
    </>
  )
}
