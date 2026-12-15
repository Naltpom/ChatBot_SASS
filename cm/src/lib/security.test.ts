import { test } from 'node:test'
import assert from 'node:assert/strict'
import { qrMatrix, qrPath } from './lib/qr.ts'
import { b64urlToBytes, bytesToB64url, creationOptions, credentialJSON, deviceName, requestOptions } from './lib/webauthn.ts'
import { configUnavailable, isAuthFlow, needsStepUp, replayAccess, sessionExpired, sessionGone, sessionOutcome } from './security-logic.ts'

// Référence : le même texte encodé par la bibliothèque `qrcode` (niveau M, masque 3).
const CHAPOTE_CM = [
  '#######.#.#.#.#######', '#.....#.#.#...#.....#', '#.###.#....##.#.###.#', '#.###.#.#.#...#.###.#', '#.###.#...#...#.###.#',
  '#.....#..##...#.....#', '#######.#.#.#.#######', '........#............', '#.##.###..#...#..#.##', '.##.##...#..#..##...#',
  '#.#.#.#####.#.#..#.##', '.#.......##.#..###..#', '#.##.##..###.........', '........#.....#.##..#', '#######.#.#...####...',
  '#.....#.#.####.#.##.#', '#.###.#..#.#..##..#..', '#.###.#.##....##...#.', '#.###.#.##.#.#....#..', '#.....#....##.###...#',
  '#######.##.###.#..#..',
]

test('QR code : identique à la bibliothèque de référence, version selon la longueur', () => {
  assert.deepEqual(qrMatrix('Chapote CM', 3).map(r => r.map(c => (c ? '#' : '.')).join('')), CHAPOTE_CM)
  // Lien de l'application d'authentification typique : version 6 (41 × 41).
  const uri = 'otpauth://totp/Chapote:nathan.provost%40example.com?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Chapote'
  assert.equal(qrMatrix(uri).length, 41)
  assert.throws(() => qrMatrix('x'.repeat(3000)))
  const { d, size } = qrPath([[true, false], [false, true]], 1)
  assert.equal(size, 4)
  assert.equal(d, 'M1 1h1v1h-1zM2 2h1v1h-1z')
})

test('clés d’accès : base64url aller-retour et options converties pour le navigateur', () => {
  const bytes = new Uint8Array([0, 255, 250, 62, 63, 1])
  assert.equal(bytesToB64url(bytes), 'AP_6Pj8B')
  assert.deepEqual(Array.from(b64urlToBytes('AP_6Pj8B')), Array.from(bytes))
  assert.deepEqual(Array.from(b64urlToBytes('YQ')), [97])
  const create = creationOptions(JSON.stringify({
    rp: { id: 'chapote.fr', name: 'Chapote' }, user: { id: 'MTI', name: 'a@b.fr', displayName: 'A' }, challenge: 'AP_6Pj8B',
    pubKeyCredParams: [{ type: 'public-key', alg: -7 }], excludeCredentials: [{ id: 'YQ', type: 'public-key' }],
  }))
  assert.equal(new TextDecoder().decode(create.user.id as Uint8Array), '12')
  const excluded = create.excludeCredentials
  assert.ok(excluded)
  assert.deepEqual(Array.from(excluded[0].id as Uint8Array), [97])
  assert.equal(create.rp.id, 'chapote.fr')
  const get = requestOptions(JSON.stringify({ challenge: 'YQ', rpId: 'chapote.fr', allowCredentials: [], userVerification: 'required' }))
  assert.deepEqual(get.allowCredentials, [])
  assert.equal(get.userVerification, 'required')
})

test('clés d’accès : réponse du navigateur envoyée en JSON', () => {
  const buf = (...b: number[]) => new Uint8Array(b).buffer
  const assertion = credentialJSON({
    id: 'YQ', rawId: buf(97), type: 'public-key', authenticatorAttachment: 'platform',
    getClientExtensionResults: () => ({}),
    response: { clientDataJSON: buf(1), authenticatorData: buf(2), signature: buf(3), userHandle: null },
  } as unknown as PublicKeyCredential)
  assert.deepEqual(assertion, {
    id: 'YQ', rawId: 'YQ', type: 'public-key', authenticatorAttachment: 'platform', clientExtensionResults: {},
    response: { clientDataJSON: 'AQ', authenticatorData: 'Ag', signature: 'Aw', userHandle: null },
  })
  const created = credentialJSON({
    id: 'YQ', rawId: buf(97), type: 'public-key', authenticatorAttachment: null, getClientExtensionResults: () => ({}),
    response: { clientDataJSON: buf(1), attestationObject: buf(4), getTransports: () => ['internal'] },
  } as unknown as PublicKeyCredential)
  assert.deepEqual(created.response, { clientDataJSON: 'AQ', attestationObject: 'BA', transports: ['internal'] })
  assert.equal(created.authenticatorAttachment, undefined)
})

test('nom proposé pour une nouvelle clé', () => {
  assert.equal(deviceName('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131'), 'Windows')
  assert.equal(deviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X)'), 'iPhone')
  assert.equal(deviceName('Mozilla/5.0 (Linux; Android 14; Pixel 8)'), 'Android')
  assert.equal(deviceName('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_1)'), 'Mac')
  assert.equal(deviceName(''), '')
})

test('session perdue : seulement hors des étapes de connexion', () => {
  for (const p of ['/api/auth/login', '/api/auth/google', '/api/auth/apple', '/api/auth/me', '/api/auth/me?optional=true', '/api/auth/logout', '/api/auth/logout-all', '/api/auth/register',
    '/api/auth/2fa/login/totp', '/api/auth/2fa/login/webauthn/complete', '/api/auth/2fa/passkey/complete', '/api/auth/password/reset',
    '/api/auth/verify-email/confirm'])
    assert.equal(isAuthFlow(p), true, p)
  for (const p of ['/api/cm/posts?x=1', '/api/auth/sessions', '/api/auth/2fa/status', '/api/auth/password', '/api/auth/me/extra', '/api/auth/apple-x',
    '/api/auth/verify-email/request', '/api/auth/verify-email/confirm-x'])
    assert.equal(isAuthFlow(p), false, p)
})

test('session expirée : jamais pendant un départ voulu (déconnexion, compte supprimé)', () => {
  assert.equal(sessionExpired(true, false), true)
  assert.equal(sessionExpired(true, true), false)
  assert.equal(sessionExpired(false, false), false)
  assert.equal(sessionExpired(false, true), false)
})

test('lecture de la session : seul un 401 veut dire « plus connecté »', () => {
  assert.equal(sessionGone({ status: 401, message: 'Non connecté' }), true)
  for (const status of [0, 403, 500, 502, 503, 504]) assert.equal(sessionGone({ status, message: 'x' }), false, String(status))
  assert.equal(sessionGone(new Error('x')), false)
  assert.equal(sessionGone(new TypeError('Failed to fetch')), false)
  assert.equal(sessionGone(null), false)
  assert.equal(sessionGone(undefined), false)
})

test('relecture de la session : 401 sur /me, /config ou /spaces = déconnecté, autre erreur = session gardée', () => {
  const ok = <T,>(value: T) => ({ status: 'fulfilled' as const, value })
  const ko = (status: number) => ({ status: 'rejected' as const, reason: { status, message: 'x' } })
  const me = ok({ id: 1 })
  assert.deepEqual(sessionOutcome(ko(401)), { status: 'signedOut' })
  assert.deepEqual(sessionOutcome(me, ko(401), ok([])), { status: 'signedOut' })
  assert.deepEqual(sessionOutcome(me, ok({ apps: {} }), ko(401)), { status: 'signedOut' })
  for (const status of [0, 403, 500, 502, 503, 504]) assert.deepEqual(sessionOutcome(ko(status)), { status: 'unknown' }, String(status))
  assert.deepEqual(sessionOutcome({ status: 'rejected', reason: new TypeError('Failed to fetch') }), { status: 'unknown' })
  assert.deepEqual(sessionOutcome(me), { status: 'signedIn', config: undefined, configFailed: false, spaces: undefined })
  assert.deepEqual(sessionOutcome(me, ok({ apps: {} }), ok([{ org_id: null }])),
    { status: 'signedIn', config: { apps: {} }, configFailed: false, spaces: [{ org_id: null }] })
  for (const status of [0, 403, 500, 503])
    assert.deepEqual(sessionOutcome(me, ko(status), ok([])), { status: 'signedIn', config: undefined, configFailed: true, spaces: [] }, String(status))
  assert.deepEqual(sessionOutcome(me, ok({ apps: {} }), ko(500)), { status: 'signedIn', config: { apps: {} }, configFailed: false, spaces: undefined })
})

test('config illisible : message seulement sans config connue', () => {
  assert.equal(configUnavailable(true, null), true)
  assert.equal(configUnavailable(true, { apps: {} }), false)
  assert.equal(configUnavailable(false, null), false)
  assert.equal(configUnavailable(false, { apps: {} }), false)
})

test('signal X-Cm-Access pendant une relecture : une seule relecture de plus, s’il contredit l’accès lu', () => {
  assert.equal(replayAccess('maintenance', 'ok', false), true)
  assert.equal(replayAccess('waitlist', null, false), true)
  assert.equal(replayAccess('maintenance', 'maintenance', false), false)
  assert.equal(replayAccess(null, 'ok', false), false)
  assert.equal(replayAccess(undefined, 'ok', false), false)
  assert.equal(replayAccess('maintenance', 'ok', true), false)
})

test('re-vérification demandée par l’API', () => {
  assert.equal(needsStepUp({ status: 403, message: 'twofa_session_required' }), true)
  assert.equal(needsStepUp({ status: 403, message: 'Accès refusé' }), false)
  assert.equal(needsStepUp({ status: 401, message: 'twofa_session_required' }), false)
  assert.equal(needsStepUp(new Error('x')), false)
  assert.equal(needsStepUp(null), false)
})
