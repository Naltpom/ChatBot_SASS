import { test } from 'node:test'
import assert from 'node:assert/strict'
import { appTarget, avatarBadge, BADGE_KEYS, drivePromptHere, launchHome, launchNeutral, openingTarget, SCOPED_TABS, visibleTabs } from './nav-logic.ts'
import { DEFAULT_APPS_PREFS, type AppsPrefs } from '../core/apps.ts'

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

test('puce « Afficher » : Planning, Stats, Commentaires et les vues de Community seul parmi les onglets', () => {
  assert.deepEqual([...SCOPED_TABS], ['index', 'stats', 'comments', 'inbox', 'messages', 'keyword'])
})

const MEMBER = { content: true, community: true, clip: false, chain: false }
const ADMIN = { content: true, community: true, clip: true, chain: true }
const prefs = (p: Partial<AppsPrefs>): AppsPrefs => ({ ...DEFAULT_APPS_PREFS, seen: [], ...p })
const shownTabs = (r: Record<string, boolean>) => Object.keys(r).filter(k => r[k])

test('barre du bas : la maison complète, Content seul, Community seul', () => {
  const opts = { comments: true, assistant: true }
  assert.deepEqual(shownTabs(visibleTabs('both', opts)), ['index', 'stats', 'publish', 'comments', 'assistant'])
  assert.deepEqual(shownTabs(visibleTabs('both', { comments: true, assistant: false })), ['index', 'stats', 'publish', 'comments', 'library'])
  assert.deepEqual(shownTabs(visibleTabs('content', opts)), ['index', 'stats', 'publish', 'assistant'])
  assert.deepEqual(shownTabs(visibleTabs('community', opts)), ['inbox', 'messages', 'keyword'])
  assert.deepEqual(shownTabs(visibleTabs('community', { comments: false, assistant: false })), ['index', 'stats', 'publish', 'library'])
})

test('ouvrir une app : onglet de la maison, écrans Chain et Clip', () => {
  assert.deepEqual(appTarget('content', ADMIN), { tab: '/' })
  assert.deepEqual(appTarget('community', ADMIN), { tab: '/comments' })
  assert.deepEqual(appTarget('community', { ...ADMIN, content: false }), { tab: '/inbox' })
  assert.deepEqual(appTarget('chain', ADMIN), { screen: '/chain' })
  assert.deepEqual(appTarget('clip', ADMIN), { screen: '/clip' })
})

test('ouverture : portail la première fois dès deux apps, membre compris, puis la dernière app', () => {
  assert.deepEqual(openingTarget(prefs({}), MEMBER), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen: ['content', 'community'], last: 'community' }), MEMBER),
    appTarget('community', MEMBER))
  assert.equal(openingTarget(prefs({}), undefined), null)
  const seen = ['content', 'community', 'clip', 'chain'] as AppsPrefs['seen']
  assert.deepEqual(openingTarget(prefs({}), ADMIN), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen, open: 'portal' }), ADMIN), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'community' }), ADMIN), { tab: '/comments' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'chain' }), ADMIN), { screen: '/chain' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'clip' }), ADMIN), { screen: '/clip' })
  assert.equal(openingTarget(prefs({ seen, last: 'content' }), ADMIN), null)
  assert.deepEqual(openingTarget(prefs({ seen, open: 'community', last: 'chain' }), ADMIN), { tab: '/comments' })
})

test('ouverture : seulement depuis la route d’arrivée, connexion comprise', () => {
  for (const s of [['(tabs)'], ['(tabs)', 'index'], ['(tabs)', 'inbox']]) assert.equal(launchHome(s), true, s.join('/'))
  for (const s of [['(tabs)', 'comments'], ['post', '[id]'], ['welcome'], ['onboarding'], ['waitlist'], ['new'], ['join']]) assert.equal(launchHome(s), false, s.join('/'))
  for (const s of [[], ['login'], ['auth']]) assert.equal(launchNeutral(s), true, s.join('/'))
  for (const s of [['welcome'], ['onboarding'], ['(tabs)', 'comments']]) assert.equal(launchNeutral(s), false, s.join('/'))
})
