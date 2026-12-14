import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Brick, Catalog, Definition } from '../../../core/apps/chain/rules/chain.ts'
import { blockPaths, blockVariables, compatibleVars, definitionToSend, fieldsOf, slotsOf } from '../../../core/apps/chain/rules/chain-form.ts'
import type { Translate } from '../../../core/socle/planning-actions.ts'
import { appendAt, apiPath, blankDraft, blockFor, brickOf, moveAt, getAt, pickable, removeAt, sameDraft, setAt, setParamAt, setParams, templateDraft, switchGroup, toggleNot, withVariable } from '../../../core/apps/chain/rules/chain-editor.ts'
import { fieldErrors, fieldKey, parseScalar, serverError, shownInline, trialExamples } from './editor-logic.ts'

const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))

const brick = (key: string, kind: Brick['kind'], params: Brick['params'] = { type: 'object', properties: {} },
  over: Partial<Brick> = {}): Brick =>
  ({ key, kind, version: 1, provider: key.split('.')[0], label: key, summary: key, params, outputs: {}, ...over })

const AGE = brick('content.video.age', 'trigger', {
  type: 'object', required: ['hours'],
  properties: { hours: { type: 'integer', minimum: 1, default: 48 }, account: { type: 'integer', 'x-source': 'accounts' } },
}, { outputs: { video: 'video', likes: 'number' } })
const ADD = brick('content.post.add_platforms', 'action', {
  type: 'object',
  properties: {
    mode: { type: 'string', enum: ['now', 'slot'], default: 'slot' },
    at: { type: 'string', format: 'date-time', 'x-show-if': { mode: 'now' } },
    note: { type: 'string' },
  },
}, { outputs: { post: 'post' } })
const CATALOG: Catalog = {
  bricks: [
    AGE, ADD,
    brick('content.video.metric', 'condition', { type: 'object', properties: { min: { type: 'integer' } } }),
    brick('chain.runs.daily_max', 'condition'),
    brick('chain.flow.if', 'action', undefined, { outputs: { result: 'bool' } }),
    brick('chain.notify.me', 'action', { type: 'object', properties: { text: { type: 'string' } } }),
  ],
  templates: [{
    key: 'content.catch_up', provider: 'content', jobs: [], title: 'Rattrapage', description: '', gain: '', missing: [],
    definition: {
      trigger: { key: 'content.video.age', version: 1, params: { hours: 48, account: { 'x-fill': true } } },
      conditions: [], steps: [{ key: 'content.post.add_platforms', version: 1, params: { mode: 'slot' } }],
    },
  }],
  choices: { accounts: [{ value: 12, label: '@ghosthands.music' }] },
}

const block = (key: string) => blockFor(brickOf(CATALOG, key) ?? assert.fail(key))

test('blocs imbriqués : ajout et retrait à tout niveau, sous-étapes des blocs de contrôle', () => {
  let def = blankDraft().definition
  def = setAt(def, ['trigger'], block('content.video.age'))
  def = appendAt(def, ['steps'], block('chain.flow.if'))
  assert.deepEqual(slotsOf(getAt(def, ['steps', 0]) as never), ['then', 'else'])
  assert.deepEqual(slotsOf(block('chain.notify.me')), [])
  def = appendAt(def, ['steps', 0, 'then'], block('chain.notify.me'))
  def = appendAt(def, ['steps', 0, 'else'], block('content.post.add_platforms'))
  def = appendAt(def, ['steps', 0, 'then'], block('content.post.add_platforms'))
  assert.deepEqual(blockPaths(def).map(b => apiPath(b.path)),
    ['trigger', 'steps.1', 'steps.1.then.0', 'steps.1.then.1', 'steps.1.else.0'])
  def = removeAt(def, ['steps', 0, 'then', 0])
  assert.deepEqual(blockPaths(def).map(b => `${apiPath(b.path)}:${b.block.key}`),
    ['trigger:content.video.age', 'steps.1:chain.flow.if', 'steps.1.then.0:content.post.add_platforms',
      'steps.1.else.0:content.post.add_platforms'])
  assert.equal(removeAt(def, ['trigger']).trigger, null)
  assert.deepEqual(removeAt(def, ['steps', 0]).steps, [])
})

test('conditions : groupes, « non », retrait du « non » avec ce qu’il contient', () => {
  let def: Definition = blankDraft().definition
  def = appendAt(def, ['conditions'], block('content.video.metric'))
  def = appendAt(def, ['conditions'], { any: [] })
  def = appendAt(def, ['conditions', 1, 'any'], block('chain.runs.daily_max'))
  def = appendAt(def, ['conditions', 1, 'any'], block('content.video.metric'))
  def = toggleNot(def, ['conditions', 1, 'any', 0])
  def = switchGroup(def, ['conditions', 1])
  assert.deepEqual(blockPaths(def).map(b => apiPath(b.path)),
    ['conditions.0', 'conditions.1.all.0.not', 'conditions.1.all.1'])
  assert.deepEqual(toggleNot(def, ['conditions', 1, 'all', 0]).conditions[1],
    { all: [{ key: 'chain.runs.daily_max', version: 1, params: {} }, { key: 'content.video.metric', version: 1, params: {} }] })
  const without = removeAt(def, ['conditions', 1, 'all', 0, 'not'])
  assert.deepEqual(without.conditions[1], { all: [{ key: 'content.video.metric', version: 1, params: {} }] })
  assert.equal(def.conditions.length, 2)
})

test('déplacement dans une liste, sans effet au bord', () => {
  let def = appendAt(appendAt(blankDraft().definition, ['steps'], block('chain.notify.me')), ['steps'], block('chain.flow.if'))
  def = moveAt(def, ['steps', 1], -1)
  assert.deepEqual(def.steps.map(s => s.key), ['chain.flow.if', 'chain.notify.me'])
  assert.equal(moveAt(def, ['steps', 0], -1), def)
})

test('modèle : pré-rempli, champ x-fill à compléter seulement à l’activation', () => {
  const draft = templateDraft(CATALOG, 'content.catch_up') ?? assert.fail('content.catch_up')
  assert.equal(draft.title, 'Rattrapage')
  assert.deepEqual(draft.definition.trigger?.params, { hours: 48, account: { 'x-fill': true } })
  assert.notEqual(draft.definition, CATALOG.templates[0].definition)
  const account = fieldsOf(AGE.params, (draft.definition.trigger ?? assert.fail('trigger')).params, CATALOG.choices).find(f => f.name === 'account') ?? assert.fail('account')
  assert.equal(account.toFill, true)
  assert.deepEqual(fieldErrors(draft.definition, CATALOG, t, false), {})
  assert.deepEqual(fieldErrors(draft.definition, CATALOG, t, true), { 'trigger.params.account': 'À compléter avant d’activer.' })
  assert.equal(templateDraft(CATALOG, 'inconnu'), null)
  assert.equal(templateDraft(CATALOG, null), null)
})

test('briques proposées : celles du catalogue, par nom ; une brique absente (coupée) n’est jamais ajoutée', () => {
  assert.deepEqual(pickable(CATALOG, 'action').map(b => b.key), ['chain.flow.if', 'chain.notify.me', 'content.post.add_platforms'])
  assert.equal(brickOf(CATALOG, 'twitch.clip.make'), undefined)
  assert.deepEqual(pickable(CATALOG, 'trigger').map(b => b.key), ['content.video.age'])
})

test('définition envoyée : seulement les paramètres du schéma et affichés, à tout niveau', () => {
  let def = setAt(blankDraft().definition, ['trigger'], block('content.video.age'))
  def = setParams(def, ['trigger'], { hours: 24, stale: 1 })
  def = appendAt(def, ['steps'], block('chain.flow.if'))
  def = appendAt(def, ['steps', 0, 'then'], block('content.post.add_platforms'))
  def = setParams(def, ['steps', 0, 'then', 0], { mode: 'slot', at: '2026-12-05T10:00:00Z', note: 'x' })
  def = appendAt(def, ['conditions'], { not: block('content.video.metric') })
  def = setParams(def, ['conditions', 0, 'not'], { min: 100, old: true })
  assert.deepEqual(definitionToSend(def, CATALOG), {
    trigger: { key: 'content.video.age', version: 1, params: { hours: 24 } },
    conditions: [{ not: { key: 'content.video.metric', version: 1, params: { min: 100 } } }],
    steps: [{ key: 'chain.flow.if', version: 1, params: {},
      then: [{ key: 'content.post.add_platforms', version: 1, params: { mode: 'slot', note: 'x' } }], else: [] }],
  })
  const unknown = appendAt(blankDraft().definition, ['steps'], { key: 'gone.brick.x', version: 2, params: { a: 1 } })
  assert.deepEqual(definitionToSend(unknown, CATALOG).steps, [{ key: 'gone.brick.x', version: 2, params: { a: 1 } }])
})

test('erreurs : clés au format de l’API, variables offertes par position', () => {
  let def = setAt(blankDraft().definition, ['trigger'], block('content.video.age'))
  def = appendAt(def, ['steps'], block('content.post.add_platforms'))
  def = appendAt(def, ['steps'], block('chain.notify.me'))
  def = setParams(def, ['trigger'], { hours: 0 })
  def = setParams(def, ['steps', 1], { text: 'vu {{steps.2.post}}' })
  assert.deepEqual(fieldErrors(def, CATALOG, t, false), {
    'trigger.params.hours': 'Au moins 1.',
    'steps.2.params.text': 'Variable inconnue : steps.2.post.',
  })
  assert.equal(fieldKey(['steps', 0, 'else', 2], 'x'), 'steps.1.else.2.params.x')
  assert.deepEqual(blockVariables(def, CATALOG, ['steps', 1]).map(v => v.name), ['trigger.video', 'trigger.likes', 'steps.1.post'])
  assert.deepEqual(blockVariables(def, CATALOG, ['conditions', 0]).map(v => v.name), ['trigger.video', 'trigger.likes'])
  assert.deepEqual(blockVariables(def, CATALOG, ['trigger']), [])
})

test('sous-étape d’un « si » : la sortie du bloc parent est offerte et acceptée', () => {
  let def = setAt(blankDraft().definition, ['trigger'], block('content.video.age'))
  def = appendAt(def, ['steps'], block('chain.flow.if'))
  def = appendAt(def, ['steps', 0, 'then'], block('chain.notify.me'))
  def = setParams(def, ['steps', 0, 'then', 0], { text: 'si {{steps.1.result}}' })
  assert.deepEqual(blockVariables(def, CATALOG, ['steps', 0, 'then', 0]).map(v => v.name),
    ['trigger.video', 'trigger.likes', 'steps.1.result'])
  assert.deepEqual(fieldErrors(def, CATALOG, t, false), {})
})

test('erreur 422 : à son champ, à son bloc, ou en tête', () => {
  const def = appendAt(setAt(blankDraft().definition, ['trigger'], block('content.video.age')), ['steps'], block('chain.notify.me'))
  const err = serverError({ code: 'variable_type', message: 'non', path: 'steps.1.params.text' }, 'La variable ne convient pas.')
  assert.deepEqual(err, { path: 'steps.1.params.text', message: 'La variable ne convient pas.' })
  assert.equal(serverError(undefined, 'Erreur').path, null)
  assert.equal(shownInline('steps.1.params.text', def), true)
  assert.equal(shownInline('steps.1', def), true)
  assert.equal(shownInline('title', def), true)
  assert.equal(shownInline('steps.2.params.text', def), false)
  assert.equal(shownInline(null, def), false)
})

test('saisie : nombres, variables, brouillon modifié, exemples de l’essai', () => {
  assert.equal(parseScalar('integer', '12'), 12)
  assert.equal(parseScalar('integer', ''), undefined)
  assert.equal(parseScalar('text', '12'), '12')
  const text = fieldsOf(ADD.params, {}, {}).find(f => f.name === 'note') ?? assert.fail('note')
  const mode = fieldsOf(ADD.params, {}, {}).find(f => f.name === 'mode') ?? assert.fail('mode')
  assert.equal(withVariable(text, 'Vidéo ', 'trigger.video'), 'Vidéo {{trigger.video}}')
  assert.equal(withVariable(mode, 'now', 'trigger.video'), '{{trigger.video}}')
  assert.equal(sameDraft(blankDraft(), blankDraft()), true)
  assert.equal(sameDraft(blankDraft(), { ...blankDraft(), title: 'x' }), false)
  assert.deepEqual(trialExamples(Array.from({ length: 12 }, (_, i) => (i ? { n: i } : 'a'))).slice(0, 2), ['a', '{"n":1}'])
  assert.equal(trialExamples(Array.from({ length: 12 }, () => 'x')).length, 10)
})

const PUBLISH = brick('content.post.publish', 'action', {
  type: 'object',
  properties: {
    platform: { type: 'string', enum: ['instagram', 'tiktok'], 'x-kinds': { instagram: ['video', 'story'], tiktok: ['video'] } },
    kind: { type: 'string', enum: ['video', 'story'] },
    account: { type: 'string', 'x-source': 'accounts', 'x-filter': 'platform' },
    instagram_share_to_feed: { type: 'boolean', default: true, 'x-show-if': { platform: 'instagram' } },
    caption: { type: 'string' },
  },
})
const WITH_PUBLISH: Catalog = { ...CATALOG, bricks: [...CATALOG.bricks, PUBLISH] }

test('saisie d’un paramètre : un pilote changé retire ce qu’il ne permet plus et remet les défauts revenus', () => {
  const path = ['steps', 0, 'then', 0]
  let def = appendAt(blankDraft().definition, ['steps'], block('chain.flow.if'))
  def = appendAt(def, path.slice(0, -1), {
    key: PUBLISH.key, version: 1,
    params: { platform: 'instagram', kind: 'story', account: 'instagram:12', instagram_share_to_feed: true, caption: 'x' },
  })
  const params = () => (getAt(def, path) as { params: Record<string, unknown> }).params
  def = setParamAt(def, WITH_PUBLISH, path, 'platform', 'tiktok')
  assert.deepEqual(params(), { platform: 'tiktok', instagram_share_to_feed: true, caption: 'x' })
  def = setParams(def, path, { platform: 'tiktok', caption: 'x' })
  def = setParamAt(def, WITH_PUBLISH, path, 'platform', 'instagram')
  assert.deepEqual(params(), { platform: 'instagram', caption: 'x', instagram_share_to_feed: true })
  def = setParamAt(def, WITH_PUBLISH, path, 'caption', undefined)
  assert.deepEqual(params(), { platform: 'instagram', instagram_share_to_feed: true })
  assert.equal(setParamAt(def, WITH_PUBLISH, ['steps', 4], 'caption', 'y'), def)
  const gone = setParamAt(def, CATALOG, path, 'caption', 'y')
  assert.deepEqual((getAt(gone, path) as { params: Record<string, unknown> }).params,
    { platform: 'instagram', instagram_share_to_feed: true, caption: 'y' })
})

test('champ pilote : aucune variable proposée, même du type attendu', () => {
  const vars = [{ name: 'trigger.platform', type: 'platform' }, { name: 'trigger.text', type: 'text' }]
  const fields = fieldsOf(PUBLISH.params, { platform: 'instagram' }, {})
  const field = (name: string) => fields.find(f => f.name === name) ?? assert.fail(name)
  assert.deepEqual(compatibleVars(field('platform'), vars), [])
  assert.deepEqual(compatibleVars(field('kind'), vars), [])
  assert.deepEqual(compatibleVars(field('caption'), vars).map(v => v.name), ['trigger.platform', 'trigger.text'])
})
