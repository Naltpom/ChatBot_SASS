// Bandeau d'accord pour la mesure d'audience (src/analytics.ts, docs/ANALYTICS.md) : deux boutons de même poids
// (Refuser / Accepter), discret, ne bloque rien. Sans réponse, la mesure reste anonyme et sans cookie.
// `ConsentSettings` : le choix, modifiable à tout moment depuis la page Confidentialité.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { consentNeeded, getConsent, onConsent, setConsent, type Consent } from '../analytics'
import { t } from '../i18n'

function useConsent(): Consent {
  const [c, setC] = useState<Consent>(getConsent)
  useEffect(() => onConsent(setC), [])
  return c
}

export default function ConsentBanner() {
  const c = useConsent()
  if (c !== null || !consentNeeded()) return null
  return (
    <div className="consent" role="region" aria-label={t('Cookies de mesure')}>
      <p>
        {t('Nous mesurons les visites pour améliorer Chapote CM (PostHog, Microsoft Clarity). Acceptez-vous les cookies de mesure ?')}{' '}
        <Link to="/privacy#cookies">{t('En savoir plus')}</Link>
      </p>
      <div className="consent-btns">
        <button type="button" className="btn btn-sm" onClick={() => setConsent('non')}>{t('Refuser')}</button>
        <button type="button" className="btn btn-sm" onClick={() => setConsent('oui')}>{t('Accepter')}</button>
      </div>
    </div>
  )
}

export function ConsentSettings() {
  const c = useConsent()
  if (!consentNeeded()) return null
  return (
    <section className="consent-settings" id="cookies" aria-labelledby="cookies-h">
      <h2 id="cookies-h">{t('Cookies de mesure')}</h2>
      <p>{c === 'oui' ? t('Vous avez accepté les cookies de mesure (PostHog, Microsoft Clarity) sur cet appareil.')
        : c === 'non' ? t('Vous avez refusé les cookies de mesure sur cet appareil : seule une mesure anonyme, sans cookie, reste active.')
          : t('Vous n’avez pas encore fait de choix : seule une mesure anonyme, sans cookie, est active.')}</p>
      <div className="consent-btns">
        <button type="button" className="btn btn-sm" disabled={c === 'non'} onClick={() => setConsent('non')}>{t('Refuser')}</button>
        <button type="button" className="btn btn-sm" disabled={c === 'oui'} onClick={() => setConsent('oui')}>{t('Accepter')}</button>
      </div>
    </section>
  )
}
