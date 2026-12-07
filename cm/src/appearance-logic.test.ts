import { test } from 'node:test'
import assert from 'node:assert/strict'
import { accountChange, fadeAppearance, firstSync, fromAccount, type Appearance } from './appearance-logic.ts'

const here: Appearance = { palette: 'warm', theme: 'dark', language: 'system', rev: 3 }

test('le thème reste sur l’appareil : jamais envoyé au compte', () => {
  assert.equal(accountChange({ theme: 'light' }), null)
  assert.deepEqual(accountChange({ theme: 'light', palette: 'ocean' }), { palette: 'ocean' })
  assert.deepEqual(accountChange({ language: 'en' }), { language: 'en' })
})

test('lecture du compte : sa couleur et sa langue, le thème de cet appareil', () => {
  // Le compte porte encore le thème choisi ailleurs (anciennes versions de l'app) : ignoré.
  const srv = { palette: 'forest' as const, language: 'en', theme: 'light', prefs_rev: 9 }
  assert.deepEqual(fromAccount(here, srv), { palette: 'forest', theme: 'dark', language: 'en', rev: 9 })
  // Langue absente ou inconnue côté serveur : celle de l'appareil est gardée.
  assert.equal(fromAccount({ ...here, language: 'fr' }, { palette: 'warm', prefs_rev: 4 }).language, 'fr')
  assert.equal(fromAccount({ ...here, language: 'fr' }, { palette: 'warm', language: 'de', prefs_rev: 4 }).language, 'fr')
})

test('premier passage : les choix du navigateur deviennent ceux d’un compte vierge, sans le thème', () => {
  const fresh: Appearance = { palette: 'ocean', theme: 'dark', language: 'system', rev: -1 }
  assert.deepEqual(firstSync(fresh, { palette: 'warm', prefs_rev: 0 }), { palette: 'ocean', language: 'system' })
  // Seul le thème diffère des valeurs par défaut : rien à envoyer.
  assert.equal(firstSync({ ...fresh, palette: 'warm' }, { palette: 'warm', prefs_rev: 0 }), null)
  // Compte déjà réglé ou navigateur déjà synchronisé : le compte gagne.
  assert.equal(firstSync(fresh, { palette: 'warm', prefs_rev: 2 }), null)
  assert.equal(firstSync({ ...fresh, rev: 0 }, { palette: 'warm', prefs_rev: 0 }), null)
})

test('fondu : seulement pour un changement de couleur ou de thème, avec l’API et sans mouvement réduit', () => {
  const on = { viewTransitions: true, reducedMotion: false }
  assert.equal(fadeAppearance(here, { ...here, theme: 'light' }, on), true)
  assert.equal(fadeAppearance(here, { ...here, palette: 'ocean' }, on), true)
  assert.equal(fadeAppearance(here, here, on), false)
  assert.equal(fadeAppearance(here, { ...here, theme: 'light' }, { viewTransitions: true, reducedMotion: true }), false)
  assert.equal(fadeAppearance(here, { ...here, theme: 'light' }, { viewTransitions: false, reducedMotion: false }), false)
})
