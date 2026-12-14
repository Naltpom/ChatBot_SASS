import { test } from 'node:test'
import assert from 'node:assert/strict'
import { settingsTarget } from './settings-route.ts'

test('anciennes adresses /settings : vers la bonne rubrique', () => {
  assert.deepEqual(settingsTarget({ passkey: '1' }), { pathname: '/settings/security', params: { passkey: '1' } })
  assert.deepEqual(settingsTarget({ section: '2fa' }), { pathname: '/settings/security' })
  assert.deepEqual(settingsTarget({ section: 'notifications' }), { pathname: '/settings/notifications' })
  assert.deepEqual(settingsTarget({ section: 'appearance' }), { pathname: '/settings/preferences' })
  assert.deepEqual(settingsTarget({ section: 'storage' }), { pathname: '/storage' })
  assert.equal(settingsTarget({ section: 'inconnue' }), null)
  assert.equal(settingsTarget({}), null)
})
