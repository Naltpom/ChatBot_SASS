import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'

const publicDir = new URL('../public/', import.meta.url)
const manifest = JSON.parse(readFileSync(new URL('manifest.webmanifest', publicDir), 'utf8'))
const indexHtml = readFileSync(new URL('../index.html', import.meta.url), 'utf8')
const styles = readFileSync(new URL('./styles.css', import.meta.url), 'utf8')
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
  assert.equal(manifest.start_url, '/connexion')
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
