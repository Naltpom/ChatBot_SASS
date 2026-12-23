import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { AdminNews } from '../../../lib/admin-public-api'
import { fieldsOf, filesOf, formOf, newBlock, problemOf } from './draft.ts'

const simple: AdminNews = {
  id: 1, title: 'Titre', title_en: null, body: 'Bonjour', body_en: 'Hello', platform: 'all', published: false, date: '2026-01-02T10:00:00Z',
  state: 'draft', lead: null, lead_en: null, accent: null, cover: null, blocks: null, files: [],
}
const file = { id: 4, filename: 'a.png', size: 1, kind: 'image' as const, width: 10, height: 10, url: '/a', poster: null }

test('un texte simple s’ouvre en un bloc de texte, dans les deux langues', () => {
  const f = formOf(simple)
  assert.equal(f.blocks.length, 1)
  assert.partialDeepStrictEqual(f.blocks[0], { type: 'text', text: 'Bonjour', text_en: 'Hello' })
})

test('un brouillon du passé prend la date du jour, une nouveauté publiée garde la sienne', () => {
  const now = new Date('2026-05-05T12:00:00Z')
  assert.equal(new Date(formOf(simple, now).date).toISOString(), now.toISOString())
  assert.equal(new Date(formOf({ ...simple, published: true }, now).date).toISOString(), '2026-01-02T10:00:00.000Z')
})

test('les blocs vides et les clés de rédaction ne partent pas à l’API', () => {
  const f = { ...formOf(simple), cover: { web: 4 } }
  f.blocks.push(newBlock('media'), newBlock('heading'))
  const sent = fieldsOf(f, filesOf([file]), true)
  assert.deepEqual(sent.blocks, [{ type: 'text', text: 'Bonjour', text_en: 'Hello' }])
  assert.deepEqual(sent.cover, { web: 4 })
  assert.equal(sent.published, true)
  assert.equal(sent.title_en, null)
  assert.equal(fieldsOf(f, {}, false).cover, null)
})

test('titre, texte français et lien de bouton sont demandés', () => {
  const f = formOf(simple)
  assert.equal(problemOf(f), null)
  assert.match(problemOf({ ...f, title: ' ' }) ?? '', /titre/)
  assert.match(problemOf({ ...f, blocks: [newBlock('media')] }) ?? '', /texte/)
  const button = (href: string) => ({ ...f, blocks: [...f.blocks, { type: 'button' as const, label: 'Voir', href, key: 'x' }] })
  assert.match(problemOf(button('comptes')) ?? '', /lien/)
  assert.equal(problemOf(button('/comptes')), null)
  assert.equal(problemOf(button('https://exemple.fr')), null)
})
