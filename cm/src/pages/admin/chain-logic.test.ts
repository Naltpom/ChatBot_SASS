import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { AdminBrick, AdminPlan } from '../../api/admin-chain'
import {
  brickGroups, brickLabel, brickSummary, closedBy, costLines, effectLabel, exceptionCounts, filterBricks, groupState,
  limitLabel, NO_FILTER, parseLimit, parsePrice, planBody, planErrors, planForm, planOf, preview, priceInput, priceText,
  knownCount, providerLabel, providersOf, removedFeatures, unknownFeatures, usageLines, withFeatures,
} from './chain-logic.ts'

const brick = (o: Partial<AdminBrick> = {}): AdminBrick => ({
  key: 'content.post.published', feature: 'brick.content.post.published', kind: 'trigger', provider: 'content', version: 1,
  label: 'Publication en ligne', label_en: 'Post published', summary: 'Quand une publication part', summary_en: null,
  usable: true, inputs: [], outputs: [], cost: {}, effect: 'none', default: null, auto: 'Admins de CM', exceptions: [],
  rules: 0, plans: [], ...o,
})
const plan = (o: Partial<AdminPlan> = {}): AdminPlan => ({
  id: 1, code: 'p10', label: 'Plan 10 €', price_cents: 1000, features: [], created_at: null, updated_at: null,
  limits: { chain_rules: 5, chain_runs_month: 300, clip_jobs_month: null }, ...o,
})
const LIMITS = ['chain_rules', 'chain_runs_month', 'clip_jobs_month']

test('libellé et phrase dans la langue, repli sur le français puis sur la clé', () => {
  assert.equal(brickLabel(brick(), 'en'), 'Post published')
  assert.equal(brickLabel(brick(), 'fr'), 'Publication en ligne')
  assert.equal(brickLabel(brick({ label: '', label_en: null }), 'en'), 'content.post.published')
  assert.equal(brickSummary(brick(), 'en'), 'Quand une publication part')
  assert.equal(effectLabel('publish'), 'Publication')
  assert.equal(effectLabel('teleport'), 'teleport')
})

test('fournisseurs et groupes dans l’ordre de l’API, libellé de repli', () => {
  const bricks = [brick({ key: 'a', provider: 'content' }), brick({ key: 'b', provider: 'chain' }), brick({ key: 'c', provider: 'content' })]
  assert.deepEqual(providersOf(bricks), ['content', 'chain'])
  assert.deepEqual(brickGroups(bricks).map(g => [g.provider, g.items.map(b => b.key)]), [['content', ['a', 'c']], ['chain', ['b']]])
  assert.deepEqual(brickGroups([]), [])
  assert.equal(providerLabel('clip'), 'Clip Maker : projets et clips')
  assert.equal(providerLabel('webhook'), 'Webhooks : appels d’URL')
  assert.equal(providerLabel('twitch'), 'twitch')
})

test('filtres : type, fournisseur, recherche sans casse ni accents sur plusieurs mots', () => {
  const bricks = [
    brick({ key: 'content.post.published', kind: 'trigger', provider: 'content' }),
    brick({ key: 'community.comment.reply', kind: 'action', provider: 'community', label: 'Répondre', label_en: 'Reply', summary: 'Répond au commentaire' }),
    brick({ key: 'chain.delay', kind: 'action', provider: 'chain', label: 'Attendre', label_en: null, summary: 'Attend un délai' }),
  ]
  const keys = (f: Partial<typeof NO_FILTER>) => filterBricks(bricks, { ...NO_FILTER, ...f }).map(b => b.key)
  assert.equal(keys({}).length, 3)
  assert.deepEqual(keys({ kind: 'action' }), ['community.comment.reply', 'chain.delay'])
  assert.deepEqual(keys({ provider: 'chain' }), ['chain.delay'])
  assert.deepEqual(keys({ kind: 'trigger', provider: 'chain' }), [])
  assert.deepEqual(keys({ q: 'REPONDRE' }), ['community.comment.reply'])
  assert.deepEqual(keys({ q: 'reply' }), ['community.comment.reply'])
  assert.deepEqual(keys({ q: '  délai  attend ' }), ['chain.delay'])
  assert.deepEqual(keys({ q: 'attend publication' }), [])
})

test('coût : ressources non nulles, connues dans l’ordre, inconnues à la fin', () => {
  assert.deepEqual(costLines({ clip_job: 1, reply: 2, http_out: 0, zz: 3 }), [
    { resource: 'reply', label: 'Réponse à un commentaire', units: 2 },
    { resource: 'clip_job', label: 'Projet Clip Maker', units: 1 },
    { resource: 'zz', label: 'zz', units: 3 },
  ])
  assert.deepEqual(costLines({}), [])
})

test('exceptions comptées', () => {
  const ex = (enabled: boolean) => ({ user_id: 1, name: 'A', email: 'a@b.c', enabled, note: null, updated_at: null })
  assert.deepEqual(exceptionCounts(brick({ exceptions: [ex(true), ex(false), ex(false)] })), { on: 1, off: 2 })
  assert.deepEqual(exceptionCounts(brick()), { on: 0, off: 0 })
})

test('prix et limites saisis', () => {
  assert.equal(parsePrice(''), null)
  assert.equal(parsePrice('10'), 1000)
  assert.equal(parsePrice('9,5'), 950)
  assert.equal(parsePrice(' 9.99 '), 999)
  assert.equal(parsePrice('-1'), undefined)
  assert.equal(parsePrice('1,234'), undefined)
  assert.equal(parsePrice('dix'), undefined)
  assert.equal(priceInput(950), '9,5')
  assert.equal(priceInput(null), '')
  assert.equal(parseLimit(''), null)
  assert.equal(parseLimit('0'), 0)
  assert.equal(parseLimit('300'), 300)
  assert.equal(parseLimit('2.5'), undefined)
  assert.equal(parseLimit('-3'), undefined)
})

test('formulaire du plan : lecture, erreurs, corps envoyé', () => {
  const f = planForm(plan({ features: ['brick.b', 'brick.a'] }), LIMITS)
  assert.deepEqual(f, { code: 'p10', label: 'Plan 10 €', price: '10', features: ['brick.a', 'brick.b'],
    limits: { chain_rules: '5', chain_runs_month: '300', clip_jobs_month: '' } })
  assert.deepEqual(planErrors(f, LIMITS), {})
  assert.deepEqual(planBody(f, LIMITS), { code: 'p10', label: 'Plan 10 €', price_cents: 1000, features: ['brick.a', 'brick.b'],
    limits: { chain_rules: 5, chain_runs_month: 300, clip_jobs_month: null } })
  const empty = planForm(null, LIMITS)
  assert.deepEqual(empty.limits, { chain_rules: '', chain_runs_month: '', clip_jobs_month: '' })
  assert.deepEqual(Object.keys(planErrors(empty, LIMITS)), ['code', 'label'])
  const bad = { ...f, code: 'Plan 10', label: 'x'.repeat(121), price: '-2', limits: { ...f.limits, chain_rules: 'cinq' } }
  assert.deepEqual(Object.keys(planErrors(bad, LIMITS)), ['code', 'label', 'price', 'limit.chain_rules'])
  assert.equal(planBody({ ...f, price: '' }, LIMITS).price_cents, null)
})

test('briques du plan : cocher, décocher, état d’un groupe', () => {
  assert.deepEqual(withFeatures(['brick.b'], ['brick.a', 'brick.b'], true), ['brick.a', 'brick.b'])
  assert.deepEqual(withFeatures(['brick.a', 'brick.b', 'brick.c'], ['brick.a', 'brick.b'], false), ['brick.c'])
  assert.equal(groupState(['brick.a'], ['brick.a', 'brick.b']), 'some')
  assert.equal(groupState(['brick.a', 'brick.b'], ['brick.a', 'brick.b']), 'all')
  assert.equal(groupState([], ['brick.a']), 'none')
})

test('briques fermées par un plan et aperçu de la liste', () => {
  const bricks = [brick({ feature: 'brick.a' }), brick({ feature: 'brick.b' }), brick({ feature: 'brick.c' })]
  assert.deepEqual(closedBy({ features: ['brick.b'] }, bricks).map(b => b.feature), ['brick.a', 'brick.c'])
  assert.deepEqual(closedBy({ features: [] }, bricks).length, 3)
  assert.deepEqual(preview(['a', 'b', 'c'], 2), { shown: ['a', 'b'], rest: 1 })
  assert.deepEqual(preview(['a'], 2), { shown: ['a'], rest: 0 })
})

test('plan actuel d’une personne', () => {
  const holder = { user_id: 7, name: 'A', email: 'a@b.c', since: null, usage: {} }
  const plans = [plan({ id: 1, holders: [] }), plan({ id: 2, holders: [holder] })]
  assert.equal(planOf(plans, 7)?.id, 2)
  assert.equal(planOf(plans, 8), null)
})

test('consommation : ordre des clés, plafond atteint, sans limite', () => {
  const usage = { chain_rules: { used: 5, max: 5 }, chain_runs_month: { used: 12, max: 300 }, clip_jobs_month: { used: 3, max: null } }
  assert.deepEqual(usageLines(usage, LIMITS), [
    { key: 'chain_rules', label: 'Automatisations', used: 5, max: 5, full: true },
    { key: 'chain_runs_month', label: 'Exécutions ce mois-ci', used: 12, max: 300, full: false },
    { key: 'clip_jobs_month', label: 'Projets Clip Maker ce mois-ci', used: 3, max: null, full: false },
  ])
  assert.deepEqual(usageLines({}, LIMITS), [])
  assert.equal(limitLabel('hooks_max'), 'hooks_max')
})

test('prix affiché', () => {
  assert.equal(priceText(null, 'fr-FR'), null)
  assert.match(priceText(1000, 'fr-FR') ?? '', /^10,00\s€$/)
  assert.equal(priceText(950, 'en-GB'), '€9.50')
})

test('clés du plan absentes du catalogue, gardées par le formulaire et décochables', () => {
  const bricks = [brick({ feature: 'brick.a' }), brick({ feature: 'brick.b' })]
  assert.deepEqual(unknownFeatures(['brick.a', 'brick.old', 'brick.zz'], bricks), ['brick.old', 'brick.zz'])
  assert.deepEqual(unknownFeatures(['brick.a'], bricks), [])
  const f = planForm(plan({ features: ['brick.old', 'brick.a'] }), LIMITS)
  assert.deepEqual(f.features, ['brick.a', 'brick.old'])
  assert.deepEqual(planBody({ ...f, features: withFeatures(f.features, ['brick.old'], false) }, LIMITS).features, ['brick.a'])
})

test('briques retirées d’un plan : ordre du catalogue, libellé, sans les clés inconnues', () => {
  const bricks = [brick({ feature: 'brick.a', label: 'A', label_en: 'A en' }), brick({ feature: 'brick.b', label: 'B', label_en: null })]
  assert.deepEqual(removedFeatures(['brick.old', 'brick.b', 'brick.a'], ['brick.a'], bricks, 'fr'), ['B'])
  assert.deepEqual(removedFeatures(['brick.old', 'brick.a'], ['brick.a'], bricks, 'fr'), [])
  assert.deepEqual(removedFeatures(['brick.a', 'brick.b'], [], bricks, 'en'), ['A en', 'B'])
  assert.deepEqual(removedFeatures(['brick.a'], ['brick.a', 'brick.b'], bricks, 'fr'), [])
})

test('briques permises comptées dans le catalogue seulement', () => {
  const bricks = [brick({ feature: 'brick.a' }), brick({ feature: 'brick.b' })]
  assert.equal(knownCount(['brick.a', 'brick.b', 'brick.old'], bricks), 2)
  assert.equal(knownCount(['brick.old'], bricks), 0)
  assert.equal(knownCount([], bricks), 0)
})
