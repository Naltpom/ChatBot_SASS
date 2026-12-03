// FICHIER COPIÉ depuis shared/cm-core/library.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ASSET_SORTS, assetBadge, assetNaturalOrder, sourceLine } from './library.ts'
import { fill, type Translate } from './i18n.ts'

const en: Translate = (s, vars) => `EN:${fill(s, vars)}`

test('pastille : publiée avant programmée, puis réserve, en attente, sinon nouvelle', () => {
  assert.deepEqual(assetBadge({ published: 1, scheduled: 2, kind: null }, fill), { label: 'Publiée', fresh: false })
  assert.equal(assetBadge({ published: 0, scheduled: 0, kind: 'published' }, fill).label, 'Publiée')
  assert.equal(assetBadge({ published: 0, scheduled: 1, kind: null }, fill).label, 'Programmée')
  assert.equal(assetBadge({ published: 0, scheduled: 0, kind: 'routine' }, fill).label, 'Programmée')
  assert.equal(assetBadge({ published: 0, scheduled: 0, kind: 'reserve' }, fill).label, 'Réserve')
  assert.equal(assetBadge({ published: 0, scheduled: 0, kind: 'waiting' }, fill).label, 'En attente')
  assert.deepEqual(assetBadge({ published: 0, scheduled: 0, kind: null }, fill), { label: 'Nouvelle', fresh: true })
  assert.equal(assetBadge({ published: 0, scheduled: 0, kind: null }, en).label, 'EN:Nouvelle')
})

test('ligne d’un dossier Drive : nombre de vidéos, à publier, rôle, archivage', () => {
  assert.equal(sourceLine({ videos: 1, new: 0, role: 'reader', can_upload: null }, fill), '1 vidéo · Lecteur')
  assert.equal(sourceLine({ videos: 4, new: 2, role: 'writer', can_upload: false }, fill), '4 vidéos · 2 à publier · Éditeur · dépôt de fichiers refusé par Google')
  assert.equal(sourceLine({ videos: 0, new: 0, role: 'writer', can_upload: true }, fill), '0 vidéo · Éditeur · archivage direct')
  assert.equal(sourceLine({ videos: 2, new: 0, role: 'reader', can_upload: null }, en), 'EN:2 vidéos · EN:Lecteur')
})

test('tris : nom de A à Z, le reste décroissant', () => {
  assert.deepEqual(ASSET_SORTS.map(([v]) => v), ['recent', 'name', 'duration', 'size'])
  assert.equal(assetNaturalOrder('name'), 'asc')
  for (const s of ['recent', 'duration', 'size'] as const) assert.equal(assetNaturalOrder(s), 'desc')
})
