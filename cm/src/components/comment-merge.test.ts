import { test } from 'node:test'
import assert from 'node:assert/strict'
import { keepListFields, type MergeableComment } from './comment-merge.ts'

const base: MergeableComment = { status: 'new', private_replied_at: null, reply_mode: null }

test('keepListFields : message rendu et références manquantes de « À contacter » gardés après un changement d’étiquettes', () => {
  const prev = { ...base, message: 'Hi nathan, here: https://music.chapote.fr/x', missing_refs: [] }
  const next = { ...base, reply_mode: null }
  const out = keepListFields(prev, next)
  assert.equal(out.message, 'Hi nathan, here: https://music.chapote.fr/x')
  assert.deepEqual(out.missing_refs, [])
  const blocked = keepListFields({ ...base, message: null, missing_refs: ['url_music'] }, { ...base })
  assert.equal(blocked.message, null)
  assert.deepEqual(blocked.missing_refs, ['url_music'])
})

test('keepListFields : la réponse du serveur l’emporte quand elle porte le champ', () => {
  const out = keepListFields({ ...base, message: 'ancien', video_refs: { url_music: 'a' } }, { ...base, message: 'nouveau', video_refs: {} })
  assert.equal(out.message, 'nouveau')
  assert.deepEqual(out.video_refs, {})
})

test('keepListFields : état du mot-clé et références de la publication gardés si le commentaire n’a pas changé', () => {
  const prev = { ...base, keyword: { rule_id: 3, state: 'will_send' }, video_refs: { url_music: 'https://x' } }
  const out = keepListFields(prev, { ...base })
  assert.deepEqual(out.keyword, { rule_id: 3, state: 'will_send' })
  assert.deepEqual(out.video_refs, { url_music: 'https://x' })
})

test('keepListFields : état du mot-clé abandonné (périmé) après une réponse privée, un statut ou un mode de réponse changés', () => {
  const prev = { ...base, keyword: { rule_id: 3, state: 'will_send' }, video_refs: { url_music: 'https://x' } }
  assert.equal(keepListFields(prev, { ...base, private_replied_at: '2026-12-02T10:00:00Z' }).keyword, undefined)
  assert.equal(keepListFields(prev, { ...base, status: 'contacted' }).keyword, undefined)
  assert.equal(keepListFields(prev, { ...base, reply_mode: 'never' }).keyword, undefined)
  // Les références de la publication, elles, ne dépendent pas du commentaire.
  assert.deepEqual(keepListFields(prev, { ...base, status: 'contacted' }).video_refs, { url_music: 'https://x' })
})
