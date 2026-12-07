import { Link } from 'react-router-dom'
import { BrandMark, Icon } from '../../components/ui'
import { t } from '../../i18n'
import { useSession } from '../../session'
import './fin.css'

export default function Fin() {
  const { launchStatus } = useSession()
  const beta = launchStatus ? !launchStatus.available : false
  return (
    <section className="ta-sec ta-fin" aria-labelledby="ta-fin-titre">
      <div className="ta-wrap">
        <div className="ta-fin-carte">
          <BrandMark size={72} />
          <h2 id="ta-fin-titre">{t('Programme ta prochaine vidéo.')}</h2>
          <Link to="/inscription" className="ta-fin-cta">
            {beta ? t('Rejoindre la bêta privée') : t('Essayer Chapote CM')}
            <Icon name="right" size={20} />
          </Link>
        </div>
      </div>
    </section>
  )
}
