// FICHIER COPIÉ depuis shared/cm-core/chain-form.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Brick, Catalog, Definition, ParamSchema } from './chain.ts'
import {
  CHAIN_FORM_TEXTS, compatibleVars, fieldErrorText, fieldsOf, hasToFill, newBlock, paramsToSend, parseJson, ruleVariables,
  splitDuration, validateParams, type Variable,
} from './chain-form.ts'
import type { Translate } from './planning-actions.ts'

const t: Translate = (k, p = {}) => k.replace(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const CHOICES: Catalog['choices'] = { accounts: [{ value: 12, label: '@ghosthands.music' }, { value: 13, label: '@kiwi' }] }

const SCHEMA: ParamSchema = {
  type: 'object',
  required: ['title', 'count'],
  properties: {
    title: { type: 'string', maxLength: 5, title: 'Titre' },
    ratio: { type: 'number', minimum: 0, maximum: 1 },
    count: { type: 'integer', minimum: 1, default: 2 },
    on: { type: 'boolean', default: true },
    mode: { type: 'string', enum: ['a', 'b'] },
    tags: { type: 'array', items: { type: 'string' } },
    account: { type: 'integer', 'x-source': 'accounts' },
    accounts: { type: 'array', items: { type: 'integer' }, 'x-source': 'accounts' },
    at: { type: 'string', format: 'date-time' },
    delay: { type: 'integer', format: 'duration', maximum: 86400 },
    extra: { type: 'object', properties: { a: { type: 'string' } } },
    weird: { type: 'tuple' },
  },
}
const fields = (params: Record<string, unknown> = {}) => fieldsOf(SCHEMA, params, CHOICES)
const errors = (params: Record<string, unknown>, vars: Variable[] = [], activating = false) =>
  validateParams(SCHEMA, params, { choices: CHOICES, vars, activating }).map(e => `${e.name}:${e.code}`)

test('chaque mot-clé du sous-ensemble devient un champ', () => {
  const byName = Object.fromEntries(fields().map(f => [f.name, f]))
  assert.deepEqual(Object.values(byName).map(f => [f.name, f.kind, f.multiple]), [
    ['title', 'text', false], ['ratio', 'number', false], ['count', 'integer', false], ['on', 'boolean', false],
    ['mode', 'enum', false], ['tags', 'list', true], ['account', 'choice', false], ['accounts', 'choice', true],
    ['at', 'date', false], ['delay', 'duration', false], ['extra', 'json', false], ['weird', 'json', false],
  ])
  assert.equal(byName.title.label, 'Titre')
  assert.equal(byName.ratio.label, 'ratio')
  assert.deepEqual([byName.title.required, byName.ratio.required], [true, false])
  assert.deepEqual(byName.mode.options.map(o => o.value), ['a', 'b'])
  assert.deepEqual(byName.accounts.options, CHOICES.accounts)
  assert.equal(byName.tags.itemKind, 'text')
  assert.deepEqual(newBlock({ key: 'x.y.z', version: 3, params: SCHEMA } as Brick), { key: 'x.y.z', version: 3, params: { count: 2, on: true } })
})

test('validation : type, enum, bornes, longueur, obligatoire, choix, date, durée, liste', () => {
  assert.deepEqual(errors({ title: 'abc', count: 2 }), [])
  assert.deepEqual(errors({}), ['title:required', 'count:required'])
  assert.deepEqual(errors({ title: 'abcdef', count: 0, ratio: 2, on: 'oui', mode: 'c' }),
    ['title:max_length', 'ratio:maximum', 'count:minimum', 'on:type', 'mode:enum'])
  assert.deepEqual(errors({ title: 'a', count: 1.5, tags: ['x', 3], account: 99, accounts: [12, 13] }),
    ['count:type', 'tags:type', 'account:enum'])
  assert.deepEqual(errors({ title: 'a', count: 1, at: 'demain', delay: -60 }), ['at:type', 'delay:type'])
  assert.deepEqual(errors({ title: 'a', count: 1, at: '2026-12-05T10:00:00Z', delay: 172800 }), ['delay:maximum'])
  assert.deepEqual(errors({ title: 'a', count: 1, extra: { a: 1 }, weird: [1, 2] }), [])
  assert.equal(fieldErrorText({ name: 'count', code: 'minimum', params: { min: 1 } }, t), 'Au moins 1.')
})

test('type inconnu : champ JSON, texte relu', () => {
  assert.equal(fieldsOf({ type: 'object', properties: { x: { type: 'array', items: { type: 'array' } } } }, {}, {})[0].kind, 'json')
  assert.equal(fieldsOf({ type: 'object', properties: { x: { type: 'string', format: 'email' } } }, {}, {})[0].kind, 'json')
  assert.deepEqual(parseJson('{"a": 1}'), { value: { a: 1 } })
  assert.deepEqual(parseJson('{a'), { error: 'json' })
})

test('variables : number refusé dans un champ account, inconnue refusée, texte libre', () => {
  const vars: Variable[] = [
    { name: 'trigger.video.views', type: 'number' }, { name: 'trigger.target.account', type: 'account' },
    { name: 'trigger.post.title', type: 'text' }, { name: 'trigger.post.id', type: 'post' },
  ]
  const base = { title: 'a', count: 1 }
  assert.deepEqual(errors({ ...base, account: '{{trigger.video.views}}' }, vars), ['account:variable_type'])
  assert.deepEqual(errors({ ...base, account: '{{ trigger.target.account }}' }, vars), [])
  assert.deepEqual(errors({ ...base, accounts: '{{trigger.target.account}}' }, vars), [])
  assert.deepEqual(errors({ ...base, account: '{{trigger.nope}}' }, vars), ['account:unknown_variable'])
  assert.deepEqual(errors({ ...base, title: 'Vu {{trigger.video.views}} fois' }, vars), [])
  assert.deepEqual(errors({ ...base, title: '{{trigger.post.id}} !' }, vars), ['title:variable_type'])
  assert.deepEqual(errors({ ...base, count: '{{trigger.video.views}}0' }, vars), ['count:type'])
  const account = fields().find(f => f.name === 'account')!
  assert.deepEqual(compatibleVars(account, vars).map(v => v.name), ['trigger.target.account'])
  const count = fields().find(f => f.name === 'count')!
  assert.deepEqual(compatibleVars(count, [...vars, { name: 'x', type: 'integer' }]).map(v => v.name), ['x'])
})

test('x-show-if : champ caché ni validé ni envoyé, en cascade', () => {
  const s: ParamSchema = {
    type: 'object',
    required: ['minutes'],
    properties: {
      when: { type: 'string', enum: ['next_free', 'delay'] },
      minutes: { type: 'integer', 'x-show-if': { when: 'delay' } },
      note: { type: 'string', 'x-show-if': { minutes: [30, 60] } },
    },
  }
  const opts = { choices: {}, vars: [] }
  assert.deepEqual(fieldsOf(s, { when: 'next_free' }, {}).map(f => f.name), ['when'])
  assert.deepEqual(validateParams(s, { when: 'next_free' }, opts), [])
  assert.deepEqual(validateParams(s, { when: 'delay' }, opts).map(e => e.code), ['required'])
  assert.deepEqual(fieldsOf(s, { when: 'delay', minutes: 30 }, {}).map(f => f.name), ['when', 'minutes', 'note'])
  assert.deepEqual(paramsToSend(s, { when: 'next_free', minutes: 30, note: 'x', other: 1 }), { when: 'next_free' })
})

test('x-kinds : les natures suivent la plateforme choisie', () => {
  const s: ParamSchema = {
    type: 'object',
    properties: {
      platform: { type: 'string', enum: ['instagram', 'threads'], 'x-kinds': { instagram: ['video', 'story'], threads: ['text'] } },
      kind: { type: 'string', enum: ['video', 'text', 'story'] },
    },
  }
  const kind = (platform?: string) => fieldsOf(s, { platform }, {})[1].options.map(o => o.value)
  assert.deepEqual(kind('threads'), ['text'])
  assert.deepEqual(kind('instagram'), ['video', 'story'])
  assert.deepEqual(kind(), ['video', 'text', 'story'])
  assert.deepEqual(fieldsOf(s, {}, {})[0].options.map(o => o.label), ['Instagram', 'Threads'])
  assert.deepEqual(fieldsOf(s, {}, {})[0].varTypes, ['platform', 'text'])
})

test('x-fill : permis à l’enregistrement, obligatoire avant activation', () => {
  const params = { title: 'a', count: 1, accounts: { 'x-fill': true } }
  assert.equal(fields(params).find(f => f.name === 'accounts')!.toFill, true)
  assert.deepEqual(errors(params), [])
  assert.deepEqual(errors(params, [], true), ['accounts:to_fill'])
  const def: Definition = { trigger: { key: 'a.b.c', version: 1, params: {} }, conditions: [], steps: [{ key: 'd.e.f', version: 1, params: params }] }
  assert.equal(hasToFill(def), true)
  assert.equal(hasToFill({ ...def, steps: [] }), false)
})

test('variables offertes : déclencheur puis étapes précédentes, numérotées à partir de 1', () => {
  const catalog: Catalog = {
    bricks: [
      { key: 'a.b.c', kind: 'trigger', version: 1, provider: 'a', label: '', summary: '', params: { type: 'object' }, outputs: { 'video.views': 'number' } },
      { key: 'd.e.f', kind: 'action', version: 1, provider: 'd', label: '', summary: '', params: { type: 'object' }, outputs: { post_id: 'post' } },
    ],
    templates: [],
    choices: {},
  }
  const step = { key: 'd.e.f', version: 1, params: {} }
  const def: Definition = { trigger: { key: 'a.b.c', version: 1, params: {} }, conditions: [], steps: [step, step, step] }
  assert.deepEqual(ruleVariables(def, catalog, 2).map(v => v.name), ['trigger.video.views', 'steps.1.post_id', 'steps.2.post_id'])
})

test('durée découpée et textes à traduire', () => {
  assert.deepEqual(splitDuration(7200), { n: 2, unit: 3600 })
  assert.deepEqual(splitDuration(90 * 60), { n: 90, unit: 60 })
  assert.deepEqual(splitDuration(0), { n: 0, unit: 60 })
  assert.equal(new Set(CHAIN_FORM_TEXTS).size, CHAIN_FORM_TEXTS.length)
})
