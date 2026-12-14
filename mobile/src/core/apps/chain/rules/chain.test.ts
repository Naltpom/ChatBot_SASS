// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CHAIN_TEXTS, REASON_DETAIL_TEXT, REASON_TEXT, blocksOf, cardState, chainRuleRunsPath, chainRulePath, failureReason, hasToFill, missingBricks, parseReason, reasonLabel,
  reasonText, ruleCard, ruleSummary, runStatusLabel, sortRules, type Brick, type Catalog, type Definition, type Rule,
} from './chain.ts'
import type { Translate } from '../../../socle/planning-actions.ts'

const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))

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

test('phrase : valeur d’une énumération lue dans x-labels, liste comprise', () => {
  const cat: Catalog = {
    ...CATALOG,
    bricks: [brick('chain.clock.weekly', 'trigger', 'le {days} à {time}', {
      days: { type: 'array', items: { type: 'string', enum: ['mon', 'tue'], 'x-labels': ['lundi', 'mardi'] } },
      time: { type: 'string' },
    })],
  }
  const def: Definition = { trigger: { key: 'chain.clock.weekly', version: 1, params: { days: ['mon', 'tue'], time: '09:00' } }, conditions: [], steps: [] }
  assert.match(ruleSummary(def, cat, t), /lundi et mardi à 09:00/)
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
  const cut: Catalog = { ...CATALOG, bricks: CATALOG.bricks.filter(b => b.key !== 'content.video.age') }
  assert.equal(cardState(rule({ status: 'blocked' }), cut, t).reactivable, false)
  const stopped = cardState(rule({ enabled: true, status: 'stopped', blocked_reason: 'quota' }), CATALOG, t)
  assert.deepEqual([stopped.tone, stopped.reason, stopped.reactivable, stopped.canToggle], ['danger', 'quota atteint', true, false])
  assert.equal(cardState(rule({ enabled: true, status: 'stopped' }), cut, t).reactivable, true)
  assert.deepEqual([cardState(rule(), CATALOG, t).canToggle, cardState(rule({ enabled: true }), CATALOG, t).canToggle], [true, true])
  assert.equal(cardState(rule(), CATALOG, t).reactivable, false)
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
  assert.equal(runStatusLabel('ok', null, t), 'réussie')
  assert.equal(reasonLabel('nouveau', t), 'raison inconnue (nouveau)')
  assert.equal(reasonLabel('KeyError', t), 'raison inconnue (KeyError)')
  assert.equal(runStatusLabel('skipped', 'KeyError', t), 'ignorée : raison inconnue (KeyError)')
  const message = 'Threads : texte trop long (600 caractères, 500 au plus).'
  assert.deepEqual(parseReason(message), { code: message, detail: null })
  assert.equal(reasonLabel(message, t), message)
  assert.equal(reasonText(message, CATALOG, t), message)
  assert.equal(failureReason('failed', message, CATALOG, t), message)
  assert.equal(runStatusLabel('skipped', message, t), `ignorée : ${message}`)
  assert.equal(reasonLabel('internal', t), 'erreur interne')
  assert.equal(reasonText('brick_missing:content.video.age', CATALOG, t), 'brique indisponible (content.video.age)')
  const named: Catalog = { ...CATALOG, bricks: CATALOG.bricks.map(b => ({ ...b, label: `« ${b.key} »` })) }
  assert.equal(reasonText('brick_missing:content.video.age', named, t), 'brique indisponible (« content.video.age »)')
  assert.equal(reasonText('brick_cut:twitch.stream.online', named, t), 'brique coupée (twitch.stream.online)')
  assert.equal(reasonText('condition_false', CATALOG, t), 'conditions non remplies')
  assert.equal(failureReason('skipped', 'condition_false', CATALOG, t), null)
  assert.equal(failureReason('failed', 'internal', CATALOG, t), 'erreur interne')
  assert.equal(failureReason('waiting', 'hourly_cap', CATALOG, t), 'plafond atteint')
  assert.equal(failureReason('failed', 'brick_missing:content.video.age', named, t), 'brique indisponible (« content.video.age »)')
  assert.equal(failureReason('failed', null, CATALOG, t), null)
})

test('raisons d’une publication par une automatisation : Drive, options, plateforme', () => {
  assert.equal(reasonLabel('storage_required', t), 'aucun Drive relié (ancienne règle)')
  assert.equal(reasonLabel('options_refused', t), 'options de publication refusées')
  assert.ok(['aucun Drive relié (ancienne règle)', 'options de publication refusées', 'aucun créneau libre'].every(k => CHAIN_TEXTS.includes(k)))
})

test('raisons des appels d’URL : adresse refusée, appel en échec, secret introuvable, avec leur détail', () => {
  assert.equal(reasonLabel('url_refused:private_ip', t), 'adresse refusée')
  assert.equal(reasonText('url_refused:private_ip', CATALOG, t), 'adresse refusée (adresse privée)')
  assert.equal(reasonText('url_refused:hooks_path', CATALOG, t), 'adresse refusée (adresse d’un webhook cm)')
  assert.equal(reasonText('http_failed:too_large', CATALOG, t), 'appel en échec (données envoyées trop grosses)')
  assert.equal(reasonText('http_failed:503', CATALOG, t), 'appel en échec (statut 503)')
  assert.equal(reasonText('secret_missing:auth_secret', CATALOG, t), 'secret introuvable (secret d’autorisation)')
  assert.equal(reasonText('url_refused:nouveau', CATALOG, t), 'adresse refusée (nouveau)')
  assert.equal(reasonText('http_failed:5030', CATALOG, t), 'appel en échec (5030)')
  assert.equal(reasonText('internal:timeout', CATALOG, t), 'erreur interne (timeout)')
  assert.equal(reasonLabel('secret_missing', t), 'secret introuvable')
  assert.equal(failureReason('failed', 'secret_missing', CATALOG, t), 'secret introuvable')
  assert.ok(['adresse refusée', 'appel en échec', 'secret introuvable', 'adresse privée', 'statut {n}'].every(k => CHAIN_TEXTS.includes(k)))
})

test('raisons du téléchargement d’un fichier par son adresse : adresse refusée, téléchargement en échec', () => {
  const cases: [string, string][] = [
    ['url_refused:scheme', 'adresse refusée (adresse non https)'],
    ['url_refused:credentials', 'adresse refusée (identifiants dans l’adresse)'],
    ['url_refused:url', 'adresse refusée (adresse invalide)'],
    ['url_refused:not_public', 'adresse refusée (adresse privée)'],
    ['url_refused:unresolvable', 'adresse refusée (nom de domaine introuvable)'],
    ['url_refused:redirect', 'adresse refusée (redirection refusée)'],
    ['url_refused:content_type', 'adresse refusée (type de fichier refusé)'],
    ['url_refused:content_encoding', 'adresse refusée (réponse compressée refusée)'],
    ['download_failed:too_large', 'téléchargement en échec (fichier trop gros)'],
    ['download_failed:timeout', 'téléchargement en échec (délai dépassé)'],
    ['download_failed:unreachable', 'téléchargement en échec (serveur injoignable)'],
    ['download_failed:disk', 'téléchargement en échec (écriture du fichier impossible)'],
    ['download_failed:http_503', 'téléchargement en échec (statut 503)'],
    ['download_failed:nouveau', 'téléchargement en échec (nouveau)'],
    ['download_failed:503', 'téléchargement en échec (503)'],
    ['download_failed:http_5030', 'téléchargement en échec (http_5030)'],
    ['http_failed:http_503', 'appel en échec (http_503)'],
  ]
  for (const [reason, text] of cases) assert.equal(reasonText(reason, CATALOG, t), text, reason)
  assert.equal(reasonLabel('download_failed', t), 'téléchargement en échec')
  assert.equal(failureReason('failed', 'download_failed:http_404', CATALOG, t), 'téléchargement en échec (statut 404)')
  const texts = ['téléchargement en échec', 'identifiants dans l’adresse', 'type de fichier refusé', 'réponse compressée refusée',
    'fichier trop gros', 'écriture du fichier impossible']
  assert.ok(texts.every(k => CHAIN_TEXTS.includes(k)))
})

test('raisons des actions de Community : un libellé par code, refus de la plateforme suivi de son code brut', () => {
  const codes = ['own_comment', 'already_replied', 'reply_blocked_by_flag', 'keyword_rule', 'not_supported', 'flag_locked',
    'flags_off', 'dm_window_closed', 'private_reply_expired', 'platform_refused', 'send_uncertain']
  const labels = codes.map(c => reasonLabel(c, t))
  assert.ok(labels.every(l => !l.startsWith('raison inconnue')), labels.join(' | '))
  assert.equal(new Set(labels).size, codes.length)
  assert.ok(labels.every(l => CHAIN_TEXTS.includes(l)))
  assert.equal(reasonLabel('platform_refused:10', t), 'action refusée par la plateforme')
  assert.equal(reasonText('platform_refused:10', CATALOG, t), 'action refusée par la plateforme (10)')
  assert.equal(failureReason('failed', 'platform_refused:OAuthException', CATALOG, t),
    'action refusée par la plateforme (OAuthException)')
  assert.equal(failureReason('failed', 'dm_window_closed', CATALOG, t), 'fenêtre de 24 h du message privé fermée')
  assert.equal(reasonText('send_uncertain', CATALOG, t), 'envoi non confirmé, il a pu partir')
})

test('raison de l’attente des clips : projet Clip Maker bloqué, suivi du message de Clip Maker', () => {
  assert.equal(reasonLabel('clip_blocked', t), 'projet Clip Maker bloqué')
  assert.equal(reasonLabel('clip_blocked:relais du PC injoignable', t), 'projet Clip Maker bloqué')
  assert.equal(reasonText('clip_blocked', CATALOG, t), 'projet Clip Maker bloqué')
  assert.equal(failureReason('failed', 'clip_blocked:relais du PC injoignable', CATALOG, t),
    'projet Clip Maker bloqué (relais du PC injoignable)')
  assert.equal(reasonText('clip_blocked:Erreur : vidéo introuvable', CATALOG, t),
    'projet Clip Maker bloqué (Erreur : vidéo introuvable)')
  assert.ok(CHAIN_TEXTS.includes('projet Clip Maker bloqué'))
})

test('carte : phrase avec la première condition et la première étape, le reste en « +N »', () => {
  const c = ruleCard(rule(), CATALOG, t)
  assert.equal(c.summary, "Quand une vidéo a 48 h · si ≥ 100 j'aime · alors ajouter TikTok et YouTube")
  assert.deepEqual(c.more, ['non (pas encore sur TikTok)', 'au plus 2 par jour'])
  assert.deepEqual([c.checked, ruleCard(rule({ enabled: true }), CATALOG, t).checked], [false, true])
})

test('interrupteur : grisé tant qu’un paramètre est à compléter, sauf pour couper une automatisation active', () => {
  assert.equal(hasToFill(CATCH_UP), true)
  const off = ruleCard(rule(), CATALOG, t)
  assert.deepEqual([off.toggleDisabled, off.toggleHint], [true, 'À compléter avant d’activer.'])
  const on = ruleCard(rule({ enabled: true }), CATALOG, t)
  assert.deepEqual([on.toggleDisabled, on.toggleHint], [false, null])
  const filled: Definition = { ...CATCH_UP, trigger: { key: 'content.video.age', version: 1, params: { hours: 48 } } }
  assert.equal(hasToFill(filled), false)
  assert.deepEqual([ruleCard(rule({ definition: filled }), CATALOG, t).toggleDisabled, ruleCard(rule({ definition: filled }), CATALOG, t).toggleHint], [false, null])
  const stopped = ruleCard(rule({ definition: filled, enabled: true, status: 'stopped' }), CATALOG, t)
  assert.deepEqual([stopped.toggleDisabled, stopped.toggleHint, stopped.reactivable], [true, null, true])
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

test('chemins de l’API et textes à traduire', () => {
  assert.equal(chainRulePath(4), '/api/cm/chain/rules/4')
  assert.equal(chainRuleRunsPath(4, 90), '/api/cm/chain/rules/4/runs?before=90')
  const missing = [...Object.values(REASON_TEXT), ...Object.values(REASON_DETAIL_TEXT)].filter(k => !CHAIN_TEXTS.includes(k))
  assert.deepEqual(missing, [])
})

test('code venu de l’API qui porte le nom d’une propriété d’objet : raison inconnue, sans erreur', () => {
  assert.equal(reasonLabel('constructor', t), 'raison inconnue (constructor)')
  assert.equal(reasonText('constructor:x', CATALOG, t), 'raison inconnue (constructor) (x)')
  assert.equal(reasonLabel('toString', t), 'raison inconnue (toString)')
  assert.equal(reasonText('hasOwnProperty', CATALOG, t), 'raison inconnue (hasOwnProperty)')
  assert.equal(reasonText('__proto__:x', CATALOG, t), '__proto__:x')
  assert.equal(runStatusLabel('constructor', null, t), 'constructor')
})
