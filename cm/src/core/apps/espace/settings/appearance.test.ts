// FICHIER COPIÉ depuis shared/cm-core/apps/espace/settings/appearance.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fadeAppearance, pullDecision, pushBody } from './appearance.ts'

test('compte vierge : la couleur et la langue de l’appareil y partent, jamais le thème', () => {
  assert.deepEqual(pullDecision({ palette: 'ocean', language: 'system' }, { palette: 'warm', prefs_rev: 0 }, -1),
    { kind: 'push', body: { palette: 'ocean', language: 'system' } })
  // Même déjà synchronisé : un choix resté ici (envoi raté hors ligne) part au compte encore vierge.
  assert.deepEqual(pullDecision({ palette: 'ocean', language: 'system' }, { palette: 'warm', prefs_rev: 0 }, 0),
    { kind: 'push', body: { palette: 'ocean', language: 'system' } })
  // Appareil aux valeurs par défaut (seul le thème a pu changer) : rien à envoyer, on retient le numéro.
  assert.deepEqual(pullDecision({ palette: 'warm', language: 'system' }, { palette: 'warm', prefs_rev: 0 }, -1),
    { kind: 'apply', palette: 'warm', language: 'system', rev: 0 })
})

test('changé ailleurs : on reprend la couleur et la langue du compte', () => {
  // Le compte porte encore un thème choisi ailleurs : ignoré.
  assert.deepEqual(pullDecision({ palette: 'warm', language: 'fr' }, { palette: 'forest', language: 'en', theme: 'light', prefs_rev: 5 } as never, 4),
    { kind: 'apply', palette: 'forest', language: 'en', rev: 5 })
  // Langue absente ou inconnue côté serveur : celle de l'appareil est gardée.
  assert.deepEqual(pullDecision({ palette: 'warm', language: 'fr' }, { palette: 'forest', prefs_rev: 5 }, 4),
    { kind: 'apply', palette: 'forest', language: 'fr', rev: 5 })
  assert.deepEqual(pullDecision({ palette: 'warm', language: 'fr' }, { palette: 'forest', language: 'de', prefs_rev: 5 }, 4),
    { kind: 'apply', palette: 'forest', language: 'fr', rev: 5 })
  assert.deepEqual(pullDecision({ palette: 'warm', language: 'fr' }, { palette: 'forest', prefs_rev: 5 }, 5), { kind: 'same' })
  assert.deepEqual(pullDecision({ palette: 'warm', language: 'fr' }, { prefs_rev: 5 }, 4), { kind: 'none' })
})

test('choix fait ici : seules la couleur et la langue changées partent au compte', () => {
  const s = { palette: 'warm' as const, language: 'fr' as const }
  assert.equal(pushBody(s, s), null)
  assert.deepEqual(pushBody({ ...s, palette: 'ocean' }, s), { palette: 'ocean' })
  assert.deepEqual(pushBody({ ...s, language: 'en' }, s), { language: 'en' })
})

test('fondu : seulement pour un changement de couleur ou de thème, avec l’API et sans mouvement réduit', () => {
  const here = { palette: 'warm' as const, theme: 'dark' as const }
  const on = { viewTransitions: true, reducedMotion: false }
  assert.equal(fadeAppearance(here, { ...here, theme: 'light' }, on), true)
  assert.equal(fadeAppearance(here, { ...here, palette: 'ocean' }, on), true)
  assert.equal(fadeAppearance(here, here, on), false)
  assert.equal(fadeAppearance(here, { ...here, theme: 'light' }, { viewTransitions: true, reducedMotion: true }), false)
  assert.equal(fadeAppearance(here, { ...here, theme: 'light' }, { viewTransitions: false, reducedMotion: false }), false)
})
