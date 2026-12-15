import { test } from 'node:test'
import assert from 'node:assert/strict'
import { appleCancelled, prepareAppleRequest, readAppleResponse, toHex } from './apple.ts'

test('the nonce sent to Apple is the SHA-256 of the raw one', async () => {
  const r = await prepareAppleRequest()
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(r.rawNonce)))
  assert.equal(r.hashedNonce, toHex(digest))
  assert.match(r.state, /^[0-9a-f]{32}$/)
})

test('Apple response: token, name on first consent, state checked', () => {
  const ok = { authorization: { id_token: 't', code: 'c', state: 's' }, user: { name: { firstName: 'Ana', lastName: 'Lima' } } }
  assert.deepEqual(readAppleResponse(ok, 's'), { idToken: 't', name: 'Ana Lima', code: 'c' })
  assert.deepEqual(readAppleResponse({ authorization: { id_token: 't', state: 's' } }, 's'), { idToken: 't', name: null, code: null })
  assert.equal(readAppleResponse(ok, 'other'), null)
  assert.equal(readAppleResponse({}, 's'), null)
  assert.ok(appleCancelled({ error: 'popup_closed_by_user' }) && !appleCancelled(new Error('x')))
})
