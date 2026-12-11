import { test } from 'node:test'
import assert from 'node:assert/strict'
import { demoNets } from '../demo-logic.ts'
import { FAQ } from '../faq.ts'
import { betaNetworkStates, networkStates } from '../plateformes-logic.ts'
import { FAQ_ACCUEIL, QUESTIONS, notifications, phraseReseaux, podcastEnDernier, questionsChoisies, repartition } from './accueil-logic.ts'

const noms = (l: readonly { platform: string }[]) => l.map(n => n.platform)

test('vue bêta : tout part à l’heure, sauf TikTok, validé dans l’app ; aucun réseau « bientôt »', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(r.direct), ['youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(noms(r.brouillon), ['tiktok'])
  assert.deepEqual(r.bientot, [])
  assert.match(phraseReseaux(r), /\{brouillon\}, tu n’as plus qu’à valider la publication/)
})

test('validations du jour sans la bêta : Meta reste fermé', () => {
  const r = repartition(demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(r.bientot), ['instagram', 'threads', 'facebook'])
})

test('audit TikTok passé : plus de réseau à valider, ni de brouillon dans la phrase', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'accepte' })))
  assert.equal(r.bientot.length, 0)
  assert.equal(r.brouillon.length, 0)
  assert.doesNotMatch(phraseReseaux(r), /\{brouillon\}/)
})

test('notifications du téléphone : YouTube, Podcast, Instagram, TikTok, dans cet ordre', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(notifications(r)), ['youtube', 'podcast', 'instagram', 'tiktok'])
  const fermes = repartition(demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(notifications(fermes)), ['youtube', 'podcast', 'tiktok'])
})

test('chaque question reprise existe dans la FAQ de landing/faq.ts, dans l’ordre voulu', () => {
  assert.deepEqual(questionsChoisies(FAQ).map(([q]) => q), [...QUESTIONS])
  assert.deepEqual(FAQ_ACCUEIL, questionsChoisies(FAQ))
})

test('le podcast passe en dernier, l’ordre des autres est gardé', () => {
  const r = repartition(demoNets(betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(podcastEnDernier(r.direct)), ['youtube', 'instagram', 'threads', 'facebook', 'linkedin', 'podcast'])
})
