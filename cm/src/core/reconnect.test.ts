// FICHIER COPIÉ depuis shared/cm-core/reconnect.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  current, finished, launch, parseQueue, planReconnect, progress, recordFailure, recordReturn, RECONNECT_TTL, shouldAutoOpen, skip, syncQueue,
  type QueueAccount,
} from './reconnect.ts'

const acc = (platform: QueueAccount['platform'], id: number, name: string, extra: Partial<QueueAccount & { can: boolean }> = {}) =>
  ({ platform, id, name, org_id: null, needs_reconnect: true, missing_scopes: [], owner: null, can: true, ...extra })
const can = (a: { can: boolean }) => a.can
const T0 = 1_700_000_000_000

const list = [
  acc('instagram', 5, 'zeta'), acc('tiktok', 2, 'Beta'), acc('youtube', 3, 'Élan'), acc('tiktok', 1, 'alpha'),
  acc('tiktok', 4, 'Partagé', { can: false, owner: 'Sophie' }), acc('youtube', 6, 'À jour', { needs_reconnect: false }),
  acc('instagram', 7, 'Permissions', { needs_reconnect: false, missing_scopes: ['instagram_business_manage_comments'] }),
]

test('file : comptes à reconnecter, ceux d’une même plateforme à la suite, écartés expliqués', () => {
  const all = planReconnect(list, null, can, T0)
  assert.deepEqual(all.queue!.items.map(i => i.id), [1, 2, 3, 7, 5])        // TikTok, YouTube, Instagram ; par nom
  assert.deepEqual(all.notAllowed.map(a => a.id), [4])
  assert.deepEqual(all.queue!.blocked, [{ name: 'Partagé', owner: 'Sophie' }])
  assert.deepEqual(all.upToDate, [])                                        // « tous » : les comptes à jour ne sont pas choisis
  const some = planReconnect(list, new Set(['youtube:6', 'tiktok:4', 'youtube:3']), can, T0)
  assert.deepEqual(some.queue!.items.map(i => i.id), [3])
  assert.deepEqual(some.upToDate.map(a => a.id), [6])
  assert.equal(planReconnect(list, new Set(['youtube:6']), can, T0).queue, null)
})

test('déroulé : ouvrir, retour réussi, passer, fin ; « Compte i sur n »', () => {
  let q = planReconnect(list, null, can, T0).queue!
  assert.equal(current(q)!.id, 1)
  assert.deepEqual(progress(q), { index: 1, total: 5, done: 0, skipped: 0 })
  assert.equal(shouldAutoOpen(q), true)
  q = launch(q, T0 + 1)
  assert.equal(q.pending, 'tiktok:1')
  assert.equal(shouldAutoOpen(q), false)                                   // page de la plateforme ouverte : on attend
  q = recordReturn(q, 'tiktok', 1, T0 + 2)
  assert.equal(current(q)!.id, 2)
  assert.equal(q.pending, null)
  assert.equal(shouldAutoOpen(q), true)                                    // suivant tout de suite
  assert.deepEqual(progress(q), { index: 2, total: 5, done: 1, skipped: 0 })
  q = skip(q, T0 + 3)
  assert.equal(current(q)!.id, 3)
  for (const id of [3, 7, 5]) q = recordReturn(launch(q, T0 + 4), id === 3 ? 'youtube' : 'instagram', id, T0 + 5)
  assert.equal(finished(q), true)
  assert.deepEqual(progress(q), { index: 5, total: 5, done: 4, skipped: 1 })
  assert.equal(shouldAutoOpen(q), false)
})

test('retours inattendus : autre compte, échec, rien de changé ; on attend la décision', () => {
  let q = launch(planReconnect(list, null, can, T0).queue!, T0)
  // Connecté à un compte hors de la file : le compte attendu reste à faire.
  let r = recordReturn(q, 'tiktok', 99, T0 + 1)
  assert.equal(r.note, 'other'); assert.equal(current(r)!.id, 1); assert.equal(shouldAutoOpen(r), false)
  // Connecté à un AUTRE compte de la file : celui-là est fait, l'attendu reste à faire.
  r = recordReturn(q, 'tiktok', 2, T0 + 1)
  assert.equal(r.results['tiktok:2'], 'done'); assert.equal(current(r)!.id, 1); assert.equal(r.note, 'other')
  // Échec (refus chez la plateforme…) : réessayer ou passer.
  r = recordFailure(q, T0 + 1)
  assert.equal(r.note, 'failed'); assert.equal(current(r)!.id, 1)
  assert.equal(launch(r, T0 + 2).note, null)                               // « Réessayer »
  assert.equal(skip(r, T0 + 2).note, null)
  // Retour sans passage par Callback (bouton Retour) : compte inchangé.
  q = syncQueue(q, list, true, T0 + 1)
  assert.equal(q.note, 'unchanged'); assert.equal(q.pending, null)
})

test('relecture des comptes : reconnectés ailleurs → faits, disparus → passés', () => {
  let q = launch(planReconnect(list, null, can, T0).queue!, T0)
  const fresh = list.filter(a => a.id !== 5).map(a => (a.id === 1 || a.id === 3 ? { ...a, needs_reconnect: false } : a))
  q = syncQueue(q, fresh, false, T0 + 1)
  assert.deepEqual(q.results, { 'tiktok:1': 'done', 'youtube:3': 'done', 'instagram:5': 'skipped' })
  assert.equal(q.pending, null); assert.equal(q.note, null)                // le compte attendu a été reconnecté
  assert.equal(current(q)!.id, 2)
  assert.equal(syncQueue(q, fresh, false, T0 + 2), q)                      // rien de neuf : même objet
  // Note laissée sur un compte qui a été reconnecté depuis : elle ne passe pas au suivant.
  const noted = syncQueue(launch(q, T0 + 3), list, true, T0 + 4)
  assert.equal(noted.note, 'unchanged')
  const after = syncQueue(noted, fresh.map(a => (a.id === 2 ? { ...a, needs_reconnect: false } : a)), false, T0 + 5)
  assert.equal(current(after)!.id, 7); assert.equal(after.note, null); assert.equal(shouldAutoOpen(after), true)
})

test('file gardée : relue telle quelle, oubliée si abîmée ou trop vieille', () => {
  const q = recordReturn(launch(planReconnect(list, null, can, T0).queue!, T0), 'tiktok', 1, T0)
  assert.deepEqual(parseQueue(JSON.stringify(q), T0 + 1000), q)
  assert.equal(parseQueue(JSON.stringify(q), T0 + RECONNECT_TTL + 1), null)
  assert.equal(parseQueue('{oops', T0), null)
  assert.equal(parseQueue(null, T0), null)
  assert.equal(parseQueue(JSON.stringify({ ...q, v: 2 }), T0), null)
  const dirty = parseQueue(JSON.stringify({ ...q, items: [...q.items, { platform: 'myspace', id: 1 }], results: { 'tiktok:1': 'done', 'x:1': 'done', 'tiktok:2': 'bof' }, pending: 'x:9', note: 'zz' }), T0)!
  assert.equal(dirty.items.length, 5)
  assert.deepEqual(dirty.results, { 'tiktok:1': 'done' })
  assert.equal(dirty.pending, null); assert.equal(dirty.note, null)
})

test('Threads et Facebook : à la suite d’Instagram, chacun avec sa plateforme', () => {
  const meta = [acc('facebook', 8, 'Page'), acc('threads', 9, 'Profil'), acc('instagram', 5, 'zeta'), acc('tiktok', 1, 'alpha')]
  const q = planReconnect(meta, null, can, T0).queue!
  assert.deepEqual(q.items.map(i => `${i.platform}:${i.id}`), ['tiktok:1', 'instagram:5', 'threads:9', 'facebook:8'])
  let r = launch(q, T0)
  for (const [p, id] of [['tiktok', 1], ['instagram', 5], ['threads', 9]] as const) r = recordReturn(launch(r, T0 + 1), p, id, T0 + 2)
  r = recordReturn(launch(r, T0 + 3), 'facebook', 8, T0 + 4)
  assert.equal(finished(r), true)
})

test('file : Threads et Pages Facebook après Instagram, gardés à la relecture', () => {
  const q = planReconnect([acc('facebook', 9, 'Page'), acc('threads', 8, 'Profil'), acc('instagram', 5, 'zeta')], null, can, T0).queue!
  assert.deepEqual(q.items.map(i => i.platform), ['instagram', 'threads', 'facebook'])
  assert.deepEqual(parseQueue(JSON.stringify(q), T0 + 1)!.items.map(i => `${i.platform}:${i.id}`), ['instagram:5', 'threads:8', 'facebook:9'])
})
