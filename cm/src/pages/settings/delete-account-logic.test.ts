import { test } from 'node:test'
import assert from 'node:assert/strict'
import { deletionFailure, sendWhileLeaving } from './delete-account-logic.ts'

const t = (key: string, params?: Record<string, string | number>) =>
  key.replaceAll(/\{(\w+)\}/g, (_, k: string) => String(params?.[k] ?? `{${k}}`))

test('réseau, route inconnue ou panne : lien mailto prérempli et adresse à écrire', () => {
  for (const status of [0, 404, 405, 500, 503]) {
    const f = deletionFailure({ status, message: 'Erreur' }, 'ana@exemple.fr', t)
    assert.equal(f.kind, 'mailto', `statut ${status}`)
    if (f.kind !== 'mailto') continue
    assert.equal(f.text, 'Écrivez à rgpd@chapote.fr depuis ana@exemple.fr.')
    assert.match(f.href, /^mailto:rgpd@chapote\.fr\?subject=/)
    assert.ok(decodeURIComponent(f.href).includes('Compte : ana@exemple.fr'))
  }
})

test('erreur sans statut levée par la re-vérification : son message, pas de mailto', () => {
  assert.deepEqual(deletionFailure(new Error('Activez d’abord la vérification en deux étapes.'), 'ana@exemple.fr', t),
    { kind: 'message', text: 'Activez d’abord la vérification en deux étapes.' })
})

test('session expirée (401) : phrase qui dit de se reconnecter, pas de mailto', () => {
  assert.deepEqual(deletionFailure({ status: 401, message: 'Not authenticated' }, 'ana@exemple.fr', t),
    { kind: 'message', text: 'Votre session a expiré : reconnectez-vous puis recommencez.' })
})

test('refus du serveur (403, 409, 429) : son message, pas de mailto', () => {
  const cases = [
    { status: 403, message: 'Mot de passe incorrect.', data: { code: 'reauth_failed', message: 'Mot de passe incorrect.' } },
    { status: 403, message: 'Reconnectez-vous.', data: { code: 'reauth_required', message: 'Reconnectez-vous.' } },
    { status: 409, message: 'Abonnement en cours.', data: { code: 'subscription_active', message: 'Abonnement en cours.' } },
    { status: 429, message: 'Trop de tentatives.' },
  ]
  for (const e of cases) assert.deepEqual(deletionFailure(e, 'ana@exemple.fr', t), { kind: 'message', text: e.message })
})

test('second facteur encore demandé après la re-vérification : phrase claire, jamais le code brut', () => {
  const f = deletionFailure({ status: 403, message: 'twofa_session_required' }, 'ana@exemple.fr', t)
  assert.equal(f.kind, 'message')
  assert.ok(!f.text.includes('twofa_session_required'))
})

test('départ annoncé pendant l’envoi, retiré si la suppression échoue', async () => {
  const calls: boolean[] = []
  const expect = (on = true) => { calls.push(on) }
  assert.equal(await sendWhileLeaving(expect, async () => { assert.deepEqual(calls, [true]); return 'ok' }), 'ok')
  assert.deepEqual(calls, [true])

  calls.length = 0
  const err = { status: 403, message: 'twofa_session_required' }
  await assert.rejects(sendWhileLeaving(expect, async () => { throw err }), e => e === err)
  assert.deepEqual(calls, [true, false])
})
