// Menu des cartes du planning, côté site : DELETE avec les cibles confirmées, identité d'une carte d'un jour à
// l'autre, nature d'une carte venue d'une vidéo relevée. Complète planning-menu.test.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cardKey, execWith, kindMarkOf } from './planning-menu.ts'

test('exec : DELETE /posts reçoit les cibles confirmées (aucune si l’étape n’en dit rien)', async () => {
  const calls: string[] = []
  const exec = execWith({
    cancelTarget: async () => {}, publishNow: async () => {}, publishedByHand: async () => {},
    deletePost: async (id, only) => { calls.push(`${id}:${only?.join(',') ?? 'tout'}`) },
    holdPost: async () => {},
  })
  await exec({ op: 'deletePost', id: 7, targets: [1, 2] })
  await exec({ op: 'deletePost', id: 8 })
  assert.deepEqual(calls, ['7:1,2', '8:'])
})

test('carte : une même publication sur deux jours donne deux cartes distinctes', () => {
  const monday = { key: 'p123', at: '2026-12-07T09:00:00Z' }
  const tuesday = { key: 'p123', at: '2026-12-08T18:30:00Z' }
  assert.notEqual(cardKey(monday), cardKey(tuesday))
  assert.equal(cardKey(monday), cardKey({ ...monday }))
})

test('nature : aussi sur une vidéo relevée d’une publication Chapote (cible remplacée par la vidéo)', () => {
  assert.deepEqual(kindMarkOf([{ kind: 'video', post_kind: 'image' }]), { kind: 'image', badge: 'Image', n: null })
  assert.equal(kindMarkOf([{ kind: 'video' }]), null)
})
