import { test } from 'node:test'
import assert from 'node:assert/strict'
import { feedbackClient, osLabel, shortUpdate, type AppInfo } from './app-info-logic.ts'

test('le système se lit « Android 14 · Pixel 7 », sans les morceaux absents', () => {
  assert.equal(osLabel('Android', '14', 'Pixel 7'), 'Android 14 · Pixel 7')
  assert.equal(osLabel('Android', '14', null), 'Android 14')
  assert.equal(osLabel(null, null, 'Pixel 7'), 'Pixel 7')
  assert.equal(osLabel(null, undefined, undefined), null)
})

test('une mise à jour EAS se montre par ses 8 premiers caractères', () => {
  assert.equal(shortUpdate('1a2b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d'), '1a2b3c4d')
  assert.equal(shortUpdate(null), null)
})

const info: AppInfo = { platform: 'android', version: '1.0.0', build: '7', updateId: '1a2b3c4d-5e6f', updateAt: null, os: 'Android 14 · Pixel 7' }

test('un avis part avec la version, le build, la mise à jour et le système', () => {
  assert.deepEqual(feedbackClient(info), { platform: 'android', os: 'Android 14 · Pixel 7', app_version: '1.0.0', app_build: '7', bundle: '1a2b3c4d-5e6f' })
})

test('sans mise à jour EAS, le code est celui de l’installation (« embedded ») ; les inconnus ne sont pas envoyés', () => {
  const c = feedbackClient({ ...info, updateId: null, build: null, os: null })
  assert.equal(c.bundle, 'embedded')
  assert.equal(c.app_build, undefined)
  assert.equal(c.os, undefined)
})
