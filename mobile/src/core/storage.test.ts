// FICHIER COPIÉ depuis shared/cm-core/storage.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { STORAGE_TEXTS, driveVisible, fmtBytes, isUnlimited, rotationList, storageGauge, storageState } from './storage.ts'
import type { StorageInfo } from './types.ts'

const GB = 1024 ** 3
const info = (extra: Partial<StorageInfo> = {}): StorageInfo =>
  ({ provider: 'chapote', state: 'ok', used_bytes: 0, quota_bytes: null, unlimited: true, drive_available: false, ...extra })

test('tailles lisibles en unités binaires, comme l\'API', () => {
  assert.equal(fmtBytes(9.5 * GB), '9,5 Go')
  assert.equal(fmtBytes(10 * GB), '10,0 Go')
  assert.equal(fmtBytes(80 * 1024 ** 2), '80 Mo')
  assert.equal(fmtBytes(300 * 1024 ** 2), '0,3 Go')
  assert.equal(fmtBytes(10), '1 Mo')
  assert.equal(fmtBytes(0), '0 Mo')
  assert.equal(fmtBytes(null), '0 Mo')
})

test('sans quota : place prise et phrase « sans limite » seulement si l\'API le dit', () => {
  const g = storageGauge(info({ used_bytes: 2 * GB }))
  assert.equal(g.state, 'ok')
  assert.equal(g.ratio, null)
  assert.deepEqual(g.usage, { key: '{used} utilisés', params: { used: '2,0 Go' } })
  assert.equal(g.badge, null)
  assert.equal(g.notice, 'Pendant la bêta, le stockage est sans limite pour tout ce que vous programmez.')
  assert.equal(storageGauge({ used_bytes: 0, quota_bytes: null }).notice, null)   // unlimited non annoncé
  assert.equal(isUnlimited({ used_bytes: 0, quota_bytes: null }), true)
  assert.equal(isUnlimited({ used_bytes: 0, quota_bytes: 10 * GB }), false)
})

test('quota 10 Go, 9,5 Go utilisés : presque plein, jauge et médias qui partiraient en premier', () => {
  const s = info({
    state: 'almost_full', used_bytes: 9.5 * GB, quota_bytes: 10 * GB, unlimited: false,
    rotation_next: [
      { post_id: 12, title: 'Récap de novembre', at: '2026-11-20T10:00:00Z', bytes: 400 * 1024 ** 2 },
      { post_id: 5, title: '  ', at: '2026-11-02T08:00:00Z', bytes: 1.2 * GB },
      { post_id: 9, title: 'Concert', at: '2026-11-10T19:00:00Z', bytes: 2 * GB },
    ],
  })
  const g = storageGauge(s)
  assert.equal(g.state, 'almost_full')
  assert.equal(g.badge, 'Presque plein')
  assert.equal(g.ratio, 0.95)
  assert.deepEqual(g.usage, { key: '{used} utilisés sur {quota}', params: { used: '9,5 Go', quota: '10,0 Go' } })
  assert.equal(g.notice, null)
  const list = rotationList(s)
  assert.ok(list)
  assert.equal(list.title, 'Si la place manque, ces médias partiront en premier')
  assert.deepEqual(list.rows.map(r => [r.postId, r.title, r.at]), [
    [5, 'Publication sans titre', '2026-11-02T08:00:00Z'], [9, 'Concert', '2026-11-10T19:00:00Z'], [12, 'Récap de novembre', '2026-11-20T10:00:00Z']])
  assert.equal(list.rows[0].untitled, true)
  assert.equal(list.rows[0].size, '1,2 Go')
  assert.equal(rotationList(s, 1)?.rows.length, 1)
})

test('état calculé quand l\'API ne le donne pas ; liste seulement si la place manque', () => {
  assert.equal(storageState({ used_bytes: 9.5 * GB, quota_bytes: 10 * GB, unlimited: false }), 'almost_full')
  assert.equal(storageState({ used_bytes: 10 * GB, quota_bytes: 10 * GB, unlimited: false }), 'full')
  assert.equal(storageState({ used_bytes: 5 * GB, quota_bytes: 10 * GB, unlimited: false }), 'ok')
  assert.equal(storageState({ used_bytes: 50 * GB, quota_bytes: null }), 'ok')
  assert.equal(storageGauge({ used_bytes: 12 * GB, quota_bytes: 10 * GB, unlimited: false }).ratio, 1)
  assert.equal(storageGauge({ used_bytes: 12 * GB, quota_bytes: 10 * GB, unlimited: false }).badge, 'Plein')
  const candidates = [{ post_id: 1, title: 'A', at: '2026-11-01T00:00:00Z', bytes: GB }]
  assert.equal(rotationList(info({ used_bytes: 5 * GB, quota_bytes: 10 * GB, unlimited: false, rotation_next: candidates })), null)
  assert.equal(rotationList(info({ state: 'full', used_bytes: 10 * GB, quota_bytes: 10 * GB, unlimited: false })), null)
  assert.equal(rotationList(info({ used_bytes: 50 * GB, rotation_next: candidates })), null)
})

test('options Google Drive : seulement pour un tiroir qui en a déjà relié un', () => {
  assert.equal(driveVisible(info()), false)
  assert.equal(driveVisible(info({ drive_available: true })), true)
  assert.equal(driveVisible({}), true)                       // serveur qui ne connaît que le Drive
  assert.equal(driveVisible(null), false)
})

test('textes : clés françaises sans doublon', () => {
  assert.equal(new Set(STORAGE_TEXTS).size, STORAGE_TEXTS.length)
  assert.ok(STORAGE_TEXTS.includes('Pendant la bêta, le stockage est sans limite pour tout ce que vous programmez.'))
})
