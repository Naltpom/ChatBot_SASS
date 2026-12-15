// Retour de Twitch après « Connecter Twitch » (Mes réseaux) : échange du code côté serveur, puis retour sur Mes réseaux,
// qui affiche le message laissé dans l'état de navigation. Refus de la personne : aucun échange. Le code n'est jamais
// gardé dans l'adresse.
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { exchangeTwitchOAuth } from '../../../api'
import { Loading, Msg } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { TWITCH_CANCELLED, TWITCH_CONNECTED, TWITCH_RETURN_PATH, readTwitchCallback, twitchErrorLabel } from '../../../core/socle/twitch.ts'

export default function TwitchCallback() {
  const navigate = useNavigate()
  const [result] = useState(() => readTwitchCallback(window.location.search))
  const [err, setErr] = useState('')
  const once = useRef(false)
  useEffect(() => {
    if (once.current) return
    once.current = true
    window.history.replaceState(window.history.state, '', window.location.pathname)
    if (result.kind !== 'exchange') return
    exchangeTwitchOAuth(result.code, result.state)
      .then(() => navigate(TWITCH_RETURN_PATH, { replace: true, state: { flash: t(TWITCH_CONNECTED) } }))
      .catch(e => {
        const label = twitchErrorLabel(e)
        setErr(label ? t(label) : (e as Error).message)
      })
  }, [result, navigate])

  const failure = result.kind === 'cancelled' ? t(TWITCH_CANCELLED) : result.kind === 'error' ? t(result.text, result.vars) : err
  return (
    <div className="col" style={{ maxWidth: 560, margin: '24px auto', width: '100%', overflowWrap: 'anywhere' }}>
      <h1>{t('Connexion Twitch')}</h1>
      {!failure && <Loading label={t('Connexion de la chaîne Twitch…')} />}
      {failure && (
        <>
          <Msg kind={result.kind === 'cancelled' ? 'info' : 'err'}>{failure}</Msg>
          <Link to={TWITCH_RETURN_PATH}>{t('Retour à Mes réseaux')}</Link>
        </>
      )}
    </div>
  )
}
