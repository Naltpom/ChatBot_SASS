import { test } from 'node:test'
import assert from 'node:assert/strict'
import { avatarBadge, SCOPED_TABS } from './nav-logic.ts'

test('pastille de l’avatar : les invitations comptées, le reste en simple point, jamais additionnés', () => {
  assert.deepEqual(avatarBadge({ invitations: 2, reconnect: 3, drafts: 7 }), { kind: 'count', n: 2 })
  assert.deepEqual(avatarBadge({ invitations: 0, reconnect: 1, drafts: 0 }), { kind: 'dot' })
  assert.deepEqual(avatarBadge({ invitations: 0, reconnect: 0, drafts: 4 }), { kind: 'dot' })
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 2 }), null)     // nouveautés : point sur leur ligne
})

test('puce « Afficher » : Planning, Stats et Commentaires seulement parmi les onglets', () => {
  assert.deepEqual([...SCOPED_TABS], ['index', 'stats', 'comments'])
})
