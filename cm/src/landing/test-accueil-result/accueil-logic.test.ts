import { test } from 'node:test'
import assert from 'node:assert/strict'
import { demoNets } from '../demo-logic.ts'
import { FAQ } from '../faq.ts'
import { networkStates } from '../plateformes-logic.ts'
import { QUESTIONS, phraseReseaux, podcastEnDernier, questionsChoisies, repartition } from './accueil-logic.ts'

const noms = (l: readonly { platform: string }[]) => l.map(n => n.platform)

test('aujourd’hui : publiés à l’heure, TikTok en brouillon, Meta bientôt', () => {
  const r = repartition(demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(r.direct), ['youtube', 'podcast', 'linkedin'])
  assert.deepEqual(noms(r.brouillon), ['tiktok'])
  assert.deepEqual(noms(r.bientot), ['instagram', 'threads', 'facebook'])
  assert.match(phraseReseaux(r), /\{brouillon\}/)
})

test('validations passées : plus de réseau « bientôt », ni de brouillon dans la phrase', () => {
  const r = repartition(demoNets(networkStates({ meta: 'avance', tiktok: 'accepte' })))
  assert.equal(r.bientot.length, 0)
  assert.equal(r.brouillon.length, 0)
  assert.doesNotMatch(phraseReseaux(r), /\{brouillon\}/)
})

test('chaque question reprise existe dans la FAQ de l’accueil, dans l’ordre voulu', () => {
  assert.deepEqual(questionsChoisies(FAQ).map(([q]) => q), [...QUESTIONS])
})

test('le podcast passe en dernier, l’ordre des autres est gardé', () => {
  const r = repartition(demoNets(networkStates({ meta: 'standard', tiktok: 'en_revue' })))
  assert.deepEqual(noms(podcastEnDernier(r.direct)), ['youtube', 'linkedin', 'podcast'])
})
