// Captures de l'app pour l'accueil (cm/src/landing/*.webp) et image de partage des liens (cm/public/og.jpg, fabriquée
// par ./captures-accueil/og.mjs) : `npm run captures`, sans API ni base.
// Build sans clé de mesure (donc sans fenêtre d'accord ni assistant), `vite preview`, puis Chromium sur un téléphone de
// 390 px en thème clair, API simulée par les données de ./captures-accueil/donnees.mjs. Une route /api/ sans réponse
// simulée fait échouer le script avant d'écrire la moindre image. `--sans-build` réutilise le dist/ existant.
import { spawn } from 'node:child_process'
import { readFile, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
import { NOW, ROUTES, SETUP } from './captures-accueil/donnees.mjs'
import { OG, shareImage } from './captures-accueil/og.mjs'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')
const out = join(root, 'src', 'landing')
const PORT = 4183
const ORIGIN = `http://127.0.0.1:${PORT}`
// Rapport des cadres de téléphone de l'accueil (540 × 978) sur un écran de 390 px de large.
const VIEW = { width: 390, height: 706 }
const FRAME = { width: 540, height: 978 }

/** Écrans capturés : `ready` prouve l'écran attendu ; `scrollTo` amène ce bloc sous l'en-tête collant (tuile du lanceur
 *  et puce « Afficher »), pour que le cadre montre le contenu et pas seulement les filtres. Planning : cadré à partir du
 *  résumé de la semaine, sous les puces de réseaux, qui listent aussi les réseaux Meta pas encore ouverts. */
const SCREENS = [
  { file: 'nouvelle.webp', path: '/nouvelle', ready: 'text=Type de publication' },
  { file: 'planning.webp', path: '/planning', ready: '.pcard, .agenda-day-head', scrollTo: '[role="group"].chips + span' },
  { file: 'commentaires.webp', path: '/commentaires', ready: '.ccard', scrollTo: '.ccard' },
  { file: 'stats.webp', path: '/stats', ready: 'text=Vue d’ensemble' },
  { file: 'apps.webp', path: '/apps', ready: 'text=Chain Maker' },
]
const ABSENT = ['text=Chargement', 'text=Réessayer', 'text=Se connecter', 'text=Page introuvable']

function run(cmd, args, env) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { cwd: root, stdio: 'inherit', env: { ...process.env, ...env } })
    child.on('exit', code => (code === 0 ? resolve() : reject(new Error(`${cmd} ${args.join(' ')} : code ${code}`))))
  })
}

async function waitForServer(url, ms = 20_000) {
  const end = Date.now() + ms
  while (Date.now() < end) {
    try { if ((await fetch(url)).ok) return } catch { /* pas encore prêt */ }
    await new Promise(r => setTimeout(r, 200))
  }
  throw new Error(`vite preview ne répond pas sur ${url}`)
}

function apiResponse(method, url) {
  const hit = ROUTES.find(([m, p]) => m === method && p === url.pathname)
  return hit ? hit[2]({ url }) : null
}

/** PNG de l'écran (densité 2) réduit au cadre et encodé en webp par le canvas de Chromium. */
async function toWebp(page, png) {
  return page.evaluate(async ({ src, w, h }) => {
    const img = new Image()
    img.src = src
    await img.decode()
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext('2d')
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(img, 0, 0, w, h)
    return canvas.toDataURL('image/webp', 0.86)
  }, { src: `data:image/png;base64,${png.toString('base64')}`, w: FRAME.width, h: FRAME.height })
}

async function main() {
  if (!process.argv.includes('--sans-build')) {
    await run('npm', ['run', 'build'], { VITE_POSTHOG_KEY: '', VITE_CLARITY_ID: '', VITE_CM_ASSISTANT: '' })
  }
  const appShell = await readFile(join(dist, 'app.html'), 'utf8')
  const preview = spawn(process.execPath, [join(root, 'node_modules', 'vite', 'bin', 'vite.js'), 'preview',
    '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], { cwd: root, stdio: 'ignore' })
  const browser = await chromium.launch()
  try {
    await waitForServer(ORIGIN)
    const context = await browser.newContext({
      viewport: VIEW, deviceScaleFactor: 2, colorScheme: 'light', reducedMotion: 'reduce', locale: 'fr-FR',
      timezoneId: 'Europe/Paris', serviceWorkers: 'block', isMobile: true, hasTouch: true,
    })
    const missing = []
    let screen = ''
    await context.route('**/*', async route => {
      const req = route.request()
      const url = new URL(req.url())
      if (url.origin !== ORIGIN) return route.abort()
      if (url.pathname.startsWith('/api/')) {
        const res = apiResponse(req.method(), url)
        if (res == null) {
          missing.push(`${req.method()} ${url.pathname} (écran ${screen})`)
          return route.fulfill({ status: 501, json: { detail: 'route non simulée' } })
        }
        return route.fulfill({ status: 200, json: res })
      }
      // Comme le nginx de production : une adresse de l'app sans fichier reçoit la coquille app.html.
      if (req.resourceType() === 'document' && !/\.\w+$/.test(url.pathname)) {
        return route.fulfill({ status: 200, contentType: 'text/html', body: appShell })
      }
      return route.continue()
    })
    await context.addInitScript(setup => {
      for (const [k, v] of Object.entries(setup)) localStorage.setItem(k, v)
    }, SETUP)

    const shots = []
    for (const s of SCREENS) {
      screen = s.path
      const page = await context.newPage()
      await page.clock.setFixedTime(new Date(NOW))
      await page.goto(ORIGIN + s.path)
      await page.locator(s.ready).first().waitFor({ timeout: 15_000 })
      await page.waitForLoadState('networkidle')
      await page.evaluate(() => document.fonts.ready)
      if (s.scrollTo) {
        await page.locator(s.scrollTo).first().evaluate(el => {
          const bar = document.querySelector('.scopebar') || document.querySelector('.appbar')
          const top = bar ? bar.getBoundingClientRect().bottom : 0
          window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - top - 12)
        })
        await page.waitForTimeout(300)
      }
      for (const sel of ABSENT) {
        if (await page.locator(sel).first().isVisible().catch(() => false)) throw new Error(`${s.path} : « ${sel} » visible`)
      }
      shots.push({ s, png: await page.screenshot({ type: 'png' }), page })
    }
    if (missing.length) throw new Error(`Routes /api/ non simulées :\n- ${[...new Set(missing)].join('\n- ')}`)
    for (const { s, png, page } of shots) {
      const data = await toWebp(page, png)
      if (!data.startsWith('data:image/webp')) throw new Error('Ce Chromium n’encode pas le webp')
      const bytes = Buffer.from(data.split(',')[1], 'base64')
      await writeFile(join(out, s.file), bytes)
      console.log(`${s.file} : ${FRAME.width}×${FRAME.height}, ${Math.round(bytes.length / 1024)} Kio`)
    }
    const og = await shareImage(browser, ORIGIN)
    await writeFile(join(root, 'public', 'og.jpg'), og)
    console.log(`og.jpg : ${OG.width}×${OG.height}, ${Math.round(og.length / 1024)} Kio`)
  } finally {
    await browser.close()
    preview.kill()
  }
}

main().catch(e => { console.error(e.message || e); process.exit(1) })
