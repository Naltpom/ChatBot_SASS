import { test } from 'node:test'
import assert from 'node:assert/strict'
import { avatarBadge, BADGE_KEYS, drivePromptHere, SCOPED_TABS } from './nav-logic.ts'

test('pastille de l’avatar : seulement un point pour les nouveautés, jamais ce que la cloche montre déjà', () => {
  assert.deepEqual(avatarBadge({ invitations: 2, reconnect: 3, drafts: 7, news: 1 }), { kind: 'dot' })
  assert.equal(avatarBadge({ invitations: 2, reconnect: 0, drafts: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 1, drafts: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 4, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 0 }), null)
  assert.deepEqual(BADGE_KEYS, ['news'])
})

test('écran « Connecter votre Google Drive » : seulement là où le Drive compte', () => {
  for (const s of [['(tabs)'], ['(tabs)', 'index'], ['(tabs)', 'library'], ['new'], ['drafts'], ['accounts']]) assert.equal(drivePromptHere(s), true, s.join('/'))
  for (const s of [['settings'], ['settings', 'help'], ['people'], ['(tabs)', 'stats'], ['(tabs)', 'comments'], ['whats-new'], ['activity']]) assert.equal(drivePromptHere(s), false, s.join('/'))
})

test('puce « Afficher » : Planning, Stats et Commentaires seulement parmi les onglets', () => {
  assert.deepEqual([...SCOPED_TABS], ['index', 'stats', 'comments'])
})
