// FICHIER COPIÉ depuis shared/cm-core/chain.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CHAIN_TEXTS, blocksOf, cardState, chainRuleRunsPath, chainRulePath, missingBricks, parseReason, reasonLabel,
  ruleSummary, runStatusLabel, type Brick, type Catalog, type Definition, type Rule,
} from './chain.ts'
import type { Translate } from './planning-actions.ts'

const t: Translate = (k, p = {}) => k.replace(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))

const brick = (key: string, kind: Brick['kind'], summary: string, properties: Brick['params']['properties'],
  outputs: Record<string, string> = {}): Brick =>
  ({ key, kind, version: 1, provider: key.split('.')[0], label: key, summary, params: { type: 'object', properties }, outputs })

const CATALOG: Catalog = {
  bricks: [
    brick('content.video.age', 'trigger', 'une vidéo a {hours} h', {
      hours: { type: 'integer', minimum: 1 },
      accounts: { type: 'array', items: { type: 'integer' }, 'x-source': 'accounts' },
    }, { 'video.views': 'number', 'post.id': 'post' }),
    brick('content.video.metric', 'condition', '≥ {min} {metric}', {
      metric: { type: 'string', 'x-source': 'metrics' }, min: { type: 'integer' },
    }),
    brick('content.post.on_platform', 'condition', 'pas encore sur {platform}', { platform: { type: 'string', 'x-source': 'platforms' } }),
    brick('chain.runs.daily_max', 'condition', 'au plus {max} par jour', { max: { type: 'integer' } }),
    brick('content.post.add_platforms', 'action', 'ajouter {platforms}', {
      platforms: { type: 'array', items: { type: 'string' }, 'x-source': 'platforms' },
      slot: { type: 'string', enum: ['next_free', 'delay'] },
    }),
  ],
  templates: [],
  choices: {
    metrics: [{ value: 'likes', label: "j'aime" }, { value: 'views', label: 'vues' }],
    platforms: [{ value: 'tiktok', label: 'TikTok' }, { value: 'youtube', label: 'YouTube' }],
  },
}

const CATCH_UP: Definition = {
  trigger: { key: 'content.video.age', version: 1, params: { hours: 48, platform: 'instagram', accounts: { 'x-fill': true } } },
  conditions: [
    { key: 'content.video.metric', version: 1, params: { metric: 'likes', min: 100 } },
    { not: { key: 'content.post.on_platform', version: 1, params: { platform: 'tiktok' } } },
    { key: 'chain.runs.daily_max', version: 1, params: { max: 2 } },
  ],
  steps: [{ key: 'content.post.add_platforms', version: 1, params: { platforms: ['tiktok', 'youtube'], slot: 'next_free' } }],
}

const rule = (over: Partial<Rule> = {}): Rule => ({
  id: 1, title: 'Rattrapage', enabled: false, status: 'active', blocked_reason: null, definition: CATCH_UP, version: 3,
  failures_in_row: 0, muted_count: 0, muted_at: null, last_trial: null, created_via: 'site',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', ...over,
})

test('modèle rattrapage : phrase de la carte tirée des résumés du catalogue', () => {
  assert.equal(ruleSummary(CATCH_UP, CATALOG, t), "Quand une vidéo a 48 h · si ≥ 100 j'aime · alors ajouter TikTok et YouTube")
})

test('phrase : mot d’ouverture déjà dans le résumé, sans condition, brique absente, valeur à compléter', () => {
  const cat: Catalog = { ...CATALOG, bricks: [brick('twitch.stream.online', 'trigger', 'quand {channels} passe en live', { channels: { type: 'array' } })] }
  const def: Definition = {
    trigger: { key: 'twitch.stream.online', version: 1, params: { channels: { 'x-fill': true } } },
    conditions: [],
    steps: [{ key: 'webhook.call.send', version: 1, params: {} }],
  }
  assert.equal(ruleSummary(def, cat, t), 'Quand … passe en live · alors brique indisponible (webhook.call.send)')
})

test('blocs de la définition, sous-étapes comprises, jamais sous params', () => {
  const def: Definition = {
    ...CATCH_UP,
    steps: [{ key: 'chain.flow.if', version: 1, params: { x: { key: 'pas.un.bloc', version: 1 } },
      then: [{ key: 'a.b.c', version: 1, params: {} }], else: [{ key: 'd.e.f', version: 1, params: {} }] }],
  }
  assert.deepEqual(blocksOf(def).map(b => b.key), [
    'content.video.age', 'content.video.metric', 'content.post.on_platform', 'chain.runs.daily_max', 'chain.flow.if', 'a.b.c', 'd.e.f',
  ])
  assert.deepEqual(missingBricks(def, CATALOG), ['chain.flow.if', 'a.b.c', 'd.e.f'])
})

test('carte : inactive, active, bloquée réactivable ou non, arrêtée, compteur muet, essai', () => {
  assert.equal(cardState(rule(), CATALOG, t).label, 'Inactive')
  assert.equal(cardState(rule({ enabled: true }), CATALOG, t).state, 'on')
  const blocked = cardState(rule({ status: 'blocked', blocked_reason: 'brick_missing:content.video.age' }), CATALOG, t)
  assert.deepEqual([blocked.label, blocked.reason, blocked.reactivable, blocked.canToggle], ['Bloquée', 'brique indisponible', true, false])
  const cut: Catalog = { ...CATALOG, bricks: CATALOG.bricks.map(b => (b.key === 'content.video.age' ? { ...b, cut: true } : b)) }
  assert.equal(cardState(rule({ status: 'blocked' }), cut, t).reactivable, false)
  assert.equal(cardState(rule({ enabled: true, status: 'stopped' }), CATALOG, t).tone, 'danger')
  const s = cardState(rule({ muted_count: 4, last_trial: { version: 2, count: 7, examples: [], at: '2026-12-01T00:00:00Z' } }), CATALOG, t)
  assert.equal(s.muted, '4 déclenchements ignorés : brique coupée')
  assert.equal(s.trial, 'Essai : 7 fois en 7 jours (version 2)')
  assert.equal(s.trialStale, true)
})

test('raisons et statuts : libellés, détail, code inconnu', () => {
  assert.deepEqual(parseReason('brick_missing:content.video.age'), { code: 'brick_missing', detail: 'content.video.age' })
  assert.equal(runStatusLabel('skipped', 'already_present', t), 'ignorée : déjà présente')
  assert.equal(runStatusLabel('skipped', 'brick_cut', t), 'ignorée : brique coupée')
  assert.equal(runStatusLabel('waiting', null, t), 'en attente')
  assert.equal(reasonLabel('nouveau', t), 'raison inconnue (nouveau)')
})

test('chemins de l’API et textes à traduire', () => {
  assert.equal(chainRulePath(4), '/api/cm/chain/rules/4')
  assert.equal(chainRuleRunsPath(4, 90), '/api/cm/chain/rules/4/runs?before=90')
  assert.equal(new Set(CHAIN_TEXTS).size, CHAIN_TEXTS.length)
})
