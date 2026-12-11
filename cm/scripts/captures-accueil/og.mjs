// Image de partage des liens (public/og.jpg, 1200 × 630) : le premier écran de l'accueil pré-rendu (la question, la
// réponse, le téléphone et ses notifications), en thème sombre, vu par un visiteur sans session (toute route /api/
// répond 401). Mise en page resserrée pour le format paysage ; le bouton d'inscription devient l'adresse du site, seule
// action lisible sur une image.
export const OG = { width: 1200, height: 630 }

const LAYOUT = `
  .tr-nav, .tr-connexion, .tr-cta-compact, .tr-surtitre, .tr-pe-preuves, .tr-secondaire, .tr-cta-note, .lp-skip {
    display: none !important; }
  .tr-entete { position: absolute !important; inset: 0 0 auto 0; border: 0 !important; background: transparent !important; }
  .tr-entete-in { padding-top: 30px; }
  .tr-marque { font-size: 26px !important; gap: 12px !important; }
  .tr-marque > span { display: inline !important; }
  .tr-marque svg { width: 44px !important; height: 44px !important; }
  .tr-pe { --h: 560px !important; padding: 0 !important; height: 630px; }
  .tr-pe-in { height: 630px; padding-top: 64px; align-items: center !important; }
  .tr-pe-texte { gap: 22px !important; }
  .tr-cta { pointer-events: none; }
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
    await page.locator('.tr-pe .tr-cta').first().waitFor({ timeout: 15_000 })
    await page.addStyleTag({ content: LAYOUT })
    await page.evaluate(() => {
      const cta = document.querySelector('.tr-pe .tr-cta')
      cta.firstChild.textContent = 'cm.chapote.fr · gratuit pendant la bêta'
    })
    await page.evaluate(() => document.fonts.ready)
    // Laisse le téléphone et ses notifications se poser (mouvement réduit).
    await page.waitForTimeout(800)
    return await page.screenshot({ type: 'jpeg', quality: 86 })
  } finally {
    await context.close()
  }
}
