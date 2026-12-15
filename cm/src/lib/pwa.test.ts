import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { iosPushHelp, isIosDevice, isIosSafari, isStandalone } from './pwa.ts'
import { APP_BASE } from './app-base.ts'

const publicDir = new URL('../../public/', import.meta.url)
const manifest = JSON.parse(readFileSync(new URL('manifest.webmanifest', publicDir), 'utf8'))
const indexHtml = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
const styles = readFileSync(new URL('../styles.css', import.meta.url), 'utf8')
const lightBg = styles.match(/:root \{[^}]*?--bg: (#[0-9a-f]{6});/)?.[1]

type Icon = { src: string; sizes: string; type: string; purpose: string }

// Largeur et hauteur lues dans l'en-tête IHDR du PNG.
function pngSize(file: URL): string {
  const buf = readFileSync(file)
  return `${buf.readUInt32BE(16)}x${buf.readUInt32BE(20)}`
}

test('manifeste : identité et lancement de l’app installée', () => {
  assert.equal(manifest.name, 'Chapote CM')
  assert.equal(manifest.short_name, 'Chapote CM')
  assert.equal(manifest.lang, 'fr')
  assert.equal(manifest.id, '/')
  assert.equal(manifest.start_url, APP_BASE)
  assert.equal(manifest.scope, '/')
  assert.equal(manifest.display, 'standalone')
})

test('manifeste : couleurs = fond clair du thème', () => {
  assert.equal(lightBg, '#faf8f5')
  assert.equal(manifest.background_color, lightBg)
  assert.equal(manifest.theme_color, lightBg)
})

test('manifeste : icônes 192 et 512 en any et maskable, fichiers à la bonne taille', () => {
  const icons = manifest.icons as Icon[]
  for (const purpose of ['any', 'maskable']) {
    const sizes = icons.filter(i => i.purpose === purpose).map(i => i.sizes).sort()
    assert.deepEqual(sizes, ['192x192', '512x512'], purpose)
  }
  for (const icon of icons) {
    assert.equal(icon.type, 'image/png', icon.src)
    const file = new URL(icon.src.replace(/^\//, ''), publicDir)
    assert.ok(existsSync(file), icon.src)
    assert.equal(pngSize(file), icon.sizes, icon.src)
  }
})

test('apple-touch-icon.png : 180x180', () => {
  const file = new URL('apple-touch-icon.png', publicDir)
  assert.ok(existsSync(file))
  assert.equal(pngSize(file), '180x180')
})

test('index.html : balises du manifeste et d’Apple, theme-color clair', () => {
  const tags = [
    '<link rel="manifest" href="/manifest.webmanifest" />',
    '<link rel="apple-touch-icon" href="/apple-touch-icon.png" />',
    '<meta name="mobile-web-app-capable" content="yes" />',
    '<meta name="apple-mobile-web-app-capable" content="yes" />',
    '<meta name="apple-mobile-web-app-status-bar-style" content="default" />',
    '<meta name="apple-mobile-web-app-title" content="Chapote CM" />',
    `<meta name="theme-color" content="${lightBg}" media="(prefers-color-scheme: light)" />`,
  ]
  for (const tag of tags) assert.ok(indexHtml.includes(tag), tag)
  assert.ok(indexHtml.includes('<meta name="theme-color" content="#0b0a09" media="(prefers-color-scheme: dark)" />'))
})

const UA_IPHONE_SAFARI =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'
const UA_IPOD =
  'Mozilla/5.0 (iPod touch; CPU iPhone OS 15_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.6 Mobile/15E148 Safari/604.1'
const UA_IPAD =
  'Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'
const UA_MACINTOSH_SAFARI =
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15'
const UA_ANDROID_CHROME =
  'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36'
const UA_CRIOS =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/126.0.6478.54 Mobile/15E148 Safari/604.1'
const UA_FXIOS =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/127.0 Mobile/15E148 Safari/605.1.15'
const UA_EDGIOS =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 EdgiOS/126.0.2592.56 Mobile/15E148 Safari/605.1.15'
const UA_INSTAGRAM =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 300.0.0.0.0'
const UA_FACEBOOK =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1 [FBAN/FBIOS;FBAV/470.0.0.0]'
const UA_INSTALLED_APP =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148'

test('isIosDevice : iPhone, iPod, iPad et iPadOS tactile ; ni Mac ni Android', () => {
  assert.equal(isIosDevice(UA_IPHONE_SAFARI), true)
  assert.equal(isIosDevice(UA_IPOD), true)
  assert.equal(isIosDevice(UA_IPAD), true)
  assert.equal(isIosDevice(UA_MACINTOSH_SAFARI, 5), true)
  assert.equal(isIosDevice(UA_MACINTOSH_SAFARI, 0), false)
  assert.equal(isIosDevice(UA_ANDROID_CHROME, 5), false)
})

test('isIosSafari : Safari seulement, pas les autres navigateurs ni les navigateurs intégrés', () => {
  assert.equal(isIosSafari(UA_IPHONE_SAFARI), true)
  assert.equal(isIosSafari(UA_MACINTOSH_SAFARI), true)
  for (const ua of [UA_CRIOS, UA_FXIOS, UA_EDGIOS, UA_INSTAGRAM, UA_FACEBOOK, UA_INSTALLED_APP]) {
    assert.equal(isIosSafari(ua), false, ua)
  }
})

// Pose window et navigator le temps d'un appel, puis remet les descripteurs d'origine (Node a son propre navigator).
function withGlobals<T>(globals: { window?: unknown; navigator?: unknown }, run: () => T): T {
  const saved = {
    window: Object.getOwnPropertyDescriptor(globalThis, 'window'),
    navigator: Object.getOwnPropertyDescriptor(globalThis, 'navigator'),
  }
  try {
    for (const name of ['window', 'navigator'] as const) {
      if (name in globals) Object.defineProperty(globalThis, name, { value: globals[name], configurable: true, writable: true })
    }
    return run()
  } finally {
    for (const name of ['window', 'navigator'] as const) {
      const descriptor = saved[name]
      if (descriptor) Object.defineProperty(globalThis, name, descriptor)
      else Reflect.deleteProperty(globalThis, name)
    }
  }
}

const matchMediaStub = (matches: boolean) => () => ({ matches })

test('isStandalone : sans window → false', () => {
  assert.equal(withGlobals({ window: undefined }, () => isStandalone()), false)
})

test('isStandalone : display-mode standalone → true', () => {
  const result = withGlobals({ window: { matchMedia: matchMediaStub(true) }, navigator: {} }, () => isStandalone())
  assert.equal(result, true)
})

test('isStandalone : navigator.standalone → true', () => {
  const result = withGlobals({ window: { matchMedia: matchMediaStub(false) }, navigator: { standalone: true } }, () =>
    isStandalone(),
  )
  assert.equal(result, true)
})

test('isStandalone : onglet ordinaire → false', () => {
  const result = withGlobals({ window: { matchMedia: matchMediaStub(false) }, navigator: {} }, () => isStandalone())
  assert.equal(result, false)
})

test('iosPushHelp : décision selon appareil, navigateur, installation et support', () => {
  const base = { ios: true, safari: true, standalone: false, supported: false }
  assert.equal(iosPushHelp({ ...base, ios: false }), null)
  assert.equal(iosPushHelp({ ...base, standalone: true, supported: true }), null)
  assert.equal(iosPushHelp(base), 'install')
  assert.equal(iosPushHelp({ ...base, safari: false }), 'open-in-safari')
  assert.equal(iosPushHelp({ ...base, standalone: true }), 'update')
  assert.equal(iosPushHelp({ ...base, safari: false, standalone: true }), 'update')
})
