import { test } from 'node:test'
import assert from 'node:assert/strict'
import { canRevokeAll, journalDetails, revokedText } from './logic.ts'

const tr = (text: string, values?: Record<string, string | number>) =>
  text.replaceAll(/\{(\w+)\}/g, (_, k: string) => String(values?.[k] ?? `{${k}}`))

test('détails du journal : valeurs connues seulement, client et objet tels quels, durée dans la langue', () => {
  assert.equal(journalDetails({ client: 'Claude', object: 'post 12', items: 3, duration_ms: 80 }, tr, 'fr-FR'), 'Claude · post 12 · 3 éléments · 80 ms')
  assert.equal(journalDetails({ client: null, object: null, items: 1, duration_ms: 1540 }, tr, 'fr-FR'), '1 élément · 1,5 s')
  assert.equal(journalDetails({ client: null, object: null, items: null, duration_ms: null }, tr, 'fr-FR'), '')
})

test('tout révoquer : retour selon le nombre, proposé à partir de deux connexions', () => {
  assert.deepEqual(revokedText(0), ['Aucune connexion à révoquer.'])
  assert.deepEqual(revokedText(1), ['Connexion révoquée.'])
  assert.deepEqual(revokedText(4), ['{n} connexions révoquées.', { n: 4 }])
  assert.equal(canRevokeAll(1), false)
  assert.equal(canRevokeAll(2), true)
})
