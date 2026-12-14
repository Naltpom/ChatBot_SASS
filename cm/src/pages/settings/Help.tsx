// Réglages → Aide et avis : « Donner mon avis » (trois questions, FeedbackSheet ; ?avis=1 l'ouvre, c'est
// l'adresse de /avis et des anciens liens), les textes légaux, la version du site (tag du déploiement, version.ts)
// et celle du serveur (GET /api/version).
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { getApiVersion } from '../../api'
import FeedbackSheet from '../../components/FeedbackSheet'
import { WEB_VERSION } from '../../version'
import { Icon, type IconName } from '../../components/ui'
import { t } from '../../lib/i18n'
import { SetHead } from './shared'

/** Date du build (vite.config.ts) : la « version » du site. */
declare const __CM_BUILD__: string

function Row({ to, icon, label }: { to: string; icon: IconName; label: string }) {
  return <Link to={to} className="set-row"><Icon name={icon} /><span className="grow">{label}</span><Icon name="right" size={16} /></Link>
}

export default function Help() {
  const { search, pathname } = useLocation()
  const nav = useNavigate()
  const [feedback, setFeedback] = useState(() => new URLSearchParams(search).get('avis') === '1')
  const close = () => { setFeedback(false); if (search) nav(pathname, { replace: true }) }
  const [apiVersion, setApiVersion] = useState<string | null>(null)
  useEffect(() => { getApiVersion().then(setApiVersion) }, [])
  return (
    <>
      <SetHead title={t('Aide et avis')} />
      <section className="card col set-card set-list" aria-label={t('Aide')}>
        <button type="button" className="set-row" onClick={() => setFeedback(true)}>
          <Icon name="comment" />
          <span className="grow col" style={{ gap: 0 }}><span>{t('Donner mon avis')}</span>
            <span className="tiny muted">{t('Un souci, une idée : l’équipe lit chaque message.')}</span></span>
          <Icon name="right" size={16} />
        </button>
        <Row to="/privacy" icon="shield" label={t('Politique de confidentialité')} />
        <Row to="/terms" icon="external" label={t('Conditions d’utilisation')} />
        <Row to="/politique-ia" icon="bolt" label={t('Politique IA')} />
      </section>
      <p className="tiny muted" style={{ textAlign: 'center', margin: 0 }}>
        Chapote CM {WEB_VERSION} · {t('version du {date}', { date: __CM_BUILD__ })} · cm.chapote.fr · {t('même compte que chapote.fr')}
        {apiVersion && <><br />{t('Serveur {version}', { version: apiVersion })}</>}
      </p>
      {feedback && <FeedbackSheet onClose={close} />}
    </>
  )
}
