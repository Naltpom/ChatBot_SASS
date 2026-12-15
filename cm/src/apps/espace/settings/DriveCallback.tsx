// Retour de Google après l'accord « Google Drive » (archivage) : échange du code côté serveur, puis retour sur la
// page qui a lancé la connexion (drive-return.ts ; par défaut la Bibliothèque). Le code n'est jamais gardé dans
// l'adresse.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { exchangeDriveOAuth } from '../../../lib/api'
import { Loading, Msg } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { DRIVE_RETURN_DEFAULT, takeDriveReturn } from './drive-return'

export default function DriveCallback() {
  const [err, setErr] = useState(() => {
    const p = new URLSearchParams(window.location.search)
    if (!p.get('error') && p.get('code') && p.get('state')) return ''
    return p.get('error') === 'access_denied' ? t('Vous avez refusé l’accès : le Drive n’a pas été connecté.')
      : t('Connexion Google Drive interrompue ({reason}).', { reason: p.get('error') || t('réponse incomplète') })
  })
  const [target] = useState(takeDriveReturn)
  const once = useRef(false)
  useEffect(() => {
    if (once.current) return
    once.current = true
    const p = new URLSearchParams(window.location.search)
    window.history.replaceState(null, '', window.location.pathname)
    const code = p.get('code'), state = p.get('state')
    if (err || !code || !state) return
    exchangeDriveOAuth(code, state)
      .then(() => window.location.replace(target))   // page relue : le Drive relié s'affiche
      .catch(e => setErr((e as Error).message))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- échange du code une seule fois au montage ; target et err sont lus à ce moment
  return (
    <div className="col" style={{ maxWidth: 560, margin: '24px auto', width: '100%' }}>
      <h1>{t('Connexion Google Drive')}</h1>
      {!err && <Loading label={t('Connexion du Drive…')} />}
      {err && <><Msg kind="err">{err}</Msg><Link to={target}>{target === DRIVE_RETURN_DEFAULT ? t('Retour à la Bibliothèque') : t('Retour')}</Link></>}
    </div>
  )
}
