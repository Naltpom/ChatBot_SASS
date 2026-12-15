// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/trial-compare.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  bestOf, cellText, formatWatch, severalAccounts, showTrialCompare, shownVersion, trialGrid, trialStatsPath, TRIAL_ROWS,
  versionLabel,
  type TrialComparison, type TrialStats, type TrialVersion,
} from './trial-compare.ts'
import type { Fmt } from '../../../socle/stats.ts'

const num: Fmt = n => (n == null ? '—' : new Intl.NumberFormat('fr-FR').format(n).replaceAll('\u202f', ' '))

const stats = (s: Partial<TrialStats> = {}): TrialStats =>
  ({ views: null, reach: null, avg_watch_ms: null, likes: null, shares: null, saves: null, comments: null, ...s })
const version = (n: number, s: TrialStats | null, account_id = 9): TrialVersion => ({
  n, post_id: 100 + n, target_id: 200 + n, is_main: n === 1, account_id, account_name: 'ghost-hands', status: 'PUBLISHED',
  scheduled_at: '2026-12-01T18:00:00Z', published_at: '2026-12-01T18:00:05Z', url: null, external_id: null,
  video_id: null, thumbnail_url: null, stats_updated_at: null, stats: s,
})

test('maximum unique mis en avant', () => {
  assert.deepEqual(bestOf([10, 30, 20]), [false, true, false])
})

test('égalité : toutes les versions au maximum', () => {
  assert.deepEqual(bestOf([30, 10, 30, 30]), [true, false, true, true])
})

test('les null sont ignorés', () => {
  assert.deepEqual(bestOf([null, 5, 8, null]), [false, false, true, false])
})

test('un seul chiffre connu : rien en avant', () => {
  assert.deepEqual(bestOf([null, 12, null]), [false, false, false])
  assert.deepEqual(bestOf([12]), [false])
  assert.deepEqual(bestOf([]), [])
})

test('maximum à 0 : rien en avant', () => {
  assert.deepEqual(bestOf([0, 0, null]), [false, false, false])
})

test('0 reste 0 et compte comme un chiffre', () => {
  assert.deepEqual(bestOf([0, 4]), [false, true])
  assert.equal(cellText('likes', 0, num), '0')
  assert.equal(cellText('likes', null, num), '—')
  const g = trialGrid([version(1, stats({ likes: 0 })), version(2, stats({ likes: 3 }))], num)
  assert.deepEqual(g.find(r => r.key === 'likes')?.cells, [
    { value: 0, text: '0', best: false }, { value: 3, text: '3', best: true },
  ])
})

test('ordre et clés des 7 lignes', () => {
  assert.deepEqual(TRIAL_ROWS.map(r => r.key), ['views', 'reach', 'avg_watch_ms', 'likes', 'shares', 'saves', 'comments'])
  assert.deepEqual(TRIAL_ROWS.map(r => r.label),
    ['Vues', 'Portée', 'Temps moyen regardé', 'J’aime', 'Partages', 'Enregistrements', 'Commentaires'])
  assert.deepEqual(Object.keys(stats()).sort(), TRIAL_ROWS.map(r => r.key).sort())
})

test('temps regardé en secondes, null en tiret', () => {
  assert.equal(formatWatch(4200, num), '4,2 s')
  assert.equal(formatWatch(4200, n => String(n)), '4.2 s')
  assert.equal(formatWatch(3140, num), '3,1 s')
  assert.equal(formatWatch(3060, num), '3,1 s')
  assert.equal(formatWatch(0, num), '0 s')
  assert.equal(formatWatch(null, num), '—')
  assert.equal(cellText('avg_watch_ms', 12345, num), '12,3 s')
})

test('chemin de la route', () => {
  assert.equal(trialStatsPath(42), '/api/cm/posts/42/variants/stats')
})

test('encart à partir de deux versions', () => {
  const data = (n: number): TrialComparison => ({ main_id: 101, versions: Array.from({ length: n }, (_, i) => version(i + 1, null)) })
  assert.equal(showTrialCompare(null), false)
  assert.equal(showTrialCompare(undefined), false)
  assert.equal(showTrialCompare(data(0)), false)
  assert.equal(showTrialCompare(data(1)), false)
  assert.equal(showTrialCompare(data(2)), true)
  assert.equal(showTrialCompare(data(4)), true)
})

test('libellé de colonne et nom du compte', () => {
  assert.equal(versionLabel({ n: 1 }), 'V1')
  assert.equal(versionLabel({ n: 4 }), 'V4')
  assert.equal(severalAccounts([version(1, null), version(2, null)]), false)
  assert.equal(severalAccounts([version(1, null), version(2, null, 10)]), true)
})

test('tableau : versions sans chiffres en tirets, meilleure par ligne', () => {
  const g = trialGrid([
    version(1, stats({ views: 1200, avg_watch_ms: 3100, reach: 900 })),
    version(2, null),
    version(3, stats({ views: 1500, avg_watch_ms: 2800, reach: null })),
  ], num)
  assert.deepEqual(g.map(r => r.key), TRIAL_ROWS.map(r => r.key))
  const row = (k: string) => g.find(r => r.key === k)?.cells
  assert.deepEqual(row('views')?.map(c => c.best), [false, false, true])
  assert.deepEqual(row('avg_watch_ms')?.map(c => [c.text, c.best]), [['3,1 s', true], ['—', false], ['2,8 s', false]])
  assert.deepEqual(row('reach')?.map(c => c.best), [false, false, false])
  assert.deepEqual(row('comments')?.map(c => c.text), ['—', '—', '—'])
})

test('nombres passés au formateur du projet', () => {
  assert.equal(cellText('views', 15234, num), '15 234')
  const g = trialGrid([version(1, stats({ reach: 15234 })), version(2, stats({ reach: null }))], num)
  assert.deepEqual(g.find(r => r.key === 'reach')?.cells.map(c => c.text), ['15 234', '—'])
})

test('temps regardé : affichage égal → les deux meilleures', () => {
  const g = trialGrid([
    version(1, stats({ avg_watch_ms: 3140 })), version(2, stats({ avg_watch_ms: 3060 })), version(3, stats({ avg_watch_ms: 2900 })),
  ], num)
  assert.deepEqual(g.find(r => r.key === 'avg_watch_ms')?.cells.map(c => [c.text, c.best]),
    [['3,1 s', true], ['3,1 s', true], ['2,9 s', false]])
})

test('version affichée : la choisie gagne', () => {
  const versions = [version(1, null), version(2, null), version(3, null)]
  assert.equal(shownVersion(versions, 103, 101), 103)
  assert.equal(shownVersion(versions, 101, 102), 101)
})

test('version affichée : choisie absente → publication ouverte', () => {
  const versions = [version(1, null), version(2, null)]
  assert.equal(shownVersion(versions, 999, 102), 102)
  assert.equal(shownVersion(versions, null, 101), 101)
})

test('version affichée : ouverte absente → aucune', () => {
  const versions = [version(1, null), version(2, null)]
  assert.equal(shownVersion(versions, 999, 998), null)
  assert.equal(shownVersion(versions, null, null), null)
})

test('version affichée : liste vide → aucune', () => {
  assert.equal(shownVersion([], 101, 101), null)
})
