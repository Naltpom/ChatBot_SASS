// Image de partage des liens (public/og.jpg, 1200 × 630) : le haut de l'accueil pré-rendu, en thème sombre, vu par un
// visiteur sans session (toute route /api/ répond 401). Mise en page resserrée pour le format paysage ; le bouton
// d'inscription devient l'adresse du site, seule action lisible sur une image.
export const OG = { width: 1200, height: 630 }

const LAYOUT = `
  .lp-nav, .lp-login, .lp-proof, .lp-hero-shot figcaption, .lp-beta, .lp-skip { display: none !important; }
  .lp-top { position: absolute !important; inset: 0 0 auto 0; border: 0 !important; background: transparent !important;
    backdrop-filter: none !important; -webkit-backdrop-filter: none !important; box-shadow: none !important; }
  .lp-top-row { padding-top: 34px !important; }
  .lp-brand { font-size: 26px !important; gap: 12px !important; }
  .lp-brand svg { width: 44px !important; height: 44px !important; }
  .lp, #contenu { padding: 0 !important; margin: 0 !important; }
  .lp-hero { padding: 0 !important; height: 630px; background: radial-gradient(900px 620px at 88% 10%, var(--glow), transparent 70%) !important; }
  .lp-hero-in { height: 630px; grid-template-columns: 1.25fr .75fr !important; gap: 40px !important; align-items: start !important; }
  .lp-hero-in > div:first-child { padding-top: 132px; }
  .lp-hero .lp-shot { width: 330px !important; margin-top: 70px; transform: rotate(3deg); }
  .lp-hero h1 { font-size: 76px !important; }
  .lp-lead { font-size: 23px !important; max-width: 610px !important; }
  .lp-act { margin-top: 26px !important; }
  .lp-cta { pointer-events: none; }
`

/** JPEG de l'image de partage, lu sur le serveur `origin` (vite preview du build). */
export async function shareImage(browser, origin) {
  const context = await browser.newContext({
    viewport: OG, deviceScaleFactor: 1, colorScheme: 'dark', reducedMotion: 'reduce', locale: 'fr-FR',
    timezoneId: 'Europe/Paris', serviceWorkers: 'block',
  })
  try {
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin !== origin) return route.abort()
      if (url.pathname.startsWith('/api/')) return route.fulfill({ status: 401, json: { detail: 'non connecté' } })
      return route.continue()
    })
    const page = await context.newPage()
    await page.goto(`${origin}/`, { waitUntil: 'networkidle' })
    await page.locator('.lp-hero .lp-cta').first().waitFor({ timeout: 15_000 })
    await page.addStyleTag({ content: LAYOUT })
    await page.evaluate(() => {
      const cta = document.querySelector('.lp-hero .lp-cta')
      cta.firstChild.textContent = 'cm.chapote.fr · gratuit pendant la bêta'
    })
    await page.evaluate(() => document.fonts.ready)
    // Laisse la démo du téléphone poser son écran figé (mouvement réduit).
    await page.waitForTimeout(800)
    return await page.screenshot({ type: 'jpeg', quality: 86 })
  } finally {
    await context.close()
  }
}
