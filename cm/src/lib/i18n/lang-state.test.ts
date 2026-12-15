import { test } from 'node:test'
import assert from 'node:assert/strict'

// Navigateur factice posé AVANT le chargement du module : il lit l'adresse et le réglage, puis écrit <html lang> au
// chargement. Un appel fait avant la déclaration de getLang y levait une ReferenceError (zone morte temporelle) et
// cassait tout le site.
const writes: string[] = []
const store: Record<string, string> = { 'cm.appearance': JSON.stringify({ language: 'fr' }) }
const g = globalThis as Record<string, unknown>
g.document = { documentElement: { lang: '' } }
g.window = { location: { pathname: '/en/guides/schedule-tiktok-videos', reload: () => { writes.push('reload') } } }
g.localStorage = {
  getItem: (k: string) => store[k] ?? null,
  setItem: (k: string) => { writes.push(`setItem ${k}`) },
  removeItem: (k: string) => { writes.push(`removeItem ${k}`) },
}
const html = (g.document as { documentElement: { lang: string } }).documentElement

const loaded = import('./lang-state.ts')

test('chargement dans un navigateur : ne lève pas et pose <html lang> d’après l’adresse', async () => {
  const s = await loaded
  assert.equal(html.lang, 'en')
  assert.equal(s.getLang(), 'en')
  assert.equal(s.settingLang(), 'fr')
})

test('langue de l’adresse puis page de l’app : retour à la langue du réglage', async () => {
  const s = await loaded
  s.followPath('/en/guides/x')
  assert.equal(s.getLang(), 'en')
  s.followPath('/planning')
  assert.equal(s.getLang(), 'fr')
  assert.equal(s.getLang(), s.settingLang())
  s.followPath('/inscription', 'en')
  assert.equal(s.getLang(), 'en')
  s.followPath('/inscription')
  assert.equal(s.getLang(), 'fr')
})

test('followPath ne touche ni le stockage, ni le réglage, ni <html lang> (posé par la coque après le rendu)', async () => {
  const s = await loaded
  writes.length = 0
  html.lang = 'fr'
  s.followPath('/en')
  assert.deepEqual(writes, [])
  assert.equal(s.settingLang(), 'fr')
  assert.equal(html.lang, 'fr')
  s.showLang()
  assert.equal(html.lang, 'en')
  s.followPath('/planning')
})

test('withLang remet la langue d’avant, même si la fonction lève', async () => {
  const s = await loaded
  s.followPath('/planning')
  assert.equal(s.withLang('en', () => s.getLang()), 'en')
  assert.throws(() => s.withLang('en', () => { throw new Error('rendu') }), /rendu/)
  assert.equal(s.getLang(), 'fr')
  s.followPath('/en/features')
  s.withLang('fr', () => s.getLang())
  assert.equal(s.getLang(), 'en')
  s.followPath('/planning')
})

test('applyLang change le réglage même quand une langue est imposée par l’adresse', async () => {
  const s = await loaded
  s.followPath('/en/features')
  writes.length = 0
  s.applyLang('en', false)
  assert.equal(s.settingLang(), 'en')
  assert.deepEqual(writes, [])
  s.followPath('/planning')
  assert.equal(s.getLang(), 'en')
  s.applyLang('fr')
  assert.deepEqual(writes, ['reload'])
  assert.equal(s.getLang(), 'fr')
})

test('pinBuildSettings : réglage et locale du build pendant l’hydratation, les vrais ensuite', async () => {
  const s = await loaded
  s.applyLang('en', false)
  const nav = Object.getOwnPropertyDescriptor(globalThis, 'navigator')
  Object.defineProperty(globalThis, 'navigator', { value: { language: 'en-GB', userAgent: 'Mozilla/5.0' }, configurable: true })
  try {
    assert.equal(s.settingLang(), 'en')
    assert.equal(s.withLang('en', s.locale), 'en-GB')
    s.pinBuildSettings(true)
    assert.equal(s.settingLang(), 'fr')
    assert.equal(s.withLang('en', s.locale), 'en-US')
    assert.equal(s.withLang('fr', s.locale), 'fr-FR')
    s.pinBuildSettings(false)
    assert.equal(s.settingLang(), 'en')
  } finally {
    s.pinBuildSettings(false)
    s.applyLang('fr', false)
    if (nav) Object.defineProperty(globalThis, 'navigator', nav)
  }
})
