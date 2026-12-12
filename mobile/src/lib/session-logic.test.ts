import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { appReturnUrl, base64url, errorInfo, errorMessage, isChallenge, isPreviewBuild, normalizePair, normalizeSel, pairCodeAsked, parseReturn, PREVIEW_APP_ID, selectionDrawer, sessionIsFresh } from './session-logic.ts'

test('base64url matches Node for every padding length', () => {
  for (let n = 0; n < 70; n++) {
    const bytes = new Uint8Array(Array.from({ length: n }, (_, i) => (i * 37 + n) % 256))
    assert.equal(base64url(bytes), Buffer.from(bytes).toString('base64url'))
  }
})

test('PKCE challenge is base64url(sha256(verifier)) on 43 chars', () => {
  const verifier = base64url(new Uint8Array(48).fill(7))
  const challenge = base64url(new Uint8Array(createHash('sha256').update(verifier).digest()))
  assert.equal(challenge.length, 43)
  assert.match(challenge, /^[A-Za-z0-9_-]{43}$/)
})

test('session is refreshed one minute before it ends', () => {
  assert.equal(sessionIsFresh(1_000_000, 1_000_000 - 120_000), true)
  assert.equal(sessionIsFresh(1_000_000, 1_000_000 - 30_000), false)
})

test('error messages from the API', () => {
  assert.equal(errorMessage(404, { detail: 'Compte introuvable' }).message, 'Compte introuvable')
  const taken = errorMessage(409, { detail: { message: 'Déjà connecté', code: 'account_taken' } })
  assert.equal(taken.message, 'Déjà connecté')
  assert.equal(taken.data?.code, 'account_taken')
  assert.equal(errorMessage(422, { detail: [{ msg: 'trop long' }] }).message, 'Champ invalide : trop long')
  assert.equal(errorMessage(502, null).message, 'Le serveur ne répond pas : réessayez dans un moment.')
  assert.equal(errorMessage(429, 'x').message, 'Trop de tentatives : réessayez dans un moment.')
})

test('message d’erreur : corps sans détail exploitable', () => {
  const cases: [number, unknown, string][] = [
    [409, 'texte', 'Erreur 409'],
    [400, [{ msg: 'a' }], 'Erreur 400'],
    [404, null, 'Erreur 404'],
    [409, { detail: { code: 'account_taken' } }, 'Erreur 409'],
    [409, { detail: { message: '', code: 'x' } }, 'Erreur 409'],
    [409, { message: 'Refusé' }, 'Refusé'],
    [0, undefined, 'Connexion impossible : vérifiez votre réseau.'],
  ]
  for (const [status, body, message] of cases) assert.deepEqual(errorMessage(status, body), { message, data: undefined })
  const detail = { message: 'Déjà connecté', code: 'account_taken', claim_token: 'c' }
  assert.equal(errorMessage(409, { detail }).data, detail)
})

// Même forme que ApiError de lib/http.ts, qui ne se charge pas hors du téléphone (modules natifs).
class ApiErrorLike extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

test('errorInfo : mêmes valeurs que e?.message, e?.status et e?.code, sans instanceof', () => {
  const cases: [unknown, string | undefined, number | undefined, unknown][] = [
    [new Error('x'), 'x', undefined, undefined],
    [new ApiErrorLike(409, 'm'), 'm', 409, undefined],
    [Object.assign(new Error('DEVELOPER_ERROR'), { code: 10 }), 'DEVELOPER_ERROR', undefined, 10],
    [{ code: '10' }, undefined, undefined, '10'],
    [{ message: 'm', status: 401 }, 'm', 401, undefined],
    [{ message: '' }, '', undefined, undefined],
    [{}, undefined, undefined, undefined],
    ['texte', undefined, undefined, undefined],
    [42, undefined, undefined, undefined],
    [null, undefined, undefined, undefined],
    [undefined, undefined, undefined, undefined],
  ]
  for (const [e, message, status, code] of cases) {
    const info = errorInfo(e)
    assert.equal(info.message, message)
    assert.equal(info.status, status)
    assert.equal(info.code, code)
  }
  assert.equal(errorInfo(Object.assign(() => {}, { status: 403 })).status, 403)
  // Un statut qui n'est pas un nombre n'égale aucun des statuts que comparent les écrans.
  assert.equal(errorInfo({ status: '409' }).status !== 409, true)
})

test('errorInfo : tests des écrans (statut, repli du message, refus de Google)', () => {
  const values: unknown[] = [new Error('x'), new ApiErrorLike(409, 'm'), new ApiErrorLike(401, 'a'), new ApiErrorLike(404, 'n'), { message: 'm', status: 401 },
    { message: '' }, {}, 'texte', 42, null, undefined]
  assert.deepEqual(values.map(e => errorInfo(e).status !== 409), [true, false, true, true, true, true, true, true, true, true, true])
  assert.deepEqual(values.map(e => errorInfo(e).status === 401), [false, false, true, false, true, false, false, false, false, false, false])
  assert.deepEqual(values.map(e => errorInfo(e).status !== 404), [true, true, true, false, true, true, true, true, true, true, true])
  assert.deepEqual(values.map(e => errorInfo(e).message || 'repli'), ['x', 'm', 'a', 'n', 'm', 'repli', 'repli', 'repli', 'repli', 'repli', 'repli'])
  const developer = (e: unknown) => {
    const { code, message } = errorInfo(e)
    return String(code ?? '').includes('DEVELOPER') || String(message ?? '').includes('DEVELOPER_ERROR') || code === 10 || code === '10'
  }
  for (const e of [Object.assign(new Error('DEVELOPER_ERROR'), { code: 10 }), { code: '10' }, { code: 'DEVELOPER_ERROR' }, new Error('DEVELOPER_ERROR: signature')]) {
    assert.equal(developer(e), true)
  }
  for (const e of [new Error('x'), { code: 12 }, {}, 'DEVELOPER_ERROR', 42, null, undefined]) assert.equal(developer(e), false)
})

test('return link parsing', () => {
  assert.deepEqual(parseReturn('chapotecm://auth?code=a.b.c&state=xy%2Bz'), { code: 'a.b.c', state: 'xy+z' })
  assert.deepEqual(parseReturn('exp://192.168.1.2:8081/--/auth?state=s&code=k#frag'), { code: 'k', state: 's' })
  assert.deepEqual(parseReturn('chapotecm://auth'), { code: null, state: null })
})

test('2FA challenge vs signed-in user (twofa_required: false)', () => {
  assert.equal(isChallenge({ id: 1, email: 'a@t.dev', twofa_required: false }), false)
  assert.equal(isChallenge({ twofa_required: true, challenge: 'c', methods: { totp: true, passkey: false, recovery: true } }), true)
  assert.equal(isChallenge(null), false)
})

test('sélection gardée avant la fusion : le groupe reste, les anciens espaces redeviennent « Tous »', () => {
  assert.deepEqual(normalizeSel(['org:3/group:7']), ['group:7'])
  assert.deepEqual(normalizeSel(['org:3/group:7', 'group:7', 'group:9']), ['group:7', 'group:9'])
  assert.deepEqual(normalizeSel(['perso']), ['all'])
  assert.deepEqual(normalizeSel(['org:-16']), ['all'])
  assert.deepEqual(normalizeSel(['org:3', 'group:2']), ['group:2'])
  assert.deepEqual(normalizeSel(['acc:tiktok:7']), ['acc:tiktok:7'])
  assert.deepEqual(normalizeSel([42, null]), ['all'])
})

test('tiroir des écritures : celui de la sélection, sinon le mien', () => {
  const accounts = [{ platform: 'tiktok', id: 7, org_id: -3 }, { platform: 'instagram', id: 9, org_id: -16 }, { platform: 'threads', id: 1, org_id: null }]
  const groups = [{ id: 2, org_id: -3 }, { id: 5, org_id: -16 }]
  assert.equal(selectionDrawer(['all'], accounts, groups), null)
  assert.equal(selectionDrawer(['acc:instagram:9'], accounts, groups), -16)
  assert.equal(selectionDrawer(['group:2', 'acc:tiktok:7'], accounts, groups), -3)
  assert.equal(selectionDrawer(['acc:threads:1'], accounts, groups), null)
  // Plusieurs tiroirs mélangés, ou un groupe inconnu : le mien.
  assert.equal(selectionDrawer(['group:2', 'group:5'], accounts, groups), null)
  assert.equal(selectionDrawer(['group:99'], accounts, groups), null)
})

test('lien de retour : schéma de la build installée, production par défaut', () => {
  assert.equal(appReturnUrl('fr.chapote.cm', 'auth'), 'chapotecm://auth')
  assert.equal(appReturnUrl(PREVIEW_APP_ID, 'auth'), 'chapotecmpreview://auth')
  for (const other of [undefined, null, '', 'host.exp.Exponent', 'fr.chapote.cm.preview.x']) {
    assert.equal(appReturnUrl(other, 'auth'), 'chapotecm://auth')
  }
  assert.deepEqual(parseReturn(appReturnUrl(PREVIEW_APP_ID, 'auth') + '?code=c&state=s'), { code: 'c', state: 's' })
})

test('préversion reconnue par son identifiant natif seulement', () => {
  assert.equal(isPreviewBuild(PREVIEW_APP_ID), true)
  for (const other of [undefined, null, '', 'fr.chapote.cm', 'host.exp.Exponent']) assert.equal(isPreviewBuild(other), false)
})

test('code de liaison : demandé par l’API, tapé avec espaces ou tiret', () => {
  assert.equal(pairCodeAsked({ status: 403, data: { code: 'pair_required', message: 'x' } }), true)
  assert.equal(pairCodeAsked({ status: 403, data: { code: 'pair_wrong', message: 'x' } }), false)
  assert.equal(pairCodeAsked({ status: 404 }), false)
  assert.equal(pairCodeAsked(null), false)
  assert.equal(normalizePair(' k7p-2qx '), 'K7P2QX')
  assert.equal(normalizePair('abc def ghi'), 'ABCDEF')
})
