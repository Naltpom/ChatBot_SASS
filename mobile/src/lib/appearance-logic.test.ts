import { test } from 'node:test'
import assert from 'node:assert/strict'
import { pullDecision, pushBody } from './appearance-logic.ts'
import { settingsTarget } from './settings-route.ts'

test('compte vierge : la couleur et la langue du téléphone y partent, jamais le thème', () => {
  assert.deepEqual(pullDecision({ palette: 'ocean', langPref: 'system' }, { palette: 'warm', prefs_rev: 0 }, -1),
    { kind: 'push', body: { palette: 'ocean', language: 'system' } })
  // Téléphone aux valeurs par défaut (seul le thème a pu changer) : rien à envoyer, on retient le numéro.
  assert.deepEqual(pullDecision({ palette: 'warm', langPref: 'system' }, { palette: 'warm', prefs_rev: 0 }, -1),
    { kind: 'apply', palette: 'warm', langPref: 'system' })
})

test('changé ailleurs : on reprend la couleur et la langue du compte', () => {
  assert.deepEqual(pullDecision({ palette: 'warm', langPref: 'fr' }, { palette: 'forest', language: 'en', prefs_rev: 5 }, 4),
    { kind: 'apply', palette: 'forest', langPref: 'en' })
  assert.deepEqual(pullDecision({ palette: 'warm', langPref: 'fr' }, { palette: 'forest', prefs_rev: 5 }, 4),
    { kind: 'apply', palette: 'forest', langPref: 'system' })
  assert.deepEqual(pullDecision({ palette: 'warm', langPref: 'fr' }, { palette: 'forest', prefs_rev: 5 }, 5), { kind: 'same' })
  assert.deepEqual(pullDecision({ palette: 'warm', langPref: 'fr' }, { prefs_rev: 5 }, 4), { kind: 'none' })
})

test('choix fait dans l’app : seuls la couleur et la langue partent au compte', () => {
  const s = { palette: 'warm' as const, langPref: 'fr' as const }
  assert.equal(pushBody(s, s), null)
  assert.deepEqual(pushBody({ ...s, palette: 'ocean' }, s), { palette: 'ocean' })
  assert.deepEqual(pushBody({ ...s, langPref: 'en' }, s), { language: 'en' })
})

test('anciennes adresses /settings : vers la bonne rubrique', () => {
  assert.deepEqual(settingsTarget({ passkey: '1' }), { pathname: '/settings/security', params: { passkey: '1' } })
  assert.deepEqual(settingsTarget({ section: '2fa' }), { pathname: '/settings/security' })
  assert.deepEqual(settingsTarget({ section: 'notifications' }), { pathname: '/settings/notifications' })
  assert.deepEqual(settingsTarget({ section: 'appearance' }), { pathname: '/settings/preferences' })
  assert.deepEqual(settingsTarget({ section: 'storage' }), { pathname: '/storage' })
  assert.equal(settingsTarget({ section: 'inconnue' }), null)
  assert.equal(settingsTarget({}), null)
})
