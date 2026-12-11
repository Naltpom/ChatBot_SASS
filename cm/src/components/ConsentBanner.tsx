// Fenêtre d'accord des cookies de mesure (analytics.ts, docs/ANALYTICS.md) : feuille gardée qui ne se ferme que par
// Refuser ou Accepter, deux boutons de même format, Refuser d'abord, focus initial sur la feuille et non sur Accepter
// (refuser doit être aussi simple qu'accepter). Ni croix ni Échap : fermer sans choisir ne vaudrait pas accord.
// Sans choix, la mesure reste anonyme et sans cookie. Pages où elle n'a pas sa place : consent-logic.ts.
// `ConsentSettings` : le choix, modifiable à tout moment depuis la page Confidentialité.
import { useEffect, useState, useSyncExternalStore } from 'react'
import { Link } from 'react-router-dom'
import { consentNeeded, getConsent, onConsent, setConsent, type Consent } from '../analytics'
import { CONSENT_CLASS, otherModalOpen } from '../consent-logic'
import { t } from '../i18n'
import { Sheet } from './ui'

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

function subscribeDialogs(onChange: () => void): () => void {
  const mo = new MutationObserver(onChange)
  mo.observe(document.body, { subtree: true, attributes: true, attributeFilter: ['open'], childList: true })
  return () => mo.disconnect()
}
const othersOpen = () => otherModalOpen(document.querySelectorAll('dialog[open]'))
const waitOnServer = () => true
// Feuille gardée : `Sheet` n'appelle pas `onClose`, seuls les deux boutons ferment.
const stayOpen = () => undefined

export default function ConsentBanner() {
  const c = useConsent()
  if (c !== null || !consentNeeded()) return null
  return <ConsentWindow />
}

function ConsentWindow() {
  // Une autre modale (« Ton chrono » de la liste d'attente, une confirmation) rend le reste de la page inerte : la
  // feuille attend qu'elle se ferme, sinon elle passerait dessous ou la recouvrirait.
  const waiting = useSyncExternalStore(subscribeDialogs, othersOpen, waitOnServer)
  if (waiting) return null
  return (
    <Sheet role="alertdialog" className={CONSENT_CLASS} labelledBy="consent-title" describedBy="consent-text" locked onClose={stayOpen}>
      <div className="consent-head">
        <Cookie />
        <h1 id="consent-title" className="sheet-title">{t('Votre choix pour les cookies')}</h1>
      </div>
      <p id="consent-text" className="consent-text">
        {t('Des cookies de mesure (PostHog, Microsoft Clarity) nous aident à voir comment Chapote CM est utilisé, pour l’améliorer. Refuser ne vous prive de rien.')}{' '}
        <Link to="/privacy#cookies">{t('En savoir plus')}</Link>
      </p>
      <div className="consent-btns">
        <button type="button" className="btn" onClick={() => setConsent('non')}>{t('Refuser')}</button>
        <button type="button" className="btn" onClick={() => setConsent('oui')}>{t('Accepter')}</button>
      </div>
    </Sheet>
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
