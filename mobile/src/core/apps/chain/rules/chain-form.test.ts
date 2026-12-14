// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain-form.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { hasToFill, type Block, type Brick, type Catalog, type Definition, type ParamSchema } from './chain.ts'
import {
  CHAIN_FORM_TEXTS, HOOK_VARS_MAX, blockPaths, blockVariables, changeParam, compatibleVars, fieldErrorText, fieldsOf, hookVariables, hookVarsError,
  isVariable, newBlock,
  paramsToSend, parseJson, ruleVariables, slotsOf, splitDuration, templatedOrigin, validateParams, varTypeLabel, type Variable,
} from './chain-form.ts'
import type { Translate } from '../../../socle/planning-actions.ts'

const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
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
  const account = fields().find(f => f.name === 'account') ?? assert.fail('account')
  assert.deepEqual(compatibleVars(account, vars).map(v => v.name), ['trigger.target.account'])
  const count = fields().find(f => f.name === 'count') ?? assert.fail('count')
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
  assert.deepEqual(fieldsOf(s, {}, {})[0].varTypes, [])
})

test('x-labels : texte des choix d’une énumération, filtrée ou en liste, repli sur la valeur', () => {
  const s: ParamSchema = {
    type: 'object',
    properties: {
      platform: { type: 'string', enum: ['instagram', 'threads'], 'x-kinds': { instagram: ['video', 'story'], threads: ['text'] } },
      kind: { type: 'string', enum: ['video', 'text', 'story'], title: 'Format', 'x-labels': ['vidéo', 'texte', 'story'] },
      days: { type: 'array', items: { type: 'string', enum: ['mon', 'tue'], 'x-labels': ['lundi', 'mardi'] } },
      op: { type: 'string', enum: ['=', '>='], 'x-labels': ['='] },
    },
  }
  const byName = (params: Record<string, unknown>) => Object.fromEntries(fieldsOf(s, params, {}).map(f => [f.name, f]))
  assert.equal(byName({}).kind.label, 'Format')
  assert.deepEqual(byName({ platform: 'instagram' }).kind.options, [{ value: 'video', label: 'vidéo' }, { value: 'story', label: 'story' }])
  assert.deepEqual(byName({}).days.options.map(o => o.label), ['lundi', 'mardi'])
  assert.deepEqual(byName({}).op.options.map(o => o.label), ['=', '>='])
})

test('x-fill : permis à l’enregistrement, obligatoire avant activation', () => {
  const params = { title: 'a', count: 1, accounts: { 'x-fill': true } }
  assert.equal(fields(params).find(f => f.name === 'accounts')?.toFill, true)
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

test('variables d’un bloc : sous-étapes d’une boucle ou d’un « si » avec les sorties de leur bloc', () => {
  const brick = (key: string, kind: Brick['kind'], outputs: Record<string, string>): Brick =>
    ({ key, kind, version: 1, provider: 'x', label: '', summary: '', params: { type: 'object' }, outputs })
  const catalog: Catalog = {
    bricks: [
      brick('a.b.c', 'trigger', { video: 'video' }), brick('d.e.f', 'action', { post: 'post' }),
      brick('chain.flow.for_each', 'action', { item: 'json', index: 'integer' }), brick('chain.flow.if', 'action', { result: 'bool' }),
    ],
    templates: [],
    choices: {},
  }
  const leaf = { key: 'd.e.f', version: 1, params: {} }
  const def: Definition = {
    trigger: { key: 'a.b.c', version: 1, params: {} },
    conditions: [],
    steps: [
      leaf,
      { key: 'chain.flow.for_each', version: 1, params: {}, steps: [{ ...leaf, then: [leaf] }] },
      { key: 'chain.flow.if', version: 1, params: {}, then: [leaf], else: [] },
    ],
  }
  const names = (path: (string | number)[]) => blockVariables(def, catalog, path).map(v => v.name)
  assert.deepEqual(names(['trigger']), [])
  assert.deepEqual(names(['conditions', 0, 'not']), ['trigger.video'])
  assert.deepEqual(names(['steps', 1]), ['trigger.video', 'steps.1.post'])
  assert.deepEqual(names(['steps', 1, 'steps', 0]), ['trigger.video', 'steps.1.post', 'steps.2.item', 'steps.2.index'])
  assert.deepEqual(names(['steps', 1, 'steps', 0, 'then', 0]), names(['steps', 1, 'steps', 0]))
  assert.deepEqual(names(['steps', 2, 'then', 0]), ['trigger.video', 'steps.1.post', 'steps.2.item', 'steps.2.index', 'steps.3.result'])
  assert.deepEqual(blockPaths(def).map(p => p.path.join('.')), [
    'trigger', 'steps.0', 'steps.1', 'steps.1.steps.0', 'steps.1.steps.0.then.0', 'steps.2', 'steps.2.then.0',
  ])
  assert.deepEqual(slotsOf(def.steps[2]), ['then', 'else'])
  assert.deepEqual(slotsOf({ key: 'chain.flow.for_each', version: 1, params: {} }), ['steps'])
  assert.deepEqual(slotsOf(leaf), [])
})

test('variables du webhook : déclarées par le déclencheur « webhook reçu », offertes aux conditions et aux étapes', () => {
  const catalog: Catalog = {
    bricks: [
      { key: 'chain.hook.received', kind: 'trigger', version: 1, provider: 'chain', label: '', summary: '', params: { type: 'object' }, outputs: { 'hook.id': 'integer' } },
      { key: 'd.e.f', kind: 'action', version: 1, provider: 'd', label: '', summary: '', params: { type: 'object' }, outputs: { post: 'post' } },
    ],
    templates: [],
    choices: {},
  }
  const trigger = {
    key: 'chain.hook.received', version: 1,
    params: { text_vars: ['titre', 'vues', 3], number_vars: ['vues'], url_vars: ['lien'] },
  }
  const def: Definition = { trigger, conditions: [], steps: [{ key: 'd.e.f', version: 1, params: {} }, { key: 'd.e.f', version: 1, params: {} }] }
  assert.deepEqual(hookVariables(trigger), [
    { name: 'hook.titre', type: 'text' }, { name: 'hook.vues', type: 'text' }, { name: 'hook.lien', type: 'url' },
  ])
  assert.deepEqual(hookVariables({ key: 'a.b.c', version: 1, params: { text_vars: ['titre'] } }), [])
  assert.deepEqual(hookVariables({ ...trigger, params: { text_vars: { 'x-fill': true } } }), [])
  assert.deepEqual(hookVariables(null), [])
  const names = (path: (string | number)[]) => blockVariables(def, catalog, path).map(v => v.name)
  assert.deepEqual(names(['trigger']), [])
  assert.deepEqual(names(['conditions', 0]), ['trigger.hook.id', 'hook.titre', 'hook.vues', 'hook.lien'])
  assert.deepEqual(names(['steps', 1]), ['trigger.hook.id', 'hook.titre', 'hook.vues', 'hook.lien', 'steps.1.post'])

  const vars = blockVariables({ ...def, trigger: { ...trigger, params: { text_vars: ['titre'], number_vars: ['vues'], url_vars: ['lien'] } } }, catalog, ['steps', 0])
  const check = (params: Record<string, unknown>) => validateParams(SCHEMA, { title: 'a', count: 1, ...params }, { choices: CHOICES, vars })
    .map(e => `${e.name}:${e.code}${e.params?.name ? `:${e.params.name}` : ''}`)
  assert.deepEqual(check({ tags: ['{{hook.titre}} : {{hook.lien}}', '{{ hook.vues }}'], ratio: '{{hook.vues}}' }), [])
  assert.deepEqual(check({ tags: ['{{hook.autre}}'] }), ['tags:unknown_variable:hook.autre'])
  assert.deepEqual(check({ account: '{{hook.vues}}' }), ['account:variable_type:hook.vues'])
  assert.deepEqual(check({ count: '{{hook.titre}}' }), ['count:variable_type:hook.titre'])
  assert.deepEqual(check({ title: '{{hook.lien}}', tags: ['voir {{hook.lien}}'] }), [])
  assert.deepEqual(check({ ratio: '{{hook.lien}}' }), ['ratio:variable_type:hook.lien'])
  assert.deepEqual(check({ count: '{{hook.lien}}' }), ['count:variable_type:hook.lien'])
  assert.deepEqual(hookVariables({ key: 'chain.hook.received', version: 1 } as Block), [])
  assert.deepEqual(hookVariables({ key: 'chain.hook.received', version: 1, params: {} }), [])
})

test('variables du webhook : noms, doublons et nombre contrôlés comme l’API, erreur sur la liste fautive', () => {
  assert.equal(hookVarsError({}), null)
  assert.equal(hookVarsError({ text_vars: ['titre', 'nb_2'], number_vars: ['vues'], url_vars: { 'x-fill': true } }), null)
  assert.deepEqual(hookVarsError({ text_vars: ['Titre'] }), { name: 'text_vars', code: 'hook_var_name' })
  assert.deepEqual(hookVarsError({ number_vars: ['2vues'] }), { name: 'number_vars', code: 'hook_var_name' })
  assert.deepEqual(hookVarsError({ url_vars: [3] }), { name: 'url_vars', code: 'hook_var_name' })
  assert.deepEqual(hookVarsError({ text_vars: ['a'.repeat(41)] }), { name: 'text_vars', code: 'hook_var_name' })
  assert.deepEqual(hookVarsError({ text_vars: ['vues'], number_vars: ['vues'] }),
    { name: 'number_vars', code: 'hook_var_duplicate', params: { name: 'vues' } })
  assert.deepEqual(hookVarsError({ url_vars: ['lien', 'lien'] }), { name: 'url_vars', code: 'hook_var_duplicate', params: { name: 'lien' } })
  const names = (n: number, p: string) => Array.from({ length: n }, (_, i) => `${p}${i}`)
  assert.equal(hookVarsError({ text_vars: names(15, 't'), url_vars: names(5, 'u') }), null)
  assert.deepEqual(hookVarsError({ text_vars: names(15, 't'), url_vars: names(6, 'u') }),
    { name: 'url_vars', code: 'hook_vars_max', params: { max: HOOK_VARS_MAX } })

  const schema: ParamSchema = {
    type: 'object',
    properties: { text_vars: { type: 'array', items: { type: 'string', maxLength: 40 } }, number_vars: { type: 'array', items: { type: 'string', maxLength: 40 } } },
  }
  const validate = (params: Record<string, unknown>, key = 'chain.hook.received') =>
    validateParams(schema, params, { choices: {}, vars: [], key }).map(e => `${e.name}:${e.code}`)
  assert.deepEqual(validate({ text_vars: ['vues'], number_vars: ['vues'] }), ['number_vars:hook_var_duplicate'])
  assert.deepEqual(validate({ text_vars: ['vues'], number_vars: ['vues'] }, 'a.b.c'), [])
  assert.deepEqual(validate({ text_vars: ['a'.repeat(41)] }), ['text_vars:max_length'])
  assert.equal(fieldErrorText({ name: 'number_vars', code: 'hook_var_duplicate', params: { name: 'vues' } }, t), 'Variable déjà déclarée : vues.')
})

test('secret du tiroir : aucune variable proposée ni acceptée, comme l’API', () => {
  const schema: ParamSchema = { type: 'object', properties: { sign_secret: { type: 'string', 'x-source': 'chain.secrets' } } }
  const [field] = fieldsOf(schema, {}, { 'chain.secrets': [{ value: 'cle', label: 'cle' }] })
  const vars: Variable[] = [{ name: 'hook.titre', type: 'text' }, { name: 'trigger.n', type: 'integer' }]
  assert.deepEqual([field.kind, field.varTypes, compatibleVars(field, vars)], ['choice', [], []])
  const check = (v: unknown) => validateParams(schema, { sign_secret: v }, { choices: {}, vars }).map(e => `${e.name}:${e.code}`)
  assert.deepEqual(check('{{hook.titre}}'), ['sign_secret:variable_type'])
  assert.deepEqual(check('cle'), [])
})

test('adresse de « appeler une URL » : hôte, schéma ou port en variable refusés comme l’API', () => {
  for (const url of ['{{hook.url}}', 'https://{{hook.host}}/x', 'https://a.example{{hook.p}}/x', 'https://a.example:{{hook.p}}/x',
    'http://a.example/{{hook.id}}', ' {{hook.url}}/x', 'https://u@{{hook.host}}']) {
    assert.equal(templatedOrigin(url), true, url)
  }
  for (const url of ['https://a.example/{{hook.id}}', 'HTTPS://a.example?q={{hook.id}}', '  https://a.example#{{hook.id}}',
    'https://a.example:443/{{hook.id}}', 'http://a.example/x', 'https://{{ pas une variable', 3, undefined]) {
    assert.equal(templatedOrigin(url), false, String(url))
  }

  const schema: ParamSchema = { type: 'object', required: ['url'], properties: { url: { type: 'string', maxLength: 2000 } } }
  const vars: Variable[] = [{ name: 'hook.url', type: 'url' }, { name: 'hook.id', type: 'text' }]
  const check = (url: unknown, key = 'webhook.url.call') =>
    validateParams(schema, { url }, { choices: {}, vars, key }).map(e => `${e.name}:${e.code}`)
  assert.deepEqual(check('{{hook.url}}'), ['url:type'])
  assert.deepEqual(check('https://{{hook.url}}'), ['url:type'])
  assert.deepEqual(check('https://a.example/{{hook.id}}'), [])
  assert.deepEqual(check('{{hook.url}}', 'a.b.c'), [])
  assert.deepEqual(check('https://a.example/{{nope}}'), ['url:unknown_variable'])

  const [field] = fieldsOf(schema, {}, {})
  const offered = (value: unknown, key = 'webhook.url.call') => compatibleVars(field, vars, { key, value }).map(v => v.name)
  assert.deepEqual(offered(undefined), [])
  assert.deepEqual(offered(''), [])
  assert.deepEqual(offered('https://a.example'), [])
  assert.deepEqual(offered('https://a.example/'), ['hook.url', 'hook.id'])
  assert.deepEqual(offered('', 'a.b.c'), ['hook.url', 'hook.id'])
  assert.deepEqual(compatibleVars(field, vars).map(v => v.name), ['hook.url', 'hook.id'])
})

test('champ objet : textes contrôlés à toute profondeur, variables connues de tout type, comme l’API', () => {
  const vars: Variable[] = [{ name: 'trigger.video', type: 'video' }, { name: 'steps.1.n', type: 'integer' }]
  const base = { title: 'a', count: 1 }
  assert.deepEqual(errors({ ...base, extra: { a: 'vu {{trigger.video}}', b: [{ c: '{{steps.1.n}}' }, 2, null] } }, vars), [])
  assert.deepEqual(errors({ ...base, extra: { a: 'ok', b: [{ c: 'x {{ inconnue }}' }] } }, vars), ['extra:unknown_variable'])
  assert.deepEqual(validateParams(SCHEMA, { ...base, extra: { a: '{{z}}' } }, { choices: CHOICES, vars })[0],
    { name: 'extra', code: 'unknown_variable', params: { name: 'z' } })
  assert.deepEqual(errors({ ...base, extra: 'texte' }, vars), ['extra:type'])
  assert.deepEqual(errors({ ...base, extra: [1] }, vars), ['extra:type'])
  assert.deepEqual(errors({ ...base, extra: '{{trigger.video}}' }, vars), [])
  assert.deepEqual(errors({ ...base, extra: 'a {{trigger.video}}' }, vars), ['extra:type'])
})

test('variable : valeur entière reconnue, type lisible', () => {
  assert.deepEqual([isVariable('{{ trigger.video }}'), isVariable('vu {{trigger.video}}'), isVariable(3)], [true, false, false])
  assert.equal(varTypeLabel({ name: 'steps.1.post', type: 'post' }, t), 'publication')
  assert.equal(varTypeLabel({ name: 'x', type: 'inconnu' }, t), 'données')
})

test('durée découpée et textes à traduire', () => {
  assert.deepEqual(splitDuration(7200), { n: 2, unit: 3600 })
  assert.deepEqual(splitDuration(90 * 60), { n: 90, unit: 60 })
  assert.deepEqual(splitDuration(0), { n: 0, unit: 60 })
  assert.equal(new Set(CHAIN_FORM_TEXTS).size, CHAIN_FORM_TEXTS.length)
})

const PUBLISH: ParamSchema = {
  type: 'object',
  properties: {
    platform: { type: 'string', enum: ['instagram', 'tiktok'], 'x-kinds': { instagram: ['video', 'story'], tiktok: ['video'] } },
    kind: { type: 'string', enum: ['video', 'story'] },
    account: { type: 'string', 'x-source': 'accounts', 'x-filter': 'platform' },
    tiktok_mode: { type: 'string', enum: ['draft'], default: 'draft', 'x-show-if': { platform: 'tiktok' } },
    tiktok_caption: { type: 'string', 'x-show-if': { tiktok_mode: 'draft' } },
    instagram_share_to_feed: { type: 'boolean', default: true, 'x-show-if': { platform: 'instagram', kind: 'video' } },
    post: { type: 'integer', 'x-var': 'post' },
  },
}
const PUBLISH_CHOICES: Catalog['choices'] = {
  accounts: [
    { value: 'instagram:3', label: '@kiwi.signal' }, { value: 'tiktok:4', label: '@kiwi' }, { value: 'instagram:5', label: '@ghosthands.music' },
  ],
}
const publishField = (name: string, params: Record<string, unknown> = {}) =>
  fieldsOf(PUBLISH, params, PUBLISH_CHOICES).find(f => f.name === name) ?? assert.fail(name)
const publishErrors = (params: Record<string, unknown>, vars: Variable[]) =>
  validateParams(PUBLISH, params, { choices: PUBLISH_CHOICES, vars }).map(e => `${e.name}:${e.code}`)

test('pilotes (kind, x-kinds, visés par x-show-if) : aucune variable proposée ni acceptée', () => {
  const vars: Variable[] = [
    { name: 'trigger.platform', type: 'platform' }, { name: 'trigger.title', type: 'text' }, { name: 'trigger.account', type: 'account' },
  ]
  const base = { platform: 'tiktok', kind: 'video', tiktok_mode: 'draft' }
  for (const name of ['platform', 'kind', 'tiktok_mode']) {
    assert.deepEqual(compatibleVars(publishField(name, base), vars), [], name)
  }
  assert.deepEqual(compatibleVars(publishField('instagram_share_to_feed', { platform: 'instagram', kind: 'video' }), vars), [])
  assert.deepEqual(compatibleVars(publishField('account', base), vars).map(v => v.name), ['trigger.account'])
  assert.deepEqual(publishErrors({ ...base, platform: '{{trigger.platform}}' }, vars), ['platform:variable_type'])
  assert.deepEqual(publishErrors({ ...base, kind: '{{trigger.title}}' }, vars), ['kind:variable_type'])
  assert.deepEqual(publishErrors({ ...base, tiktok_mode: '{{ trigger.title }}' }, vars), ['tiktok_mode:variable_type'])
  assert.deepEqual(publishErrors({ ...base, kind: '{{inconnue}}' }, vars), ['kind:unknown_variable'])
  assert.deepEqual(publishErrors({ ...base, tiktok_caption: '{{trigger.title}}' }, vars), [])
  assert.deepEqual(publishErrors(base, vars), [])
})

test('x-filter : seuls les comptes de la plateforme choisie sont proposés et acceptés', () => {
  const values = (params: Record<string, unknown>) => publishField('account', params).options.map(o => o.value)
  assert.deepEqual(values({ platform: 'instagram' }), ['instagram:3', 'instagram:5'])
  assert.deepEqual(values({ platform: 'tiktok' }), ['tiktok:4'])
  assert.deepEqual(values({}), ['instagram:3', 'tiktok:4', 'instagram:5'])
  assert.deepEqual(publishErrors({ platform: 'tiktok', account: 'instagram:3', tiktok_mode: 'draft' }, []), ['account:enum'])
})

test('pilote : une énumération à une seule valeur n’accepte aucune variable', () => {
  const s: ParamSchema = { type: 'object', properties: { mode: { type: 'string', enum: ['draft'] }, note: { type: 'string' } } }
  const vars: Variable[] = [{ name: 'trigger.title', type: 'text' }]
  assert.deepEqual(fieldsOf(s, {}, {}).map(f => [f.name, compatibleVars(f, vars).length]), [['mode', 0], ['note', 1]])
  assert.deepEqual(validateParams(s, { mode: '{{trigger.title}}' }, { choices: {}, vars }).map(e => e.code), ['variable_type'])
})

test('changeParam : Instagram → TikTok → Instagram remet le défaut des champs redevenus visibles', () => {
  let p: Record<string, unknown> = { platform: 'instagram', kind: 'video', instagram_share_to_feed: true }
  p = paramsToSend(PUBLISH, changeParam(PUBLISH, p, 'platform', 'tiktok'))
  assert.deepEqual(p, { platform: 'tiktok', kind: 'video', tiktok_mode: 'draft' })
  p = changeParam(PUBLISH, p, 'platform', 'instagram')
  assert.equal(p.instagram_share_to_feed, true)
  assert.deepEqual(changeParam(PUBLISH, { platform: 'tiktok', kind: 'video', tiktok_mode: 'draft', instagram_share_to_feed: false }, 'platform', 'instagram'),
    { platform: 'instagram', kind: 'video', tiktok_mode: 'draft', instagram_share_to_feed: false })
  assert.deepEqual(changeParam(PUBLISH, { platform: 'tiktok', kind: 'video', tiktok_mode: 'draft' }, 'kind', undefined),
    { platform: 'tiktok', tiktok_mode: 'draft' })
})

test('changeParam : un défaut remis fait apparaître le champ suivant, qui reprend le sien', () => {
  const s: ParamSchema = {
    type: 'object',
    properties: {
      on: { type: 'boolean' },
      mode: { type: 'string', enum: ['a', 'b'], default: 'a', 'x-show-if': { on: true } },
      note: { type: 'string', default: 'n', 'x-show-if': { mode: 'a' } },
    },
  }
  assert.deepEqual(changeParam(s, {}, 'on', true), { on: true, mode: 'a', note: 'n' })
})

test('x-var : un champ entier accepte une variable du type marqué ou un entier saisi', () => {
  const vars: Variable[] = [
    { name: 'steps.1.post.id', type: 'post' }, { name: 'steps.1.target.id', type: 'target' }, { name: 'trigger.n', type: 'integer' },
  ]
  const base = { platform: 'tiktok', kind: 'video', tiktok_mode: 'draft' }
  assert.deepEqual(publishField('post', base).varTypes, ['post'])
  assert.deepEqual(compatibleVars(publishField('post', base), vars).map(v => v.name), ['steps.1.post.id'])
  assert.deepEqual(publishErrors({ ...base, post: '{{steps.1.post.id}}' }, vars), [])
  assert.deepEqual(publishErrors({ ...base, post: 42 }, vars), [])
  assert.deepEqual(publishErrors({ ...base, post: '{{steps.1.target.id}}' }, vars), ['post:variable_type'])
  assert.deepEqual(publishErrors({ ...base, post: '{{trigger.n}}' }, vars), ['post:variable_type'])
})

test('x-filter : une plateforme sans compte ne laisse passer aucun compte d’une autre plateforme', () => {
  const choices: Catalog['choices'] = { accounts: [{ value: 'instagram:3', label: '@kiwi.signal' }] }
  const errors = (params: Record<string, unknown>) =>
    validateParams(PUBLISH, params, { choices, vars: [] }).map(e => `${e.name}:${e.code}`)
  assert.deepEqual(errors({ platform: 'tiktok', kind: 'video', tiktok_mode: 'draft', account: 'instagram:3' }), ['account:enum'])
  assert.deepEqual(errors({ platform: 'instagram', kind: 'video', account: 'instagram:3' }), [])
  assert.deepEqual(validateParams(PUBLISH, { platform: 'tiktok', account: 'instagram:3', tiktok_mode: 'draft' },
    { choices: {}, vars: [] }), [])
})

test('changeParam : la plateforme qui change retire les comptes et la nature qu’elle ne permet plus', () => {
  const s: ParamSchema = {
    type: 'object',
    properties: {
      ...PUBLISH.properties,
      accounts: { type: 'array', items: { type: 'string', 'x-source': 'accounts', 'x-filter': 'platform' } },
    },
  }
  const from = { platform: 'instagram', kind: 'video', account: 'instagram:3', accounts: ['instagram:3', 'tiktok:4'] }
  const p = changeParam(s, from, 'platform', 'tiktok')
  assert.equal('account' in p, false)
  assert.deepEqual(p.accounts, ['tiktok:4'])
  assert.deepEqual(Object.keys(p), ['platform', 'kind', 'accounts', 'tiktok_mode'])
  const kept = changeParam(s, { ...from, account: '{{trigger.account}}', accounts: { 'x-fill': true } }, 'platform', 'tiktok')
  assert.equal(kept.account, '{{trigger.account}}')
  assert.deepEqual(kept.accounts, { 'x-fill': true })
  assert.deepEqual(changeParam(s, from, 'platform', '{{trigger.platform}}').account, 'instagram:3')
  assert.equal('kind' in changeParam(s, { platform: 'instagram', kind: 'story' }, 'platform', 'tiktok'), false)
  assert.equal(changeParam(s, { platform: 'instagram', kind: 'video' }, 'platform', 'tiktok').kind, 'video')
  assert.equal(changeParam(s, { platform: 'instagram', kind: '{{trigger.kind}}' }, 'platform', 'tiktok').kind, '{{trigger.kind}}')
})

test('changeParam : un x-show-if cyclique se termine et ne remet aucun défaut', () => {
  const s: ParamSchema = {
    type: 'object',
    properties: {
      a: { type: 'string', default: 'x', 'x-show-if': { b: 'y' } },
      b: { type: 'string', default: 'y', 'x-show-if': { a: 'x' } },
      on: { type: 'boolean' },
    },
  }
  assert.deepEqual(changeParam(s, {}, 'on', true), { on: true })
})

test('x-kinds vide : le champ n’est pas un pilote', () => {
  const s: ParamSchema = { type: 'object', properties: { platform: { type: 'string', 'x-kinds': {} } } }
  assert.deepEqual(fieldsOf(s, {}, {})[0].varTypes, ['text', 'number', 'integer', 'bool', 'datetime', 'duration', 'url', 'platform'])
})

const COMMENTS: ParamSchema = { type: 'object', properties: {
  platforms: { type: 'array', items: { type: 'string', enum: ['instagram', 'youtube'] } },
  accounts: { type: 'array', items: { type: 'string', 'x-source': 'accounts', 'x-filter': 'platforms' } },
} }
const COMMENTS_CHOICES: Catalog['choices'] = { accounts: [{ value: 'instagram:3', label: 'a' }, { value: 'tiktok:4', label: 'b' }, { value: 'youtube:6', label: 'c' }] }
const accountsOf = (schema: ParamSchema, params: Record<string, unknown>) => fieldsOf(schema, params, COMMENTS_CHOICES)[1].options.map(o => o.value)

test('x-filter sur une liste de plateformes : comptes des plateformes cochées, sinon de l’énumération du voisin', () => {
  assert.deepEqual(accountsOf(COMMENTS, { platforms: ['youtube'] }), ['youtube:6'])
  assert.deepEqual(accountsOf(COMMENTS, { platforms: ['instagram', '{{trigger.platform}}'] }), ['instagram:3', 'tiktok:4', 'youtube:6'])
  assert.deepEqual(validateParams(COMMENTS, { platforms: ['youtube'], accounts: ['instagram:3'] }, { choices: COMMENTS_CHOICES, vars: [] })
    .map(e => `${e.name}:${e.code}`), ['accounts:enum'])
  for (const params of [{}, { platforms: [] }]) assert.deepEqual(accountsOf(COMMENTS, params), ['instagram:3', 'youtube:6'])
  const free: ParamSchema = { type: 'object', properties: { ...COMMENTS.properties, platforms: { type: 'array', items: { type: 'string' } } } }
  assert.deepEqual(accountsOf(free, {}), ['instagram:3', 'tiktok:4', 'youtube:6'])
  const one: ParamSchema = { type: 'object', properties: { platform: { type: 'string', enum: ['tiktok'] }, account: { type: 'string', 'x-source': 'accounts', 'x-filter': 'platform' } } }
  assert.deepEqual(accountsOf(one, {}), ['tiktok:4'])
})

test('changeParam : une plateforme retirée de la liste retire ses comptes, une variable ou une valeur à compléter reste', () => {
  const from = { platforms: ['instagram', 'youtube'], accounts: ['instagram:3', 'youtube:6', '{{trigger.account}}'] }
  assert.deepEqual(changeParam(COMMENTS, from, 'platforms', ['youtube']).accounts, ['youtube:6', '{{trigger.account}}'])
  assert.deepEqual(changeParam(COMMENTS, from, 'platforms', ['instagram', '{{trigger.platform}}']).accounts, from.accounts)
  assert.deepEqual(changeParam(COMMENTS, { ...from, accounts: ['tiktok:4', 'youtube:6'] }, 'platforms', []).accounts, ['youtube:6'])
  assert.deepEqual(changeParam(COMMENTS, { ...from, accounts: { 'x-fill': true } }, 'platforms', ['youtube']).accounts, { 'x-fill': true })
})
