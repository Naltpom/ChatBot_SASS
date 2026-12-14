import { test } from 'node:test'
import assert from 'node:assert/strict'
import { tokenRequestId } from './assistant-logic.ts'

const BASE = 'https://cm.chapote.fr/assistant'
const ask = JSON.stringify({ kind: 'token', id: 'r1' })

test('jeton « mes données » : seulement pour la page de l’assistant', () => {
  assert.equal(tokenRequestId(ask, BASE, BASE), 'r1')
  assert.equal(tokenRequestId(ask, `${BASE}#x`, BASE), 'r1')
  for (const url of [undefined, '', 'https://chapote.fr/widget-frame', 'https://challenges.cloudflare.com/x', 'about:blank',
    'https://cm.chapote.fr/assistantx', 'https://cm.chapote.fr.evil.test/assistant', 'https://evil.test/?u=https://cm.chapote.fr/assistant'])
    assert.equal(tokenRequestId(ask, url, BASE), null, String(url))
})

test('jeton « mes données » : message illisible ou d’un autre type ignoré', () => {
  for (const data of ['pas du json', 'null', '{"kind":"autre","id":"r1"}', '{"kind":"token","id":3}', '"token"'])
    assert.equal(tokenRequestId(data, BASE, BASE), null, data)
})
