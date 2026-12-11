import { test } from 'node:test'
import assert from 'node:assert/strict'
import { BETA_STEPS } from '../etapes-logic.ts'
import { networkStates, type Approvals } from '../plateformes-logic.ts'
import { byReach, heroNetworks, HERO_NAMES_MAX, pendingGroups, reachOf, RESULT_STEPS, resultSteps } from './result-logic.ts'

const TODAY: Approvals = { meta: 'standard', tiktok: 'en_revue' }
const ALL_OPEN: Approvals = { meta: 'avance', tiktok: 'accepte' }

test('aujourd’hui : YouTube, le podcast et LinkedIn publient, TikTok en brouillon, Meta bientôt', () => {
  const reach = Object.fromEntries(networkStates(TODAY).map(s => [s.platform, reachOf(s)]))
  assert.deepEqual(reach, {
    youtube: 'publie', podcast: 'publie', linkedin: 'publie', tiktok: 'brouillon',
    instagram: 'bientot', threads: 'bientot', facebook: 'bientot',
  })
})

test('ce qui marche passe devant, l’ordre du registre est gardé dans chaque groupe', () => {
  const order = byReach(networkStates(TODAY)).map(s => s.platform)
  assert.deepEqual(order, ['youtube', 'podcast', 'linkedin', 'tiktok', 'instagram', 'threads', 'facebook'])
})

test('le titre nomme les réseaux qui publient, « ton podcast » en dernier', () => {
  assert.deepEqual(heroNetworks(networkStates(TODAY)), { kind: 'names', names: ['YouTube', 'LinkedIn', 'ton podcast'] })
})

test('trop de réseaux pour les nommer : le titre les compte', () => {
  const states = networkStates(ALL_OPEN)
  const live = states.filter(s => reachOf(s) === 'publie').length
  assert.ok(live > HERO_NAMES_MAX)
  assert.deepEqual(heroNetworks(states), { kind: 'count', n: live })
})

test('le reste est groupé par état : TikTok seul, puis les trois réseaux de Meta', () => {
  const groups = pendingGroups(networkStates(TODAY))
  assert.deepEqual(groups.map(g => [g.reach, g.networks.map(s => s.platform)]), [
    ['brouillon', ['tiktok']],
    ['bientot', ['instagram', 'threads', 'facebook']],
  ])
})

test('tout ouvert : plus rien à annoncer sous le titre', () => {
  const states = networkStates(ALL_OPEN)
  assert.deepEqual(pendingGroups(states).flatMap(g => g.networks.map(s => s.platform)),
    states.filter(s => reachOf(s) !== 'publie').map(s => s.platform))
})

test('étapes : quatre, et la liste d’attente remplace la création du compte en bêta privée', () => {
  assert.equal(resultSteps(false).length, 4)
  assert.deepEqual(resultSteps(true), [...BETA_STEPS, ...RESULT_STEPS.slice(1)])
})
