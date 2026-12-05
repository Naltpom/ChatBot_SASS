import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { CHAIN_TEXTS, type Brick, type Catalog, type Definition, type Rule, type Template } from '../../core/chain.ts'
import { CHAIN_FORM_TEXTS } from '../../core/chain-form.ts'
import type { Translate } from '../../core/planning-actions.ts'
import { offeredTemplates, replaceRule, ruleCard, RULES_LOGIC_TEXTS, sortRules, templateHref } from './rules-logic.ts'

// Dictionnaire anglais du site, lu comme scripts/i18n-check.mjs.
const dictDir = new URL('../../i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replace(/\\(['"`\\])/g, '$1'))
}
const t: Translate = (k, p = {}) => k.replace(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))

const brick = (key: string, kind: Brick['kind'], summary: string, properties: Brick['params']['properties'] = {}): Brick =>
  ({ key, kind, version: 1, provider: key.split('.')[0], label: key, summary, params: { type: 'object', properties }, outputs: {} })

const CATALOG: Catalog = {
  bricks: [
    brick('content.video.age', 'trigger', 'une vidéo a {hours} h', { hours: { type: 'integer' } }),
    brick('content.video.metric', 'condition', '≥ {min} j’aime', { min: { type: 'integer' } }),
    brick('chain.runs.daily_max', 'condition', 'au plus {max} par jour', { max: { type: 'integer' } }),
    brick('content.post.add_platforms', 'action', 'ajouter TikTok'),
    brick('chain.notify.me', 'action', 'me prévenir'),
  ],
  templates: [],
  choices: {},
}

const DEF: Definition = {
  trigger: { key: 'content.video.age', version: 1, params: { hours: 48 } },
  conditions: [
    { key: 'content.video.metric', version: 1, params: { min: 100 } },
    { key: 'chain.runs.daily_max', version: 1, params: { max: 2 } },
  ],
  steps: [
    { key: 'content.post.add_platforms', version: 1, params: {} },
    { key: 'chain.notify.me', version: 1, params: {} },
  ],
}

const rule = (over: Partial<Rule> = {}): Rule => ({
  id: 1, title: 'Rattrapage', enabled: false, status: 'active', blocked_reason: null, definition: DEF, version: 1,
  failures_in_row: 0, muted_count: 0, muted_at: null, last_trial: null, created_via: 'site',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', ...over,
})

const template = (key: string, missing: Template['missing'] = []): Template =>
  ({ key, provider: 'content', jobs: [], title: key, description: '', gain: '', definition: DEF, missing })

test('textes de Chain Maker (logique commune, formulaire et liste du site) : tous traduits en anglais', () => {
  const missing = [...CHAIN_TEXTS, ...CHAIN_FORM_TEXTS, ...RULES_LOGIC_TEXTS].filter(k => !keys.has(k))
  assert.deepEqual(missing, [])
})

test('carte : libellé et ton par statut', () => {
  const view = (over: Partial<Rule>) => { const c = ruleCard(rule(over), CATALOG, t); return [c.label, c.tone, c.checked] }
  assert.deepEqual(view({ enabled: true }), ['Active', 'ok', true])
  assert.deepEqual(view({}), ['Inactive', 'muted', false])
  assert.deepEqual(view({ enabled: true, status: 'paused' }), ['Inactive', 'muted', false])
  assert.deepEqual(view({ enabled: true, status: 'blocked' }), ['Bloquée', 'danger', false])
  assert.deepEqual(view({ enabled: true, status: 'stopped' }), ['Arrêtée', 'danger', false])
})

test('carte : phrase avec la première condition et la première étape, le reste en « +N »', () => {
  const c = ruleCard(rule(), CATALOG, t)
  assert.equal(c.summary, 'Quand une vidéo a 48 h · si ≥ 100 j’aime · alors ajouter TikTok')
  assert.deepEqual(c.more, ['au plus 2 par jour', 'me prévenir'])
  assert.deepEqual(ruleCard(rule({ definition: { ...DEF, conditions: [], steps: DEF.steps.slice(0, 1) } }), CATALOG, t).more, [])
})

test('carte : raison, compteur muet et essai', () => {
  const c = ruleCard(rule({ status: 'stopped', blocked_reason: 'quota', muted_count: 3,
    last_trial: { version: 1, count: 5, examples: [], at: '2026-12-01T00:00:00Z' } }), CATALOG, t)
  assert.equal(c.reason, 'quota atteint')
  assert.equal(c.muted, '3 déclenchements ignorés : brique coupée')
  assert.equal(c.trial, 'Essai : 5 fois en 7 jours (version 1)')
  assert.equal(c.trialStale, false)
})

test('Réactiver : seulement pour une automatisation bloquée dont les briques sont revenues', () => {
  const blocked = rule({ enabled: true, status: 'blocked', blocked_reason: 'brick_cut:chain.notify.me' })
  const back = ruleCard(blocked, CATALOG, t)
  assert.deepEqual([back.reactivable, back.toggleDisabled], [true, true])
  const cut: Catalog = { ...CATALOG, bricks: CATALOG.bricks.map(b => (b.key === 'chain.notify.me' ? { ...b, cut: true } : b)) }
  assert.equal(ruleCard(blocked, cut, t).reactivable, false)
  const gone: Catalog = { ...CATALOG, bricks: CATALOG.bricks.filter(b => b.key !== 'chain.notify.me') }
  assert.equal(ruleCard(blocked, gone, t).reactivable, false)
  assert.equal(ruleCard(rule({ enabled: true, status: 'stopped' }), CATALOG, t).reactivable, false)
  assert.equal(ruleCard(rule(), CATALOG, t).reactivable, false)
})

test('interrupteur : grisé tant qu’un paramètre est à compléter, sauf pour couper une automatisation active', () => {
  const toFill: Definition = { ...DEF, trigger: { key: 'content.video.age', version: 1, params: { hours: { 'x-fill': true } } } }
  const off = ruleCard(rule({ definition: toFill }), CATALOG, t)
  assert.deepEqual([off.toggleDisabled, off.toggleHint], [true, 'À compléter avant d’activer.'])
  const on = ruleCard(rule({ definition: toFill, enabled: true }), CATALOG, t)
  assert.deepEqual([on.toggleDisabled, on.toggleHint], [false, null])
  assert.deepEqual([ruleCard(rule(), CATALOG, t).toggleDisabled, ruleCard(rule(), CATALOG, t).toggleHint], [false, null])
})

test('tri : bloquées, arrêtées, actives, inactives ; les plus récemment modifiées en tête', () => {
  const rules = [
    rule({ id: 1, updated_at: '2026-12-03T00:00:00Z' }),
    rule({ id: 2, enabled: true, updated_at: '2026-12-01T00:00:00Z' }),
    rule({ id: 3, enabled: true, updated_at: '2026-12-04T00:00:00Z' }),
    rule({ id: 4, status: 'stopped' }),
    rule({ id: 5, status: 'blocked' }),
    rule({ id: 6, updated_at: '2026-12-03T00:00:00Z' }),
  ]
  assert.deepEqual(sortRules(rules, CATALOG).map(r => r.id), [5, 4, 3, 2, 6, 1])
  assert.deepEqual(rules.map(r => r.id), [1, 2, 3, 4, 5, 6])
})

test('modèles proposés seulement quand la liste est vide, et seulement ceux qui ne manquent de rien', () => {
  const catalog: Catalog = { ...CATALOG, templates: [
    template('catch_up'), template('twitch_live', [{ key: 'twitch.stream.online', reason: 'announced' }]), template('notify'),
  ] }
  assert.deepEqual(offeredTemplates([], catalog).map(x => x.key), ['catch_up', 'notify'])
  assert.deepEqual(offeredTemplates([rule()], catalog), [])
  assert.equal(templateHref('catch_up'), '/chain/new?modele=catch_up')
  assert.equal(templateHref('a b&c'), '/chain/new?modele=a%20b%26c')
})

test('remplacement d’une automatisation renvoyée par l’API', () => {
  const updated = rule({ id: 2, enabled: true })
  assert.deepEqual(replaceRule([rule({ id: 1 }), rule({ id: 2 })], updated).map(r => r.enabled), [false, true])
})
