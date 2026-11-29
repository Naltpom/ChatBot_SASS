import { test } from 'node:test'
import assert from 'node:assert/strict'
import { newsBlocks, newsHref, spans } from './news-logic.ts'

test('texte d’une nouveauté : paragraphes, puces, titres en gras', () => {
  const b = newsBlocks('Invitez par lien.\nIl rejoint en un clic.\n\n- Valable 7 jours\n* Révocable\n1. Partage\n\n## Et aussi\nFin')
  assert.deepEqual(b.map(x => [x.kind, x.spans.map(s => s.text).join('')]), [
    ['p', 'Invitez par lien. Il rejoint en un clic.'], ['li', 'Valable 7 jours'], ['li', 'Révocable'], ['li', 'Partage'],
    ['p', 'Et aussi'], ['p', 'Fin'],
  ])
  assert.equal(b[4].spans[0].bold, true)
  assert.deepEqual(newsBlocks('\n\n'), [])
})

test('gras et liens dans une ligne ; le reste reste du texte', () => {
  assert.deepEqual(spans('Ouvrez **Partage** puis [le lien](/partage) !'), [
    { text: 'Ouvrez ' }, { text: 'Partage', bold: true }, { text: ' puis ' }, { text: 'le lien', href: '/partage' }, { text: ' !' },
  ])
  assert.deepEqual(spans('_italique_ et `code`'), [{ text: '_italique_ et `code`' }])
})

test('liens : chemins du site et adresses https seulement', () => {
  assert.equal(newsHref('/partage', 'https://cm.chapote.fr/'), 'https://cm.chapote.fr/partage')
  assert.equal(newsHref('https://chapote.fr/aide', 'https://cm.chapote.fr'), 'https://chapote.fr/aide')
  assert.equal(newsHref('//evil.example', 'https://cm.chapote.fr'), null)
  assert.equal(newsHref('javascript:alert(1)', 'https://cm.chapote.fr'), null)
})
