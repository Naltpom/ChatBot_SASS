// Point d'entrée du navigateur : réglages lus avant le premier affichage, puis la coque (shell.tsx) montée, ou
// hydratée sur une page publique pré-rendue.
import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { SessionProvider } from './lib/session'
import './styles.css'
import { applyAppearance, getAppearance } from './lib/palette'
import { followPath, getLang, loadEn, pinBuildSettings } from './lib/i18n'
import { queryLang } from './public-pages'
import { isGuidePath } from './apps/accueil/guides/guides'
import { initAnalytics } from './lib/analytics'
import { captureConfirmToken } from './apps/accueil/auth/confirm-email-logic'
import { APP_BASE, openAddress } from './lib/app-base'
import { canHydrate, legalFileAt, startHydration } from './hydration'
import { hadSession, isSitePage, loadLayout, preloadSitePage, Shell } from './shell/Shell'

// Apparence (couleur, clair / sombre) : copie locale avant le premier affichage ; celle du compte ensuite.
applyAppearance(getAppearance())
// Jeton du lien de confirmation d'e-mail retiré de l'adresse avant la mesure d'audience, qui lit l'adresse à son chargement.
captureConfirmToken()
// Mesure d'audience (docs/ANALYTICS.md) : chargée après l'affichage, sans cookie tant que la personne n'a pas accepté.
initAnalytics()

if (hadSession()) void loadLayout().catch(() => {})

const start = openAddress(window.location.pathname, isSitePage)
if (start.pathname !== window.location.pathname) {
  window.history.replaceState(window.history.state, '', `${start.pathname}${window.location.search}${window.location.hash}`)
}

function rootElement(): Element {
  const el = document.querySelector('#root')
  if (!el) throw new Error('#root')
  return el
}
const root = rootElement()
const app = (
  <StrictMode>
    <SessionProvider>
      <BrowserRouter basename={start.zone === 'app' ? APP_BASE : undefined}>
        <Shell zone={start.zone} />
      </BrowserRouter>
    </SessionProvider>
  </StrictMode>
)

/** Texte chargé à la demande que la page affiche dès son premier rendu (guide, texte légal). */
async function loadShownText(pathname: string) {
  if (isGuidePath(pathname)) return (await import('./apps/accueil/guides/guide-texts')).loadTextAt(pathname)
  const file = legalFileAt(pathname, getLang())
  if (file) await (await import('./legal/texts')).loadLegalText(file)
}

// Langue du premier rendu, comme la coque la calcule.
followPath(start.pathname, queryLang(start.pathname, window.location.search))
const { pathname, search } = window.location

async function mount() {
  // Page affichée en anglais : le dictionnaire avant le premier rendu, la page pré-rendue reste affichée d'ici là.
  const en = getLang() === 'en' ? await loadEn().then(() => true, () => false) : true
  // Page pré-rendue rendue à l'identique : reprise telle quelle, sans écran de chargement ni nouveau dessin.
  if (en && start.zone === 'site' && canHydrate(root.getAttribute('data-prerender'), pathname, search, getLang())) {
    const ready = await Promise.all([preloadSitePage(pathname), loadShownText(pathname)]).then(([page]) => page, () => false)
    if (ready) {
      pinBuildSettings(true)
      startHydration(() => pinBuildSettings(false))
      hydrateRoot(root, app)
      return
    }
  }
  createRoot(root).render(app)
}
void mount()
