import { test } from 'node:test'
import assert from 'node:assert/strict'
import { commentsView, INBOX, LABELS, mainNav, type MainItem } from './home-nav.ts'

const labels = (items: MainItem[]) => items.map(i => i.label)
/** Barre du bas lue de gauche à droite, « + » compris. */
const bottom = (n: ReturnType<typeof mainNav>) => [...labels(n.left), ...(n.fab ? ['+'] : []), ...labels(n.right)]

test('maison complète : barres de Content et de Community réunies', () => {
  for (const flags of [false, true]) {
    const n = mainNav('both', flags)
    assert.deepEqual(labels(n.side), ['Planning', 'Stats', 'Commentaires'])
    assert.deepEqual(bottom(n), ['Planning', 'Stats', '+', 'Commentaires', 'Bibliothèque'])
  }
})

test('Content seul : pas de Commentaires, Brouillons dans la barre du bas', () => {
  for (const flags of [false, true]) {
    const n = mainNav('content', flags)
    assert.deepEqual(labels(n.side), ['Planning', 'Stats'])
    assert.deepEqual(bottom(n), ['Planning', 'Stats', '+', 'Bibliothèque', 'Brouillons'])
    assert.ok(![...n.side, ...n.left, ...n.right].some(i => i.to.startsWith('/commentaires')))
  }
})

test('Community seul : Boîte, Messages, Mot-clé, et Étiquettes avec les étiquettes', () => {
  const plain = mainNav('community', false)
  assert.equal(plain.fab, false)
  assert.deepEqual(labels(plain.side), ['Boîte', 'Messages', 'Mot-clé'])
  assert.deepEqual(bottom(plain), ['Boîte', 'Messages', 'Mot-clé'])
  const flagged = mainNav('community', true)
  assert.deepEqual(labels(flagged.side), ['Boîte', 'Messages', 'Mot-clé', 'Étiquettes'])
  assert.deepEqual(bottom(flagged), ['Boîte', 'Messages', 'Mot-clé', 'Étiquettes'])
  assert.deepEqual(flagged.side.filter(i => i.unread).map(i => i.label), ['Boîte'])
})

test('vue de /commentaires lue dans ?vue=', () => {
  assert.equal(commentsView(''), 'todo')
  assert.equal(commentsView('?vue=messages'), 'messages')
  assert.equal(commentsView('?vue=keyword'), 'keyword')
  assert.equal(commentsView('?vue=autre'), 'todo')
  assert.equal(commentsView('?filtre=x&vue=keyword'), 'keyword')
})

test('une seule entrée de Community active par vue, aucune sur Étiquettes', () => {
  const items = [...INBOX, LABELS]
  const active = (path: string, search: string) => items.filter(i => i.on(path, commentsView(search))).map(i => i.label)
  assert.deepEqual(active('/commentaires', ''), ['Boîte'])
  assert.deepEqual(active('/commentaires', '?vue=messages'), ['Messages'])
  assert.deepEqual(active('/commentaires', '?vue=keyword'), ['Mot-clé'])
  assert.deepEqual(active('/commentaires/etiquettes', ''), ['Étiquettes'])
  assert.deepEqual(INBOX.filter(i => i.on('/commentaires/etiquettes', 'todo')), [])
  assert.deepEqual(active('/planning', ''), [])
})

test('maison complète : Commentaires actif sur toutes ses vues et ses étiquettes', () => {
  const comments = mainNav('both', true).side.find(i => i.to === '/commentaires')!
  for (const search of ['', '?vue=messages', '?vue=keyword']) assert.ok(comments.on('/commentaires', commentsView(search)))
  assert.ok(comments.on('/commentaires/etiquettes', 'todo'))
  assert.ok(!comments.on('/planning', 'todo'))
})
