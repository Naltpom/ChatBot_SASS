import { test } from 'node:test'
import assert from 'node:assert/strict'
import { isStepUpFlow, setStepUpHandler, stepUpReason, withStepUp, type StepUpReason } from './stepUp.ts'

const refused = (message: string, status = 403) => Object.assign(new Error(message), { status })

test('stepUpReason : seuls les 403 de la vérification en deux étapes', () => {
  assert.equal(stepUpReason(refused('twofa_session_required')), 'twofa_session_required')
  assert.equal(stepUpReason(refused('twofa_setup_required')), 'twofa_setup_required')
  assert.equal(stepUpReason(refused('twofa_session_required', 400)), null)
  assert.equal(stepUpReason(refused('Réservé aux administrateurs')), null)
  assert.equal(stepUpReason(null), null)
})

test('isStepUpFlow : le défi et sa validation ne sont jamais relancés', () => {
  assert.ok(isStepUpFlow('/api/auth/2fa/step-up'))
  assert.ok(isStepUpFlow('/api/auth/2fa/login/totp'))
  assert.ok(isStepUpFlow('/api/auth/2fa/login/webauthn/complete'))
  assert.ok(!isStepUpFlow('/api/auth/2fa/totp/setup'))
  assert.ok(!isStepUpFlow('/api/admin/music/overview'))
})

test('withStepUp : fenêtre puis une seule relance après vérification', async () => {
  const asked: StepUpReason[] = []
  const off = setStepUpHandler(async r => { asked.push(r) })
  let calls = 0
  const r = await withStepUp(async () => { calls++; if (calls === 1) throw refused('twofa_session_required'); return 'ok' }, '/api/admin/x')
  assert.equal(r, 'ok')
  assert.equal(calls, 2)
  assert.deepEqual(asked, ['twofa_session_required'])
  // Encore refusée après la vérification : pas de boucle, l'erreur remonte.
  calls = 0
  await assert.rejects(withStepUp(async () => { calls++; throw refused('twofa_session_required') }, '/api/admin/x'),
    { message: 'twofa_session_required' })
  assert.equal(calls, 2)
  off()
})

test('withStepUp : fenêtre fermée -> erreur d’origine ; sans fenêtre -> rien n’est intercepté', async () => {
  const off = setStepUpHandler(() => Promise.reject(new Error('cancelled')))
  await assert.rejects(withStepUp(async () => { throw refused('twofa_session_required') }), { message: 'twofa_session_required' })
  off()
  let calls = 0
  await assert.rejects(withStepUp(async () => { calls++; throw refused('twofa_session_required') }), { message: 'twofa_session_required' })
  assert.equal(calls, 1)
})

test('withStepUp : appels simultanés -> une seule fenêtre', async () => {
  let opened = 0
  let release!: () => void
  const off = setStepUpHandler(() => { opened++; return new Promise<void>(r => { release = r }) })
  let verified = false
  const call = () => withStepUp(async () => { if (!verified) throw refused('twofa_session_required'); return 1 })
  const all = Promise.all([call(), call(), call()])
  await new Promise(r => setTimeout(r, 0))
  verified = true
  release()
  assert.deepEqual(await all, [1, 1, 1])
  assert.equal(opened, 1)
  off()
})

test('withStepUp : compte sans second facteur -> explication, pas de relance', async () => {
  const asked: StepUpReason[] = []
  const off = setStepUpHandler(async r => { asked.push(r) })
  let calls = 0
  await assert.rejects(withStepUp(async () => { calls++; throw refused('twofa_setup_required') }), { message: 'twofa_setup_required' })
  assert.equal(calls, 1)
  assert.deepEqual(asked, ['twofa_setup_required'])
  off()
})

test('setStepUpHandler : retirer une ancienne fenêtre n’écrase pas la nouvelle', async () => {
  const offOld = setStepUpHandler(async () => {})
  let usedNew = false
  const offNew = setStepUpHandler(async () => { usedNew = true })
  offOld()
  let calls = 0
  await withStepUp(async () => { calls++; if (calls === 1) throw refused('twofa_session_required'); return 0 })
  assert.ok(usedNew)
  offNew()
})
