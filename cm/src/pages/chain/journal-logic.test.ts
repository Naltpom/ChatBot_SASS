import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import type { Brick, Catalog, Definition, Rule, Run, Step } from '../../core/apps/chain/rules/chain.ts'
import type { Translate } from '../../core/socle/planning-actions.ts'
import {
  appendRuns, dataText, JOURNAL_LOGIC_TEXTS, nextBefore, ruleEditHref, ruleIdOf, runView, sortSteps, statusText,
  stepView, stepViews, versionViews,
} from './journal-logic.ts'

const dictDir = new URL('../../lib/i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
}
const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const fmt = (iso: string) => `<${iso}>`

const brick = (key: string, kind: Brick['kind'], label: string, summary: string): Brick =>
  ({ key, kind, version: 2, provider: 'content', label, summary, params: { type: 'object', properties: {} }, outputs: {} })
const CATALOG: Catalog = {
  bricks: [
    brick('content.video.age', 'trigger', 'Âge d’une vidéo', 'une vidéo a 48 h'),
    brick('content.post.add_platforms', 'action', 'Ajouter des plateformes', 'ajouter TikTok'),
    brick('chain.notify.me', 'action', 'Me prévenir', 'me prévenir'),
  ],
  templates: [],
  choices: {},
}
const DEF: Definition = {
  trigger: { key: 'content.video.age', version: 1, params: {} },
  conditions: [],
  steps: [{ key: 'content.post.add_platforms', version: 1, params: {} }],
}
const DEF_2: Definition = { ...DEF, steps: [{ key: 'chain.notify.me', version: 1, params: {} }] }

const rule = (over: Partial<Rule> = {}): Rule => ({
  id: 7, title: 'Rattrapage', enabled: true, status: 'active', blocked_reason: null, definition: DEF_2, version: 2,
  failures_in_row: 0, muted_count: 0, muted_at: null, last_trial: null, created_via: 'site',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-02T00:00:00Z', ...over,
})
const run = (over: Partial<Run> = {}): Run => ({
  id: 30, rule_id: 7, rule_version: 1, trigger_key: 'content.video.age', parent_run_id: null, depth: 0,
  status: 'succeeded', reason_code: null, resume_at: null, error: null, started_at: '2026-12-03T10:00:00Z',
  finished_at: '2026-12-03T10:00:02Z', ...over,
})
const step = (over: Partial<Step> = {}): Step => ({
  idx: 1, brick_key: 'content.post.add_platforms', brick_version: 1, status: 'ok', reason_code: null,
  input: { platforms: ['tiktok'] }, output: { added: ['tiktok'] }, attempts: 1, started_at: '2026-12-03T10:00:00Z',
  finished_at: '2026-12-03T10:00:01Z', ...over,
})

test('textes du journal : tous traduits en anglais', () => {
  assert.deepEqual(JOURNAL_LOGIC_TEXTS.filter(k => !keys.has(k)), [])
})

test('libellé de chaque reason_code sur une étape ignorée', () => {
  const labels: Record<string, string> = {
    already_present: 'déjà présente', removed: 'retirée', access_removed: 'accès retiré', brick_cut: 'brique coupée',
    brick_missing: 'brique indisponible', brick_outdated: 'brique à mettre à jour', quota: 'quota atteint',
    timeout: 'délai', depth_max: 'profondeur max', hourly_cap: 'plafond atteint', plan_limit: 'plafond du plan',
    condition_false: 'conditions non remplies', internal: 'erreur interne',
  }
  for (const [code, label] of Object.entries(labels)) {
    assert.equal(statusText('skipped', code, CATALOG, t), `ignorée : ${label}`)
  }
  assert.equal(statusText('skipped', 'nope', CATALOG, t), 'ignorée : raison inconnue (nope)')
})

test('raison d’une brique : nom de la brique, sinon sa clé ; statut sans raison seul', () => {
  assert.equal(statusText('skipped', 'brick_missing:chain.notify.me', CATALOG, t), 'ignorée : brique indisponible (Me prévenir)')
  assert.equal(statusText('skipped', 'brick_cut:twitch.stream.online', CATALOG, t), 'ignorée : brique coupée (twitch.stream.online)')
  assert.equal(statusText('failed', 'timeout', CATALOG, t), 'en échec : délai')
  assert.equal(statusText('failed', null, CATALOG, t), 'en échec')
  assert.equal(statusText('succeeded', 'already_present', CATALOG, t), 'réussie')
})

test('exécution en attente : reprise prévue, raison du report', () => {
  const v = runView(run({ status: 'waiting', resume_at: '2026-12-03T10:30:00Z', finished_at: null }), CATALOG, t, fmt)
  assert.deepEqual([v.status, v.tone, v.resume], ['en attente', 'muted', 'reprise prévue <2026-12-03T10:30:00Z>'])
  const capped = runView(run({ status: 'waiting', reason_code: 'hourly_cap', resume_at: '2026-12-03T11:00:00Z' }), CATALOG, t, fmt)
  assert.equal(capped.status, 'en attente : plafond atteint')
  assert.equal(runView(run({ resume_at: '2026-12-03T10:30:00Z' }), CATALOG, t, fmt).resume, null)
})

test('ligne d’une exécution : version de l’automatisation qui a tourné, déclencheur, ton, origine', () => {
  const v = runView(run(), CATALOG, t, fmt)
  assert.deepEqual([v.version, v.trigger, v.tone, v.at, v.parent],
    ['version 1', 'Âge d’une vidéo', 'ok', '<2026-12-03T10:00:00Z>', null])
  const child = runView(run({ status: 'failed', parent_run_id: 29, reason_code: 'internal', error: 'internal', trigger_key: 'x.y.z' }), CATALOG, t, fmt)
  assert.deepEqual([child.tone, child.parent, child.status, child.trigger],
    ['danger', 'lancée par l’exécution n° 29', 'en échec : erreur interne', 'x.y.z'])
})

test('raison d’une exécution : jamais le code brut de `error`, détail de la brique gardé', () => {
  const skipped = runView(run({ status: 'skipped', reason_code: 'condition_false', error: 'condition_false' }), CATALOG, t, fmt)
  assert.deepEqual([skipped.tone, skipped.status], ['muted', 'ignorée : conditions non remplies'])
  const missing = runView(run({ status: 'skipped', reason_code: 'brick_missing', error: 'brick_missing:chain.notify.me' }), CATALOG, t, fmt)
  assert.equal(missing.status, 'ignorée : brique indisponible (Me prévenir)')
  assert.equal(runView(run({ status: 'waiting', reason_code: 'hourly_cap', error: 'hourly_cap' }), CATALOG, t, fmt).status,
    'en attente : plafond atteint')
  assert.ok(!Object.values(skipped).includes('condition_false'))
})

test('étape : version de la brique, tentatives, entrée et sortie', () => {
  const v = stepView(step({ brick_version: 3, attempts: 2 }), CATALOG, t, fmt)
  assert.deepEqual([v.brick, v.version, v.status, v.attempts, v.at],
    ['Ajouter des plateformes', 'v3', 'réussie', '2 tentatives', '<2026-12-03T10:00:01Z>'])
  assert.equal(v.input, '{\n  "platforms": [\n    "tiktok"\n  ]\n}')
  const skipped = stepView(step({ status: 'skipped', reason_code: 'already_present', attempts: 1, output: {}, finished_at: null }), CATALOG, t, fmt)
  assert.deepEqual([skipped.status, skipped.attempts, skipped.output, skipped.at],
    ['ignorée : déjà présente', null, null, '<2026-12-03T10:00:00Z>'])
  assert.deepEqual(sortSteps([step({ idx: 2 }), step({ idx: 0 }), step({ idx: 1 })]).map(s => s.idx), [0, 1, 2])
})

test('étapes numérotées par position : la première est « 1 » quel que soit son idx', () => {
  const views = stepViews([step({ idx: 2, brick_key: 'chain.notify.me' }), step({ idx: 1 })], CATALOG, t, fmt)
  assert.deepEqual(views.map(v => [v.n, v.brick]), [[1, 'Ajouter des plateformes'], [2, 'Me prévenir']])
})

test('entrée et sortie : rien pour une valeur vide', () => {
  assert.deepEqual([dataText(null), dataText(undefined), dataText(''), dataText([]), dataText({})], [null, null, null, null, null])
  assert.equal(dataText('ok'), 'ok')
  assert.equal(dataText(3), '3')
})

test('pages d’exécutions : ajout sans doublon, page suivante après la dernière reçue', () => {
  const runs = appendRuns([run({ id: 30 }), run({ id: 28 })], [run({ id: 28 }), run({ id: 25 })])
  assert.deepEqual(runs.map(r => r.id), [30, 28, 25])
  assert.equal(nextBefore(runs), 25)
  assert.equal(nextBefore([]), undefined)
})

test('versions : la plus récente en tête, version actuelle signalée, phrase de chaque version', () => {
  const views = versionViews([
    { version: 1, definition: DEF, by_user_id: 1, at: '2026-12-01T00:00:00Z' },
    { version: 2, definition: DEF_2, by_user_id: 1, at: '2026-12-02T00:00:00Z' },
  ], rule(), CATALOG, t, fmt)
  assert.deepEqual(views.map(v => [v.label, v.current, v.summary]), [
    ['version 2', true, 'Quand une vidéo a 48 h · alors me prévenir'],
    ['version 1', false, 'Quand une vidéo a 48 h · alors ajouter TikTok'],
  ])
})

test('adresse : identifiant de l’automatisation et lien de modification', () => {
  assert.equal(ruleIdOf('12'), 12)
  assert.deepEqual([ruleIdOf('new'), ruleIdOf('0'), ruleIdOf('1.5'), ruleIdOf(''), ruleIdOf(undefined)], [null, null, null, null, null])
  assert.equal(ruleEditHref(12), '/chain/12/edit')
})
