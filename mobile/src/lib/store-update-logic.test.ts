import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dueForCheck, isRequired, parseSnooze, RECHECK_MS, shouldOffer, SNOOZE_MS, snoozeFor, storeUrl, type StoreInfo } from './store-update-logic.ts'

const now = 1_700_000_000_000
const v12: StoreInfo = { updateAvailable: true, storeVersion: '12', serverUpdateType: 'FLEXIBLE' }

test('rien à proposer sans nouvelle version', () => {
  assert.equal(shouldOffer(null, null, now), false)
  assert.equal(shouldOffer({ updateAvailable: false }, null, now), false)
})

test('une nouvelle version se propose, sauf repoussée depuis moins de 24 h', () => {
  assert.equal(shouldOffer(v12, null, now), true)
  const later = snoozeFor(v12, now)
  assert.equal(shouldOffer(v12, later, now + 1000), false)
  assert.equal(shouldOffer(v12, later, now + SNOOZE_MS), true)
})

test('une version encore plus récente se propose même si la précédente a été repoussée', () => {
  const later = snoozeFor(v12, now)
  assert.equal(shouldOffer({ ...v12, storeVersion: '13' }, later, now + 1000), true)
})

test('mise à jour obligatoire ou déjà commencée : toujours proposée', () => {
  const later = snoozeFor(v12, now)
  assert.equal(isRequired({ ...v12, serverUpdateType: 'IMMEDIATE' }), true)
  assert.equal(isRequired(v12), false)
  assert.equal(shouldOffer({ ...v12, serverUpdateType: 'IMMEDIATE' }, later, now + 1000), true)
  assert.equal(shouldOffer({ updateAvailable: true, updateInProgress: true }, later, now + 1000), true)
})

test('la valeur enregistrée se relit sans planter', () => {
  assert.deepEqual(parseSnooze(JSON.stringify({ version: '12', until: now })), { version: '12', until: now })
  assert.equal(parseSnooze(null), null)
  assert.equal(parseSnooze('pas du json'), null)
  assert.equal(parseSnooze('{"version":12}'), null)
})

test('au retour dans l’app, le store est interrogé une fois par heure au plus', () => {
  assert.equal(dueForCheck(now, now + 1000), false)
  assert.equal(dueForCheck(now, now + RECHECK_MS), true)
  assert.equal(dueForCheck(0, now), true)
})

test('lien de secours vers le store', () => {
  assert.equal(storeUrl('android', 'fr.chapote.cm'), 'market://details?id=fr.chapote.cm')
  assert.equal(storeUrl('ios', 'fr.chapote.cm', '123'), 'itms-apps://apps.apple.com/app/id123')
  assert.equal(storeUrl('ios', 'fr.chapote.cm'), null)
  assert.equal(storeUrl('web', null), null)
})
