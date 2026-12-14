import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { CHAIN_TEXTS, type Brick, type Catalog, type Definition, type Rule, type Template } from '../../core/apps/chain/rules/chain.ts'
import { CHAIN_FORM_TEXTS } from '../../core/apps/chain/rules/chain-form.ts'
import { offeredTemplates, replaceRule, templateHref } from './rules-logic.ts'

// Dictionnaire anglais du site, lu comme scripts/i18n-check.mjs.
const dictDir = new URL('../../lib/i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
}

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

test('textes de Chain Maker (logique commune et formulaire) : tous traduits en anglais', () => {
  const missing = [...CHAIN_TEXTS, ...CHAIN_FORM_TEXTS].filter(k => !keys.has(k))
  assert.deepEqual(missing, [])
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
