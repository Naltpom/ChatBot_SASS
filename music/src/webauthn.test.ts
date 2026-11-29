import { test } from 'node:test'
import assert from 'node:assert/strict'
import { b64urlToBytes, bytesToB64url, requestOptions } from './webauthn.ts'

test('base64url : aller-retour sans remplissage, quelle que soit la longueur', () => {
  for (const n of [0, 1, 2, 3, 4, 31, 32, 33]) {
    const bytes = Uint8Array.from({ length: n }, (_, i) => (i * 73 + 250) % 256)
    const s = bytesToB64url(bytes)
    assert.ok(!/[+/=]/.test(s))
    assert.deepEqual([...b64urlToBytes(s)], [...bytes])
  }
  // vue partielle d'un tampon : seuls ses octets sont encodés
  const buf = new Uint8Array([9, 1, 2, 3, 9])
  assert.equal(bytesToB64url(buf.subarray(1, 4)), bytesToB64url(new Uint8Array([1, 2, 3])))
})

test('requestOptions : défi et identifiants des clés convertis en octets', () => {
  const o = requestOptions(JSON.stringify({ challenge: 'AQID', rpId: 'chapote.fr', timeout: 60000,
    allowCredentials: [{ id: '_-8', type: 'public-key', transports: ['internal'] }], userVerification: 'preferred' }))
  assert.deepEqual([...(o.challenge as Uint8Array)], [1, 2, 3])
  assert.equal(o.rpId, 'chapote.fr')
  const c = o.allowCredentials![0]
  assert.equal(c.type, 'public-key')
  assert.deepEqual([...(c.id as Uint8Array)], [0xff, 0xef])
  assert.deepEqual(c.transports, ['internal'])
  assert.deepEqual(requestOptions(JSON.stringify({ challenge: 'AA' })).allowCredentials, [])
})
