import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'
import type { Brick, Catalog, Definition, Rule } from '../../../../core/apps/chain/rules/chain.ts'
import {
  CHAIN_FORM_TEXTS, blockPaths, blockVariables, compatibleVars, definitionToSend, fieldsOf, slotsOf, type Field,
} from '../../../../core/apps/chain/rules/chain-form.ts'
import { appendAt, blockFor, checkDraft, draftOk, getAt, locateApiError, moveAt, numberInput, pathKey, pickable, removeAt, ruleDraft, setParamAt, switchGroup, templateDraft, toggleNot, withVariable } from '../../../../core/apps/chain/rules/chain-editor.ts'
import { EDITOR_TEXTS, dateInput, dateText, listInput, ruleIdParam, toggleChoice } from './editor-logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../../../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const brick = (key: string, kind: Brick['kind'], properties: NonNullable<Brick['params']['properties']>,
  outputs: Record<string, string> = {}, extra: Partial<Brick> = {}): Brick =>
  ({ key, kind, version: 1, provider: key.split('.')[0], label: key, summary: key, params: { type: 'object', properties }, outputs, ...extra })

const CATALOG: Catalog = {
  bricks: [
    brick('content.video.age', 'trigger', {
      hours: { type: 'integer', minimum: 1, default: 48 },
      accounts: { type: 'array', items: { type: 'integer' }, 'x-source': 'accounts' },
    }, { 'video.views': 'number', 'post.id': 'post' }),
    brick('content.video.metric', 'condition', { min: { type: 'integer' } }),
    brick('content.post.add_platforms', 'action', {
      slot: { type: 'string', enum: ['next_free', 'delay'] },
      delay: { type: 'integer', format: 'duration', 'x-show-if': { slot: 'delay' } },
      extra: { type: 'tuple' },
    }, { 'target.id': 'target' }),
    brick('chain.flow.if', 'action', { min: { type: 'integer' } }, { result: 'bool' }),
    brick('chain.notify.me', 'action', { text: { type: 'string' } }),
  ],
  templates: [{
    key: 'content.catch_up', provider: 'content', jobs: [], title: 'Rattrapage', description: '', gain: '', missing: [],
    definition: {
      trigger: { key: 'content.video.age', version: 1, params: { hours: 48, accounts: { 'x-fill': true } } },
      conditions: [{ key: 'content.video.metric', version: 1, params: { min: 100 } }],
      steps: [{ key: 'content.post.add_platforms', version: 1, params: { slot: 'next_free' } }],
    },
  }],
  choices: { accounts: [{ value: 12, label: '@kiwi' }] },
}
const byKey = (k: string) => CATALOG.bricks.find(b => b.key === k) ?? assert.fail(k)

test('textes du formulaire commun et de l’éditeur : tous traduits en anglais', () => {
  assert.deepEqual([...CHAIN_FORM_TEXTS, ...EDITOR_TEXTS].filter(k => !keys.has(k)), [])
})

test('blocs imbriqués : ajout et retrait sous alors / sinon, chemins et déplacement', () => {
  const iff = blockFor(byKey('chain.flow.if'))
  assert.deepEqual(slotsOf(iff), ['then', 'else'])
  assert.deepEqual(slotsOf(blockFor(byKey('chain.notify.me'))), [])
  let def: Definition = { trigger: null, conditions: [], steps: [] }
  def = appendAt(def, ['steps'], blockFor(byKey('chain.notify.me')))
  def = appendAt(def, ['steps'], iff)
  def = appendAt(def, ['steps', 1, 'then'], blockFor(byKey('chain.notify.me')))
  def = appendAt(def, ['steps', 1, 'else'], blockFor(byKey('content.post.add_platforms')))
  def = appendAt(def, ['steps', 1, 'else'], blockFor(byKey('chain.notify.me')))
  assert.deepEqual(blockPaths(def).map(e => [pathKey(e.path), e.block.key]), [
    ['steps.0', 'chain.notify.me'], ['steps.1', 'chain.flow.if'], ['steps.1.then.0', 'chain.notify.me'],
    ['steps.1.else.0', 'content.post.add_platforms'], ['steps.1.else.1', 'chain.notify.me'],
  ])
  const before = def
  def = removeAt(def, ['steps', 1, 'else', 0])
  assert.deepEqual((getAt(def, ['steps', 1, 'else']) as { key: string }[]).map(b => b.key), ['chain.notify.me'])
  assert.equal((getAt(before, ['steps', 1, 'else']) as unknown[]).length, 2)
  def = moveAt(def, ['steps', 1], -1)
  assert.deepEqual(def.steps.map(b => b.key), ['chain.flow.if', 'chain.notify.me'])
  assert.equal(moveAt(def, ['steps', 0], -1), def)
  assert.deepEqual(removeAt(def, ['steps', 0]).steps.map(b => b.key), ['chain.notify.me'])
  assert.equal(removeAt({ ...def, trigger: blockFor(byKey('content.video.age')) }, ['trigger']).trigger, null)
})

test('conditions : groupe « au moins une », « non » posé puis retiré, retrait sous un « non »', () => {
  const metric = blockFor(byKey('content.video.metric'))
  let def: Definition = { trigger: null, conditions: [metric], steps: [] }
  def = appendAt(def, ['conditions'], { any: [] })
  def = appendAt(def, ['conditions', 1, 'any'], metric)
  def = switchGroup(def, ['conditions', 1])
  assert.deepEqual(def.conditions[1], { all: [metric] })
  def = toggleNot(def, ['conditions', 0])
  assert.deepEqual(def.conditions[0], { not: metric })
  assert.deepEqual(blockPaths(def).map(e => pathKey(e.path)), ['conditions.0.not', 'conditions.1.all.0'])
  assert.deepEqual(toggleNot(def, ['conditions', 0]).conditions[0], metric)
  assert.deepEqual(removeAt(def, ['conditions', 0, 'not']).conditions, [{ all: [metric] }])
})

test('modèle pré-rempli : champ à compléter (x-fill) permis tant que l’automatisation est inactive', () => {
  const draft = templateDraft(CATALOG, 'content.catch_up') ?? assert.fail('content.catch_up')
  assert.equal(draft.title, 'Rattrapage')
  assert.deepEqual(draft.definition.trigger?.params.accounts, { 'x-fill': true })
  assert.notEqual(draft.definition, CATALOG.templates[0].definition)
  assert.ok(draftOk(checkDraft(draft, CATALOG, false)))
  const active = checkDraft(draft, CATALOG, true)
  assert.deepEqual(active.fields, { trigger: [{ name: 'accounts', code: 'to_fill' }] })
  assert.equal(draftOk(active), false)
  assert.equal(templateDraft(CATALOG, 'inconnu'), null)
  assert.equal(checkDraft({ ...draft, title: '  ' }, CATALOG, false).title, true)
  const empty = checkDraft({ title: 'x', definition: { trigger: null, conditions: [], steps: [] } }, CATALOG, true)
  assert.deepEqual([empty.trigger, empty.steps], [true, true])
})

test('déclencheur « webhook reçu » : nom de variable invalide ou doublon signalé au champ de sa liste', () => {
  const names = { type: 'array', items: { type: 'string', maxLength: 40 } } as const
  const hook = brick('chain.hook.received', 'trigger', { text_vars: names, number_vars: names, url_vars: names })
  const catalog: Catalog = { ...CATALOG, bricks: [...CATALOG.bricks, hook] }
  const draft = (params: Record<string, unknown>) => ({
    title: 'x',
    definition: { trigger: { key: 'chain.hook.received', version: 1, params }, conditions: [], steps: [] } as Definition,
  })
  assert.deepEqual(checkDraft(draft({ text_vars: ['Titre'] }), catalog, false).fields,
    { trigger: [{ name: 'text_vars', code: 'hook_var_name' }] })
  assert.deepEqual(checkDraft(draft({ text_vars: ['vues'], number_vars: ['vues'] }), catalog, false).fields,
    { trigger: [{ name: 'number_vars', code: 'hook_var_duplicate', params: { name: 'vues' } }] })
  assert.ok(draftOk(checkDraft(draft({ text_vars: ['titre'], url_vars: ['lien'] }), catalog, false)))
})

test('brique absente du catalogue (coupée comprise) : jamais proposée, les autres par nom ; signalée dans le brouillon', () => {
  assert.deepEqual(pickable(CATALOG, 'action').map(b => b.key), ['chain.flow.if', 'chain.notify.me', 'content.post.add_platforms'])
  assert.deepEqual(pickable(CATALOG, 'trigger').map(b => b.key), ['content.video.age'])
  const def: Definition = { trigger: null, conditions: [], steps: [{ key: 'content.post.cut', version: 1, params: {} }] }
  assert.deepEqual(checkDraft({ title: 'x', definition: def }, CATALOG, false).missing, ['content.post.cut'])
})

test('type inconnu → champ JSON, gardé à l’envoi', () => {
  const extra = fieldsOf(byKey('content.post.add_platforms').params, {}, CATALOG.choices).find(f => f.name === 'extra') ?? assert.fail('extra')
  assert.equal(extra.kind, 'json')
  const def: Definition = { trigger: null, conditions: [], steps: [{ key: 'content.post.add_platforms', version: 1, params: { slot: 'next_free', extra: [1, 'a'] } }] }
  assert.deepEqual(definitionToSend(def, CATALOG).steps[0].params, { slot: 'next_free', extra: [1, 'a'] })
})

test('définition envoyée = schéma : paramètres inconnus et masqués retirés, sous-listes et groupes gardés', () => {
  const def: Definition = {
    schema_version: 1,
    trigger: { key: 'content.video.age', version: 1, params: { hours: 48, old: 1 } },
    conditions: [{ not: { key: 'content.video.metric', version: 1, params: { min: 3, x: 1 } } }],
    steps: [{
      key: 'chain.flow.if', version: 1, params: { min: 1 },
      then: [{ key: 'content.post.add_platforms', version: 1, params: { slot: 'next_free', delay: 3600 } }], else: [],
    }],
  }
  assert.deepEqual(definitionToSend(def, CATALOG), {
    trigger: { key: 'content.video.age', version: 1, params: { hours: 48 } },
    conditions: [{ not: { key: 'content.video.metric', version: 1, params: { min: 3 } } }],
    steps: [{
      key: 'chain.flow.if', version: 1, params: { min: 1 },
      then: [{ key: 'content.post.add_platforms', version: 1, params: { slot: 'next_free' } }], else: [],
    }],
  })
})

test('variables offertes : rien au déclencheur, celles d’avant l’étape, et celles du bloc parent à une sous-étape', () => {
  const def: Definition = {
    trigger: blockFor(byKey('content.video.age')),
    conditions: [],
    steps: [blockFor(byKey('content.post.add_platforms')), { ...blockFor(byKey('chain.flow.if')), then: [blockFor(byKey('chain.notify.me'))] }],
  }
  assert.deepEqual(blockVariables(def, CATALOG, ['trigger']), [])
  assert.deepEqual(blockVariables(def, CATALOG, ['conditions', 0]).map(v => v.name), ['trigger.video.views', 'trigger.post.id'])
  assert.deepEqual(blockVariables(def, CATALOG, ['steps', 0]).map(v => v.name), ['trigger.video.views', 'trigger.post.id'])
  assert.deepEqual(blockVariables(def, CATALOG, ['steps', 1, 'then', 0]).map(v => v.name),
    ['trigger.video.views', 'trigger.post.id', 'steps.1.target.id', 'steps.2.result'])
  const withResult = { ...def, steps: [def.steps[0], { ...def.steps[1], then: [{ ...blockFor(byKey('chain.notify.me')), params: { text: '{{steps.2.result}}' } }] }] }
  assert.ok(draftOk(checkDraft({ title: 'x', definition: withResult }, CATALOG, false)))
})

test('erreur 422 : chemin de l’API → bloc et champ de l’éditeur', () => {
  assert.deepEqual(locateApiError('steps.1.then.0.params.text'), { block: 'steps.0.then.0', field: 'text' })
  assert.deepEqual(locateApiError('conditions.0.any.1.params.min'), { block: 'conditions.0.any.1', field: 'min' })
  assert.deepEqual(locateApiError('trigger'), { block: 'trigger', field: null })
  assert.deepEqual(locateApiError('title'), { block: 'title', field: null })
  assert.equal(locateApiError(undefined), null)
})

test('saisies : nombres, listes, choix, variables, dates, id', () => {
  assert.deepEqual([numberInput(''), numberInput(' 12 '), numberInput('1,5'), numberInput('{{trigger.video.views}}'), numberInput('abc')],
    [undefined, 12, 1.5, '{{trigger.video.views}}', 'abc'])
  assert.deepEqual(listInput('a\n\n b ', 'text'), ['a', 'b'])
  assert.deepEqual(listInput('1\n2', 'integer'), [1, 2])
  assert.equal(listInput('  ', 'text'), undefined)
  assert.deepEqual(toggleChoice([12], 13, true), [12, 13])
  assert.deepEqual(toggleChoice([12, 13], 12, true), [13])
  assert.equal(toggleChoice('a', 'a', false), undefined)
  const text = { kind: 'text' } as Field
  assert.equal(withVariable(text, 'Vu : ', 'trigger.video.views'), 'Vu : {{trigger.video.views}}')
  assert.deepEqual(withVariable({ kind: 'list', itemKind: 'text' } as Field, ['a'], 'x'), ['a', '{{x}}'])
  assert.equal(withVariable({ kind: 'choice' } as Field, 12, 'trigger.account'), '{{trigger.account}}')
  const iso = dateInput('2026-12-31 18:00') as string
  assert.equal(new Date(iso).getHours(), 18)
  assert.equal(dateText(iso), '2026-12-31T18:00')
  assert.equal(dateInput('demain'), 'demain')
  assert.deepEqual([ruleIdParam('12'), ruleIdParam('0'), ruleIdParam('x'), ruleIdParam(undefined), ruleIdParam(['7'])], [12, null, null, null, 7])
})

test('automatisation enregistrée → brouillon complet', () => {
  const rule = { title: 'R', definition: { trigger: null } } as unknown as Rule
  assert.deepEqual(ruleDraft(rule), { title: 'R', definition: { trigger: null, conditions: [], steps: [] } })
})

const PUBLISH = brick('content.post.publish', 'action', {
  platform: { type: 'string', enum: ['instagram', 'tiktok'], 'x-kinds': { instagram: ['video', 'story'], tiktok: ['video'] } },
  kind: { type: 'string', enum: ['video', 'story'] },
  account: { type: 'string', 'x-source': 'accounts', 'x-filter': 'platform' },
  caption: { type: 'string' },
  instagram_share_to_feed: { type: 'boolean', default: true, 'x-show-if': { platform: 'instagram' } },
  tiktok_mode: { type: 'string', enum: ['draft'], default: 'draft', 'x-show-if': { platform: 'tiktok' } },
})
const PUBLISH_CATALOG: Catalog = {
  bricks: [PUBLISH], templates: [],
  choices: { accounts: [{ value: 'instagram:3', label: '@kiwi' }, { value: 'tiktok:4', label: '@kiwi.tt' }] },
}
const publishDef = (params: Record<string, unknown>): Definition =>
  ({ trigger: null, conditions: [], steps: [{ key: PUBLISH.key, version: 1, params }] })
const stepParams = (def: Definition) => def.steps[0].params

test('saisie d’un paramètre : le bloc reçoit tous les paramètres rendus par changeParam', () => {
  const saved = publishDef({ platform: 'tiktok', kind: 'video', account: 'tiktok:4', tiktok_mode: 'draft' })
  const insta = setParamAt(saved, PUBLISH_CATALOG, ['steps', 0], 'platform', 'instagram')
  assert.deepEqual(stepParams(insta), { platform: 'instagram', kind: 'video', tiktok_mode: 'draft', instagram_share_to_feed: true })
  assert.deepEqual(stepParams(saved), { platform: 'tiktok', kind: 'video', account: 'tiktok:4', tiktok_mode: 'draft' })
  const story = setParamAt(insta, PUBLISH_CATALOG, ['steps', 0], 'kind', 'story')
  assert.equal('kind' in stepParams(setParamAt(story, PUBLISH_CATALOG, ['steps', 0], 'platform', 'tiktok')), false)
  assert.equal('caption' in stepParams(setParamAt(insta, PUBLISH_CATALOG, ['steps', 0], 'caption', undefined)), false)
  assert.deepEqual(stepParams(definitionToSend(insta, PUBLISH_CATALOG)),
    { platform: 'instagram', kind: 'video', instagram_share_to_feed: true })
})

test('saisie d’un paramètre : brique inconnue posée telle quelle, bloc absent sans effet', () => {
  const def = publishDef({ a: 1 })
  assert.deepEqual(stepParams(setParamAt(def, CATALOG, ['steps', 0], 'b', 2)), { a: 1, b: 2 })
  assert.equal(setParamAt(def, PUBLISH_CATALOG, ['trigger'], 'b', 2), def)
})

test('pilotes : aucune variable proposée, les comptes suivent la plateforme', () => {
  const fields = fieldsOf(PUBLISH.params, { platform: 'instagram' }, PUBLISH_CATALOG.choices)
  const vars = [{ name: 'trigger.platform', type: 'platform' }, { name: 'trigger.kind', type: 'text' },
    { name: 'trigger.account', type: 'account' }]
  const offered = (name: string) => compatibleVars(fields.find(f => f.name === name) ?? assert.fail(name), vars).map(v => v.name)
  assert.deepEqual(offered('platform'), [])
  assert.deepEqual(offered('kind'), [])
  assert.deepEqual(offered('account'), ['trigger.account'])
  assert.deepEqual(offered('caption'), ['trigger.platform', 'trigger.kind'])
  assert.deepEqual(fields.find(f => f.name === 'account')?.options.map(o => o.value), ['instagram:3'])
})
