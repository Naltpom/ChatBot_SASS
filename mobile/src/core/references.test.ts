// FICHIER COPIÉ depuis shared/cm-core/references.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  agentActionLabel, agentBy, insertKey, keywordState, placeholders, refChanges, refKeyError, refKeysOf, refValueError, unknownRefs,
} from './references.ts'

test('clés citées : dans l’ordre, sans doublon ; {pseudo} n’est pas une référence', () => {
  const texts = ['Salut {pseudo}, la partition : {url_music}', null, 'Encore {url_music} et {Majuscule} {x}', '{lien_2}']
  assert.deepEqual(placeholders(texts), ['pseudo', 'url_music', 'lien_2'])
  assert.deepEqual(refKeysOf(texts), ['url_music', 'lien_2'])
  assert.deepEqual(unknownRefs(texts, ['url_music']), ['lien_2'])
  assert.deepEqual(unknownRefs(['{pseudo} merci'], []), [])
})

test('clé et valeur : mêmes règles que le serveur', () => {
  assert.equal(refKeyError('url_music'), null)
  assert.equal(refKeyError(' URL_music '), null)
  assert.equal(refKeyError('pseudo'), 'reserved')
  assert.equal(refKeyError('1abc'), 'invalid')
  assert.equal(refKeyError('a'), 'invalid')
  assert.equal(refKeyError('a-b'), 'invalid')
  assert.equal(refValueError('url', ''), null)
  assert.equal(refValueError('url', 'https://music.chapote.fr/s/x?i=piano'), null)
  assert.equal(refValueError('url', 'http://x.fr'), 'not_url')
  assert.equal(refValueError('url', 'https://x.fr/a b'), 'not_url')
  assert.equal(refValueError('text', 'n’importe quoi'), null)
  assert.equal(refValueError('text', 'x'.repeat(1001)), 'too_long')
})

test('valeurs à envoyer : seulement les changements, vide = effacer', () => {
  assert.deepEqual(refChanges({ a: 'x', b: 'y' }, { a: 'x ', b: '', c: ' z ' }), { b: null, c: 'z' })
  assert.deepEqual(refChanges({}, { a: '' }), {})
})

test('insertion d’une clé au curseur', () => {
  assert.deepEqual(insertKey('Lien : ', 7, 7, 'url_music'), { text: 'Lien : {url_music}', caret: 18 })
  assert.deepEqual(insertKey('abc', 1, 2, 'pseudo'), { text: 'a{pseudo}c', caret: 9 })
  assert.deepEqual(insertKey('abc', 99, 99, 'k1'), { text: 'abc{k1}', caret: 7 })
})

test('état d’un commentaire pour une règle', () => {
  assert.deepEqual(keywordState('will_send'), { kind: 'will_send', detail: null })
  assert.deepEqual(keywordState('missing_reference:url_music'), { kind: 'missing_reference', detail: 'url_music' })
  assert.deepEqual(keywordState('failed:Message refusé: 24 h'), { kind: 'failed', detail: 'Message refusé: 24 h' })
  assert.deepEqual(keywordState('nouveau'), { kind: 'unknown', detail: null })
  assert.deepEqual(keywordState(null), { kind: 'unknown', detail: null })
})

test('« Traité MCP » : action et auteur', () => {
  assert.equal(agentActionLabel('private_replied'), 'réponse privée')
  assert.equal(agentActionLabel('skipped'), 'rien à faire')
  assert.equal(agentActionLabel('autre'), null)
  assert.equal(agentActionLabel(null), null)
  assert.equal(agentBy({ by: 'routine' }), 'routine')
  assert.equal(agentBy({ by: 'human' }), null)
  assert.equal(agentBy({ by: null }), null)
})
