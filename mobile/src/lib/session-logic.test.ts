import { test } from 'node:test'
import assert from 'node:assert/strict'
import { normalizeSel, parseReturn, selectionDrawer, sessionIsFresh } from './session-logic.ts'
// base64url du PKCE : testé avec core/security.ts (shared/cm-core/security.test.ts).

test('session is refreshed one minute before it ends', () => {
  assert.equal(sessionIsFresh(1_000_000, 1_000_000 - 120_000), true)
  assert.equal(sessionIsFresh(1_000_000, 1_000_000 - 30_000), false)
})

test('return link parsing', () => {
  assert.deepEqual(parseReturn('chapotecm://auth?code=a.b.c&state=xy%2Bz'), { code: 'a.b.c', state: 'xy+z' })
  assert.deepEqual(parseReturn('exp://192.168.1.2:8081/--/auth?state=s&code=k#frag'), { code: 'k', state: 's' })
  assert.deepEqual(parseReturn('chapotecm://auth'), { code: null, state: null })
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
