// Bandeau d'accord pour la mesure d'audience (src/analytics.ts, docs/ANALYTICS.md) : une phrase, « En savoir plus »,
// deux boutons de même poids (Refuser / Accepter) ; un cookie tombe dans le bandeau et rebondit (rien si l'appareil
// demande moins d'animations). Sans réponse, la mesure reste anonyme et sans cookie.
// Au bon moment seulement (Nathan, 04/12/2026) : juste après un moment positif (askConsent, analytics.ts), ou, pour un
// visiteur de la page d'accueil (`landing`), après 20 s. Où il n'a rien à faire (connexion, inscription, /privacy…),
// le parent ne le monte pas.
// `ConsentSettings` : le choix, modifiable à tout moment depuis la page Confidentialité.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { consentAsked, consentNeeded, getConsent, onConsent, onConsentAsk, setConsent, type Consent } from '../analytics'
import { t } from '../i18n'

const LANDING_MS = 20_000

function useConsent(): Consent {
  const [c, setC] = useState<Consent>(getConsent)
  useEffect(() => onConsent(setC), [])
  return c
}

/** Un cookie aux pépites, dessiné (pas d'émoji : même rendu partout). */
function Cookie() {
  return (
    <svg viewBox="0 0 48 48" width="30" height="30" aria-hidden="true">
      <path d="M24 3a21 21 0 1 0 21 21 6 6 0 0 1-7-6 6 6 0 0 1-6-7 6 6 0 0 1-8-8Z" fill="#d9a35b" stroke="#b07a35" strokeWidth="1.5" />
      <circle cx="15" cy="17" r="3" fill="#5a3416" /><circle cx="27" cy="27" r="3.2" fill="#5a3416" />
      <circle cx="16" cy="31" r="2.4" fill="#5a3416" /><circle cx="34" cy="36" r="2.2" fill="#5a3416" />
      <circle cx="25" cy="14" r="1.6" fill="#5a3416" /><circle cx="37" cy="25" r="1.5" fill="#5a3416" />
    </svg>
  )
}

export default function ConsentBanner({ landing = false }: { landing?: boolean }) {
  const c = useConsent()
  const [asked, setAsked] = useState(consentAsked)
  useEffect(() => onConsentAsk(() => setAsked(true)), [])
  useEffect(() => {
    if (!landing || asked) return
    const h = window.setTimeout(() => setAsked(true), LANDING_MS)
    return () => window.clearTimeout(h)
  }, [landing, asked])
  // Une fenêtre modale ouverte (ex. « Ton chrono » du ticket de la bêta) rend le reste de la page inactif : on attend
  // qu'elle se ferme, sinon les boutons seraient visibles mais pas cliquables.
  const [modal, setModal] = useState(false)
  useEffect(() => {
    if (!asked) return
    const check = () => setModal(!!document.querySelector('dialog[open]'))
    check()
    const mo = new MutationObserver(check)
    mo.observe(document.body, { subtree: true, attributes: true, attributeFilter: ['open'], childList: true })
    return () => mo.disconnect()
  }, [asked])
  if (c !== null || !consentNeeded() || !asked || modal) return null
  return (
    <div className="consent" role="region" aria-label={t('Cookies de mesure')}>
      <span className="consent-cookie"><Cookie /></span>
      <p>
        {t('Des cookies pour mesurer l’audience et améliorer Chapote CM ?')}{' '}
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
