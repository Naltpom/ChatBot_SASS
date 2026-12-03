import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { iosPushHelp, isIosDevice } from './pwa.ts'

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'
const IPAD_DESKTOP = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15'
const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36'

test('isIosDevice : iPhone, iPad « Mac » tactile, pas un vrai Mac ni Android', () => {
  assert.equal(isIosDevice(IPHONE), true)
  assert.equal(isIosDevice(IPAD_DESKTOP, 5), true)
  assert.equal(isIosDevice(IPAD_DESKTOP, 0), false)
  assert.equal(isIosDevice(ANDROID, 5), false)
})

test('iosPushHelp : installer depuis un onglet, mettre à jour iOS une fois installé, rien ailleurs', () => {
  assert.equal(iosPushHelp({ ios: true, standalone: false, supported: false }), 'install')
  assert.equal(iosPushHelp({ ios: true, standalone: true, supported: false }), 'update')
  assert.equal(iosPushHelp({ ios: true, standalone: true, supported: true }), null)
  assert.equal(iosPushHelp({ ios: false, standalone: false, supported: false }), null)
})

test('manifeste : installable (nom, accueil connecté, fenêtre d’app, icônes 192/512 et maskable)', () => {
  const m = JSON.parse(readFileSync(new URL('../public/manifest.webmanifest', import.meta.url), 'utf8'))
  assert.equal(m.name, 'Chapote CM')
  assert.equal(m.start_url, '/planning')
  assert.equal(m.scope, '/')
  assert.equal(m.display, 'standalone')
  const sizes = (purpose: string) => m.icons.filter((i: { purpose: string }) => i.purpose === purpose).map((i: { sizes: string }) => i.sizes)
  assert.deepEqual(sizes('any'), ['192x192', '512x512'])
  assert.deepEqual(sizes('maskable'), ['192x192', '512x512'])
  // Couleurs : le fond clair du thème (--bg de styles.css), comme la meta theme-color claire d'index.html.
  const css = readFileSync(new URL('./styles.css', import.meta.url), 'utf8')
  const bg = /:root \{[^}]*?--bg: (#[0-9a-f]{6});/.exec(css)?.[1]
  assert.equal(m.background_color, bg)
  assert.equal(m.theme_color, bg)
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8')
  assert.match(html, /<link rel="manifest" href="\/manifest\.webmanifest" \/>/)
  assert.match(html, /<link rel="apple-touch-icon" href="\/apple-touch-icon\.png" \/>/)
  assert.ok(html.includes(`<meta name="theme-color" content="${bg}" media="(prefers-color-scheme: light)" />`))
})
