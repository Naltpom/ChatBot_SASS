import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import type { Brick, Catalog, Definition } from '../../core/chain.ts'
import { fieldsOf } from '../../core/chain-form.ts'
import type { Translate } from '../../core/planning-actions.ts'
import {
  addNode, apiPath, blankDraft, blockFor, blockPaths, definitionToSend, EDITOR_LOGIC_TEXTS, fieldErrors, fieldKey,
  moveNode, nodeAt, parseScalar, pickerBricks, removeNode, sameDraft, serverError, setBlock, setParams, shownInline,
  slotsOf, templateDraft, toggleGroup, toggleNot, trialExamples, varsFor, withVariable,
} from './editor-logic.ts'

const dictDir = new URL('../../i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replace(/\\(['"`\\])/g, '$1'))
}
const t: Translate = (k, p = {}) => k.replace(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))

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
    brick('chain.flow.if', 'action'),
    brick('chain.notify.me', 'action', { type: 'object', properties: { text: { type: 'string' } } }),
    brick('twitch.clip.make', 'action', undefined, { cut: true }),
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

const block = (key: string) => blockFor(CATALOG, key)!

test('textes de l’éditeur : tous traduits en anglais', () => {
  assert.deepEqual(EDITOR_LOGIC_TEXTS.filter(k => !keys.has(k)), [])
})

test('blocs imbriqués : ajout et retrait à tout niveau, sous-étapes des blocs de contrôle', () => {
  let def = blankDraft().definition
  def = setBlock(def, ['trigger'], block('content.video.age'))
  def = addNode(def, ['steps'], block('chain.flow.if'))
  assert.deepEqual(slotsOf(nodeAt(def, ['steps', 0]) as never), ['then', 'else'])
  assert.deepEqual(slotsOf(block('chain.notify.me')), [])
  def = addNode(def, ['steps', 0, 'then'], block('chain.notify.me'))
  def = addNode(def, ['steps', 0, 'else'], block('content.post.add_platforms'))
  def = addNode(def, ['steps', 0, 'then'], block('content.post.add_platforms'))
  assert.deepEqual(blockPaths(def).map(b => apiPath(b.path)),
    ['trigger', 'steps.1', 'steps.1.then.0', 'steps.1.then.1', 'steps.1.else.0'])
  def = removeNode(def, ['steps', 0, 'then', 0])
  assert.deepEqual(blockPaths(def).map(b => `${apiPath(b.path)}:${b.block.key}`),
    ['trigger:content.video.age', 'steps.1:chain.flow.if', 'steps.1.then.0:content.post.add_platforms',
      'steps.1.else.0:content.post.add_platforms'])
  assert.equal(removeNode(def, ['trigger']).trigger, null)
  assert.deepEqual(removeNode(def, ['steps', 0]).steps, [])
})

test('conditions : groupes, « non », retrait du « non » avec ce qu’il contient', () => {
  let def: Definition = blankDraft().definition
  def = addNode(def, ['conditions'], block('content.video.metric'))
  def = addNode(def, ['conditions'], { any: [] })
  def = addNode(def, ['conditions', 1, 'any'], block('chain.runs.daily_max'))
  def = addNode(def, ['conditions', 1, 'any'], block('content.video.metric'))
  def = toggleNot(def, ['conditions', 1, 'any', 0])
  def = toggleGroup(def, ['conditions', 1])
  assert.deepEqual(blockPaths(def).map(b => apiPath(b.path)),
    ['conditions.0', 'conditions.1.all.0.not', 'conditions.1.all.1'])
  assert.deepEqual(toggleNot(def, ['conditions', 1, 'all', 0]).conditions[1],
    { all: [{ key: 'chain.runs.daily_max', version: 1, params: {} }, { key: 'content.video.metric', version: 1, params: {} }] })
  const without = removeNode(def, ['conditions', 1, 'all', 0, 'not'])
  assert.deepEqual(without.conditions[1], { all: [{ key: 'content.video.metric', version: 1, params: {} }] })
  assert.equal(def.conditions.length, 2)
})

test('déplacement dans une liste, sans effet au bord', () => {
  let def = addNode(addNode(blankDraft().definition, ['steps'], block('chain.notify.me')), ['steps'], block('chain.flow.if'))
  def = moveNode(def, ['steps', 1], -1)
  assert.deepEqual(def.steps.map(s => s.key), ['chain.flow.if', 'chain.notify.me'])
  assert.equal(moveNode(def, ['steps', 0], -1), def)
})

test('modèle : pré-rempli, champ x-fill à compléter seulement à l’activation', () => {
  const draft = templateDraft(CATALOG, 'content.catch_up')!
  assert.equal(draft.title, 'Rattrapage')
  assert.deepEqual(draft.definition.trigger?.params, { hours: 48, account: { 'x-fill': true } })
  assert.notEqual(draft.definition, CATALOG.templates[0].definition)
  const account = fieldsOf(AGE.params, draft.definition.trigger!.params, CATALOG.choices).find(f => f.name === 'account')!
  assert.equal(account.toFill, true)
  assert.deepEqual(fieldErrors(draft.definition, CATALOG, t, false), {})
  assert.deepEqual(fieldErrors(draft.definition, CATALOG, t, true), { 'trigger.params.account': 'À compléter avant d’activer.' })
  assert.equal(templateDraft(CATALOG, 'inconnu'), null)
  assert.equal(templateDraft(CATALOG, null), null)
})

test('brique coupée : montrée à part, jamais ajoutée', () => {
  const actions = pickerBricks(CATALOG, 'action')
  assert.deepEqual(actions.open.map(b => b.key), ['chain.flow.if', 'chain.notify.me', 'content.post.add_platforms'])
  assert.deepEqual(actions.cut.map(b => b.key), ['twitch.clip.make'])
  assert.equal(blockFor(CATALOG, 'twitch.clip.make'), null)
  assert.equal(blockFor(CATALOG, 'absente'), null)
  assert.deepEqual(pickerBricks(CATALOG, 'trigger').open.map(b => b.key), ['content.video.age'])
})

test('définition envoyée : seulement les paramètres du schéma et affichés, à tout niveau', () => {
  let def = setBlock(blankDraft().definition, ['trigger'], block('content.video.age'))
  def = setParams(def, ['trigger'], { hours: 24, stale: 1 })
  def = addNode(def, ['steps'], block('chain.flow.if'))
  def = addNode(def, ['steps', 0, 'then'], block('content.post.add_platforms'))
  def = setParams(def, ['steps', 0, 'then', 0], { mode: 'slot', at: '2026-12-05T10:00:00Z', note: 'x' })
  def = addNode(def, ['conditions'], { not: block('content.video.metric') })
  def = setParams(def, ['conditions', 0, 'not'], { min: 100, old: true })
  assert.deepEqual(definitionToSend(def, CATALOG), {
    trigger: { key: 'content.video.age', version: 1, params: { hours: 24 } },
    conditions: [{ not: { key: 'content.video.metric', version: 1, params: { min: 100 } } }],
    steps: [{ key: 'chain.flow.if', version: 1, params: {},
      then: [{ key: 'content.post.add_platforms', version: 1, params: { mode: 'slot', note: 'x' } }] }],
  })
  const unknown = addNode(blankDraft().definition, ['steps'], { key: 'gone.brick.x', version: 2, params: { a: 1 } })
  assert.deepEqual(definitionToSend(unknown, CATALOG).steps, [{ key: 'gone.brick.x', version: 2, params: { a: 1 } }])
})

test('erreurs : clés au format de l’API, variables offertes par position', () => {
  let def = setBlock(blankDraft().definition, ['trigger'], block('content.video.age'))
  def = addNode(def, ['steps'], block('content.post.add_platforms'))
  def = addNode(def, ['steps'], block('chain.notify.me'))
  def = setParams(def, ['trigger'], { hours: 0 })
  def = setParams(def, ['steps', 1], { text: 'vu {{steps.2.post}}' })
  assert.deepEqual(fieldErrors(def, CATALOG, t, false), {
    'trigger.params.hours': 'Au moins 1.',
    'steps.2.params.text': 'Variable inconnue : steps.2.post.',
  })
  assert.equal(fieldKey(['steps', 0, 'else', 2], 'x'), 'steps.1.else.2.params.x')
  assert.deepEqual(varsFor(def, CATALOG, ['steps', 1]).map(v => v.name), ['trigger.video', 'trigger.likes', 'steps.1.post'])
  assert.deepEqual(varsFor(def, CATALOG, ['steps', 0, 'then', 0]).map(v => v.name), ['trigger.video', 'trigger.likes'])
  assert.deepEqual(varsFor(def, CATALOG, ['conditions', 0]).map(v => v.name), ['trigger.video', 'trigger.likes'])
  assert.deepEqual(varsFor(def, CATALOG, ['trigger']), [])
})

test('erreur 422 : à son champ, à son bloc, ou en tête', () => {
  const def = addNode(setBlock(blankDraft().definition, ['trigger'], block('content.video.age')), ['steps'], block('chain.notify.me'))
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
  const text = fieldsOf(ADD.params, {}, {}).find(f => f.name === 'note')!
  const mode = fieldsOf(ADD.params, {}, {}).find(f => f.name === 'mode')!
  assert.equal(withVariable(text, 'Vidéo ', 'trigger.video'), 'Vidéo {{trigger.video}}')
  assert.equal(withVariable(mode, 'now', 'trigger.video'), '{{trigger.video}}')
  assert.equal(sameDraft(blankDraft(), blankDraft()), true)
  assert.equal(sameDraft(blankDraft(), { ...blankDraft(), title: 'x' }), false)
  assert.deepEqual(trialExamples(Array.from({ length: 12 }, (_, i) => (i ? { n: i } : 'a'))).slice(0, 2), ['a', '{"n":1}'])
  assert.equal(trialExamples(Array.from({ length: 12 }, () => 'x')).length, 10)
})
