import { test } from 'node:test'
import assert from 'node:assert/strict'
import { demoNets } from '../demo-logic.ts'
import { betaNetworkStates, networkStates } from '../platforms-logic.ts'
import { libelleProgramme, notifications, repartition } from '../home/home-logic.ts'

const noms = (l: readonly { platform: string }[]) => l.map(n => n.platform)

test('vue bêta : tout part à l’heure, sauf TikTok, validé dans l’app ; aucun réseau « bientôt »', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(r.direct), ['youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(noms(r.brouillon), ['tiktok'])
  assert.deepEqual(r.bientot, [])
})

test('validations du jour sans la bêta : Meta reste fermé', () => {
  const r = repartition(demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(r.bientot), ['instagram', 'threads', 'facebook'])
})

test('audit TikTok passé : plus de réseau à valider', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'accepte' })))
  assert.equal(r.bientot.length, 0)
  assert.equal(r.brouillon.length, 0)
})

test('notifications du téléphone : YouTube, Podcast, Instagram, TikTok, dans cet ordre', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(notifications(r)), ['youtube', 'podcast', 'instagram', 'tiktok'])
  const fermes = repartition(demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(notifications(fermes)), ['youtube', 'podcast', 'tiktok'])
})

test('libelleProgramme : jour court et heure sur 24 h', () => {
  const d = new Date(2026, 11, 10, 18, 23)
  assert.equal(libelleProgramme(d, 'fr'), 'jeu. 18:23')
  assert.equal(libelleProgramme(d, 'fr-FR'), 'jeu. 18:23')
  assert.equal(libelleProgramme(d, 'en'), 'Thu 18:23')
  assert.equal(libelleProgramme(d, 'en-US'), 'Thu 18:23')
})
