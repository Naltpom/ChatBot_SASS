// Secours du bandeau de mise à jour : page de l'app sur le store, identifiant App Store lu dans app.json (extra).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { iosAppStoreIdOf, storeUrl } from './store-update-logic.ts'

test('identifiant App Store : chiffres seulement, sinon rien (le bandeau dit alors de passer par l’App Store)', () => {
  assert.equal(iosAppStoreIdOf({ iosAppStoreId: '6741234567' }), '6741234567')
  assert.equal(iosAppStoreIdOf({ iosAppStoreId: 6741234567 }), '6741234567')
  assert.equal(iosAppStoreIdOf({ iosAppStoreId: ' 123 ' }), '123')
  assert.equal(iosAppStoreIdOf({ iosAppStoreId: 'fr.chapote.cm' }), null)
  assert.equal(iosAppStoreIdOf({}), null)
  assert.equal(iosAppStoreIdOf(undefined), null)
  assert.equal(storeUrl('ios', 'fr.chapote.cm', iosAppStoreIdOf({ iosAppStoreId: '123' })), 'itms-apps://apps.apple.com/app/id123')
  assert.equal(storeUrl('ios', 'fr.chapote.cm', iosAppStoreIdOf({})), null)
})
