import { test } from 'node:test'
import assert from 'node:assert/strict'
import { adminBlock, cleanCode, codeReady, pieceAdminBlock, securityUrl } from './stepup-logic.ts'

test('adminBlock : seuls les 403 de la re-vérification', () => {
  assert.equal(adminBlock({ status: 403, code: 'twofa_session_required' }), 'twofa_session_required')
  assert.equal(adminBlock({ status: 403, code: 'twofa_setup_required' }), 'twofa_setup_required')
  // fiche privée ou inconnue : 404 not_found, jamais une fenêtre
  assert.equal(adminBlock({ status: 404, code: 'not_found' }), null)
  assert.equal(adminBlock({ status: 403, code: 'http_403' }), null)
  assert.equal(adminBlock(null), null)
})

test('pieceAdminBlock : bandeau des partitions privées cachées', () => {
  assert.equal(pieceAdminBlock({ admin_verify: 'twofa_session_required' }), 'twofa_session_required')
  assert.equal(pieceAdminBlock({ admin_verify: 'autre' }), null)
  assert.equal(pieceAdminBlock({}), null)
  assert.equal(pieceAdminBlock(null), null)
})

test('codes : 6 chiffres (espaces tolérés) ou code de secours', () => {
  assert.equal(cleanCode(' 123 456 ', false), '123456')
  assert.ok(codeReady('123 456', false))
  assert.ok(!codeReady('12345', false))
  assert.ok(!codeReady('abcdef', false))
  assert.equal(cleanCode(' abcde-fghij ', true), 'abcde-fghij')
  assert.ok(codeReady('abcde-fghij', true))
  assert.ok(!codeReady('ab', true))
})

test('securityUrl : lien donné par l’API, sinon chapote.fr', () => {
  assert.equal(securityUrl({ security_url: 'https://chapote.fr/app/profile' }), 'https://chapote.fr/app/profile')
  assert.equal(securityUrl({ security_url: 'javascript:alert(1)' }), 'https://chapote.fr/app/profile')
  assert.equal(securityUrl(undefined), 'https://chapote.fr/app/profile')
})
