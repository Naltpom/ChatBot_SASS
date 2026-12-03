// FICHIER COPIÉ depuis shared/cm-core/planning-calendar.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Logique du calendrier du planning, commune au site et à l'app : états et pastilles, filtres (plateformes, état à
// choix multiple, anciennes valeurs gardées), regroupement des cartes, titre court, groupe, résumés.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  byDay, filterByStatus, filterItems, groupItems, groupOf, isTrial, isTrialItem, matchesStatus, parseStatusFilter, periodSummary,
  pillOf, postIdOf, searchSections, shortTitle, stateOf, statusChoices, type CalendarItemLike,
} from './planning-calendar.ts'
import { dayKey } from './dates.ts'

const target = (o: Record<string, unknown> = {}): CalendarItemLike => ({
  kind: 'target', id: 1, post_id: 10, platform: 'tiktok', account_id: 1, at: '2026-11-24T18:00:00Z', options: {},
  status: 'SCHEDULED', title: 'Titre', group: 'p10', ...o,
})
const video = (o: Record<string, unknown> = {}): CalendarItemLike => ({
  kind: 'video', id: 5, platform: 'youtube', account_id: 2, title: 'Vidéo', at: '2026-11-20T10:00:00Z', views: 1200,
  group: 'tvidéo|2026-11-20', ...o,
})

test('états et pastilles', () => {
  assert.equal(stateOf(video()), 'done')
  assert.equal(stateOf(target()), 'planned')
  assert.equal(stateOf(target({ status: 'FAILED' })), 'failed')
  assert.equal(stateOf(target({ status: 'PUBLISHED' })), 'done')
  assert.equal(pillOf(target({ status: 'INBOX' })), 'draft')
  assert.equal(stateOf(target({ status: 'INBOX' })), 'planned')
  // À publier à la main (Administration → Diffusion) : pastille orange, « à faire ».
  assert.equal(pillOf(target({ status: 'MANUAL' })), 'manual')
  assert.equal(matchesStatus(target({ status: 'MANUAL' }), 'action'), true)
  assert.equal(matchesStatus(target({ status: 'MANUAL' }), 'planned'), false)
})

test('titre court', () => {
  assert.equal(shortTitle('Clair de lune #piano #debussy\nsuite'), 'Clair de lune')
  assert.equal(shortTitle('\n  #seul'), '#seul')
  assert.equal(shortTitle('x'.repeat(100)).length, 80)
  assert.equal(shortTitle(null), '')
})

test('filtres, jours et groupes', () => {
  const list = [target(), target({ id: 2, platform: 'instagram', account_id: 3 }), target({ id: 3, status: 'CANCELLED' }), video()]
  assert.equal(filterItems(list).length, 3)
  assert.equal(filterItems(list, ['youtube']).length, 1)
  assert.equal(filterItems(list, [], 'planned').length, 2)
  assert.equal(filterItems(list, [], 'done').length, 1)
  const days = byDay(filterItems(list))
  assert.equal(days.get(dayKey(new Date('2026-11-24T18:00:00Z')))?.length, 2)
  const groups = groupItems(filterItems(list))
  assert.equal(groups.length, 2)
  assert.equal(groups[1].items.length, 2)
  // Jamais deux fois le même compte dans un groupe.
  assert.equal(groupItems([target(), target({ id: 9 })]).length, 2)
  // Sauf les versions d'un Reel d'essai Instagram (même publication) : une seule ligne.
  const ig = { platform: 'instagram', group: 'p20', post_id: 20 }
  assert.equal(groupItems([target({ ...ig, options: { trial: 'auto' } }), target({ ...ig, id: 11, post_id: 21, variant_of: 20, options: { trial: 'auto' } }),
    target({ ...ig, id: 12, post_id: 22, variant_of: 20, options: { trial: 'auto' } })]).length, 1)
  // Même titre, plus de 6 h d'écart : deux lignes.
  assert.equal(groupItems([video(), video({ id: 6, platform: 'tiktok', at: '2026-11-20T20:00:00Z' })]).length, 2)
  assert.equal(groupItems([video(), video({ id: 6, platform: 'tiktok', at: '2026-11-20T12:00:00Z' })]).length, 1)
})

test('essais : toute plateforme pour le regroupement, plateformes à essais seulement pour le compteur', () => {
  assert.equal(isTrial(target({ variant_of: 3 })), true)
  assert.equal(isTrial(target({ options: { trial: 'auto' } })), true)
  assert.equal(isTrial(video({ variant_of: 3 })), false)
  assert.equal(isTrialItem(target({ platform: 'instagram', variant_of: 3 })), true)
  assert.equal(isTrialItem(target({ platform: 'tiktok', variant_of: 3 })), false)
})

test('publication d’une ligne, groupe de comptes, résumés, recherche', () => {
  const [g] = groupItems([target()])
  assert.equal(postIdOf(g), 10)
  const [v] = groupItems([video()])
  assert.equal(postIdOf(v), null)
  assert.equal(postIdOf({ key: 'tx', items: [target({ post_id: 33 })] }), 33)
  assert.deepEqual(periodSummary([video(), target()]), { done: 1, planned: 1, views: 1200 })
  const groups = [{ id: 1, name: 'A', accounts: [{ platform: 'youtube', id: 2 }] }]
  assert.equal(groupOf([video()], groups)?.name, 'A')
  assert.equal(groupOf([target()], groups), null)
  const s = searchSections([video(), target()])
  assert.equal(s[0].day > s[1].day, true)
})

test('filtre d’état : action requise, publié, non publié (par publication)', () => {
  const failed = target({ id: 2, status: 'FAILED', platform: 'instagram' })
  const ok = target({ id: 3, status: 'PUBLISHED', platform: 'youtube' })
  const later = target({ id: 4, post_id: 11, group: 'p11', status: 'SCHEDULED' })
  const draft = target({ id: 5, post_id: 12, group: 'p12', status: 'INBOX' })
  const routine = target({ id: 6, post_id: 13, group: 'p13', status: 'AWAITING_ROUTINE' })
  const cancelled = target({ id: 7, post_id: 14, group: 'p14', status: 'CANCELLED' })
  const v = video({ id: 9 })
  const all = [failed, ok, later, draft, routine, v]
  assert.ok(matchesStatus(draft, 'action') && !matchesStatus(draft, 'planned') && !matchesStatus(draft, 'done'))
  assert.ok(matchesStatus(routine, 'planned') && !matchesStatus(routine, 'action'))
  assert.ok(matchesStatus(v, 'done') && matchesStatus(ok, 'done'))
  // Annulée : jamais « non publié » (le site les retirait avant le filtre, l'app dans le filtre : même écran).
  assert.equal(matchesStatus(cancelled, 'planned'), false)
  assert.equal(filterByStatus(all, 'all'), all)
  // Publication p10 : un échec (Instagram) et une réussite (YouTube) → affichée entière dans « Action requise » et « Publié ».
  assert.deepEqual(filterByStatus(all, 'action').map(i => i.id), [2, 3, 5])
  assert.deepEqual(filterByStatus(all, 'done').map(i => i.id), [2, 3, 9])
  assert.deepEqual(filterByStatus(all, 'planned').map(i => i.id), [4, 6])
  // Choix multiple : non publié + échec ; aucun choix = tout.
  assert.deepEqual(filterByStatus(all, ['planned', 'failed']).map(i => i.id), [2, 3, 4, 6])
  assert.deepEqual(filterByStatus(all, ['inapp']).map(i => i.id), [5])
  assert.equal(filterByStatus(all, []), all)
})

test('choix gardés : ordre commun, anciennes valeurs traduites (« action » de l’app, « app » du site)', () => {
  assert.deepEqual(parseStatusFilter('action'), ['failed', 'inapp'])
  assert.deepEqual(parseStatusFilter('planned,failed,x'), ['failed', 'planned'])
  assert.deepEqual(parseStatusFilter(null), [])
  assert.deepEqual(parseStatusFilter('all'), [])
  // Site : liste JSON de cm.planning.status.v3, où « à finir dans l'app » s'appelait « app ».
  assert.deepEqual(statusChoices(['app', 'done']), ['inapp', 'done'])
  assert.deepEqual(statusChoices(['planned', 'inapp', 'app', 3, null]), ['inapp', 'planned'])
})
