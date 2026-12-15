import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'
import { CHAIN_TEXTS, type Catalog, type Rule, type Template } from '../../../core/apps/chain/rules/chain.ts'
import { usableTemplates, withRule } from './rules-logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const template = (key: string, missing: Template['missing'] = []): Template => ({
  key, provider: 'content', jobs: [], title: key, description: '', gain: '',
  definition: { trigger: null, conditions: [], steps: [] }, missing,
})
const rule = (id: number, enabled: boolean): Rule => ({
  id, title: `R${id}`, enabled, status: enabled ? 'active' : 'paused', blocked_reason: null,
  definition: { trigger: null, conditions: [], steps: [] }, version: 1, failures_in_row: 0, muted_count: 0, muted_at: null,
  last_trial: null, created_via: 'app', created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-01T10:00:00Z',
})

test('textes de core/apps/chain/rules/chain.ts : tous traduits en anglais', () => {
  assert.deepEqual(CHAIN_TEXTS.filter(k => !keys.has(k)), [])
})

test('modèles proposés : seulement ceux dont toutes les briques sont là', () => {
  const catalog: Catalog = { bricks: [], choices: {}, templates: [template('rattrapage'), template('alerte', [{ key: 'x', reason: 'cut' }])] }
  assert.deepEqual(usableTemplates(catalog).map(tpl => tpl.key), ['rattrapage'])
  assert.deepEqual(usableTemplates(null), [])
})

test('automatisation renvoyée par l’API : remplace la sienne, garde l’ordre', () => {
  const list = [rule(1, false), rule(2, false)]
  const next = withRule(list, rule(2, true))
  assert.deepEqual(next.map(r => [r.id, r.enabled]), [[1, false], [2, true]])
  assert.equal(next[0], list[0])
})
