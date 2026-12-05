import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  activeHref, appBar, appTarget, avatarBadge, BADGE_KEYS, drivePromptHere, launchHome, launchNeutral, openingTarget, reachableTabs, SCOPED_TABS,
} from './nav-logic.ts'
import { DEFAULT_APPS_PREFS, launcherApps, type AppsPrefs } from '../core/apps.ts'

test('pastille de l’avatar : seulement un point pour les nouveautés, jamais ce que la cloche montre déjà', () => {
  assert.deepEqual(avatarBadge({ invitations: 2, reconnect: 3, drafts: 7, news: 1 }), { kind: 'dot' })
  assert.equal(avatarBadge({ invitations: 2, reconnect: 0, drafts: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 1, drafts: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 4, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 0 }), null)
  assert.deepEqual(BADGE_KEYS, ['news'])
})

test('écran « Connecter votre Google Drive » : seulement là où le Drive compte', () => {
  for (const s of [['(tabs)'], ['(tabs)', 'index'], ['(tabs)', 'library'], ['(tabs)', 'drafts'], ['new'], ['accounts']]) assert.equal(drivePromptHere(s), true, s.join('/'))
  for (const s of [['settings'], ['settings', 'help'], ['people'], ['(tabs)', 'stats'], ['(tabs)', 'comments'], ['(tabs)', 'clip'], ['(tabs)', 'assistant'], ['whats-new'], ['activity']]) assert.equal(drivePromptHere(s), false, s.join('/'))
})

test('puce « Afficher » : Planning, Stats, Brouillons et les vues de Community, jamais Assistant ni Clip', () => {
  assert.deepEqual([...SCOPED_TABS], ['index', 'stats', 'drafts', 'comments', 'inbox', 'messages', 'keyword'])
  const scoped = SCOPED_TABS as readonly string[]
  for (const name of ['assistant', 'clip', 'library', 'publish']) assert.equal(scoped.includes(name), false, name)
})

const labels = (bar: { label: string }[]) => bar.map(e => e.label)
const on = { assistant: true, comments: true }
const noWebView = { assistant: false, comments: true }

test('barre de Content : Planning · Stats · + · Brouillons · Assistant, ni Commentaires ni Bibliothèque', () => {
  const bar = appBar('content', on)
  assert.deepEqual(labels(bar), ['Planning', 'Stats', 'Planifier', 'Brouillons', 'Assistant'])
  assert.deepEqual(bar.map(e => e.href), ['/', '/stats', '/publish', '/drafts', '/assistant'])
  assert.deepEqual(bar.map(e => e.badge), [null, null, null, 'drafts', null])
  assert.deepEqual(labels(appBar('content', noWebView)), ['Planning', 'Stats', 'Planifier', 'Brouillons'])
  for (const b of [bar, appBar('content', noWebView)]) {
    assert.equal(b.some(e => e.name === 'library' || e.name === 'comments' || e.name === 'inbox'), false)
  }
})

test('barre de Community : Boîte · Mots‑clés · Messages · Assistant, sans Planning, Stats ni « + »', () => {
  const bar = appBar('community', on)
  assert.deepEqual(bar.map(e => e.name), ['inbox', 'keyword', 'messages', 'assistant'])
  assert.deepEqual(labels(bar), ['Boîte', 'Mots\u2011clés', 'Messages', 'Assistant'])
  assert.deepEqual(bar.map(e => e.badge), ['unread', null, null, null])
  assert.deepEqual(appBar('community', noWebView).map(e => e.name), ['inbox', 'keyword', 'messages'])
  assert.equal(bar.some(e => ['index', 'stats', 'publish', 'drafts', 'library'].includes(e.name)), false)
})

test('Community sans les commentaires dans l’app : la barre de Content', () => {
  assert.deepEqual(appBar('community', { assistant: true, comments: false }), appBar('content', on))
  assert.deepEqual(appBar('community', { assistant: false, comments: false }), appBar('content', noWebView))
})

test('barre de Clip : Nouveau · Projets · Réglages · Assistant, rubriques dans `?onglet=`', () => {
  const bar = appBar('clip', on)
  assert.deepEqual(labels(bar), ['Nouveau', 'Projets', 'Réglages', 'Assistant'])
  assert.deepEqual(bar.map(e => e.href), ['/clip', '/clip?onglet=projets', '/clip?onglet=reglages', '/assistant'])
  assert.deepEqual(bar.map(e => e.name), ['clip', 'clip', 'clip', 'assistant'])
  assert.deepEqual(labels(appBar('clip', noWebView)), ['Nouveau', 'Projets', 'Réglages'])
  assert.equal(appBar('clip', noWebView).some(e => e.name === 'library'), false)
})

test('Chain, écran poussé : la barre de Content', () => {
  assert.deepEqual(appBar('chain', on), appBar('content', on))
  assert.deepEqual(appBar('chain', noWebView), appBar('content', noWebView))
})

test('barre : chaque appel rend une liste et des entrées neuves', () => {
  const a = appBar('content', noWebView)
  a.push(a[0])
  a[0].label = 'changé'
  const b = appBar('content', on)
  b[b.length - 1].href = '/ailleurs'
  assert.equal(appBar('content', noWebView).length, 4)
  assert.equal(appBar('content', noWebView)[0].label, 'Planning')
  assert.equal(appBar('community', on).at(-1)?.href, '/assistant')
})

test('entrée active : la route affichée, les rubriques de Clip par `?onglet=`, la Boîte pour /comments', () => {
  const content = appBar('content', on)
  assert.equal(activeHref(content, 'index'), '/')
  assert.equal(activeHref(content, 'drafts', {}), '/drafts')
  assert.equal(activeHref(content, 'assistant'), '/assistant')
  assert.equal(activeHref(content, 'library'), null)
  assert.equal(activeHref(content, 'inbox'), null)
  const clip = appBar('clip', on)
  assert.equal(activeHref(clip, 'clip'), '/clip')
  assert.equal(activeHref(clip, 'clip', { onglet: 'nouveau' }), '/clip')
  assert.equal(activeHref(clip, 'clip', { onglet: 'projets' }), '/clip?onglet=projets')
  assert.equal(activeHref(clip, 'clip', { onglet: 'reglages' }), '/clip?onglet=reglages')
  assert.equal(activeHref(clip, 'clip', { onglet: 'inconnu' }), '/clip')
  const community = appBar('community', on)
  assert.equal(activeHref(community, 'comments'), '/inbox')
  assert.equal(activeHref(community, 'keyword'), '/keyword')
})

const MEMBER = { content: true, community: true, clip: false, chain: false }
const ADMIN = { content: true, community: true, clip: true, chain: true }
const prefs = (p: Partial<AppsPrefs>): AppsPrefs => ({ ...DEFAULT_APPS_PREFS, seen: [], ...p })
const sorted = (names: string[]) => [...names].sort()

test('onglets joignables : ceux des apps disponibles, jamais masqués par l’app ouverte', () => {
  assert.deepEqual(sorted(reachableTabs(launcherApps(MEMBER), on)),
    sorted(['index', 'stats', 'publish', 'drafts', 'assistant', 'inbox', 'keyword', 'messages', 'comments', 'library']))
  assert.deepEqual(sorted(reachableTabs(launcherApps(ADMIN), on)),
    sorted(['index', 'stats', 'publish', 'drafts', 'assistant', 'inbox', 'keyword', 'messages', 'comments', 'library', 'clip']))
  assert.equal(reachableTabs(launcherApps(ADMIN), noWebView).includes('assistant'), false)
  assert.equal(reachableTabs(launcherApps(ADMIN), noWebView).includes('library'), true)
  const community = { content: false, community: true, clip: false, chain: false }
  assert.deepEqual(sorted(reachableTabs(launcherApps(community), on)),
    sorted(['index', 'inbox', 'keyword', 'messages', 'comments', 'assistant', 'library']))
  assert.deepEqual(sorted(reachableTabs(launcherApps(community), { assistant: false, comments: false })),
    sorted(['index', 'stats', 'publish', 'drafts', 'library']))
  const content = { content: true, community: false, clip: false, chain: false }
  assert.deepEqual(sorted(reachableTabs(launcherApps(content), on)), sorted(['index', 'stats', 'publish', 'drafts', 'assistant', 'library']))
  assert.equal(reachableTabs(launcherApps({ content: true, community: false, clip: false, chain: true }), on).includes('clip'), false)
})

test('ouvrir une app : onglets de Content, Community (Boîte) et Clip, écran Chain', () => {
  assert.deepEqual(appTarget('content', ADMIN), { tab: '/' })
  assert.deepEqual(appTarget('content', MEMBER), { tab: '/' })
  assert.deepEqual(appTarget('community', ADMIN), { tab: '/inbox' })
  assert.deepEqual(appTarget('community', MEMBER), { tab: '/inbox' })
  assert.deepEqual(appTarget('community', { ...ADMIN, content: false }), { tab: '/inbox' })
  assert.deepEqual(appTarget('clip', ADMIN), { tab: '/clip' })
  assert.deepEqual(appTarget('chain', ADMIN), { screen: '/chain' })
})

test('ouverture : portail la première fois dès deux apps, membre compris, puis la dernière app', () => {
  assert.deepEqual(openingTarget(prefs({}), MEMBER), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen: ['content', 'community'], last: 'community' }), MEMBER),
    appTarget('community', MEMBER))
  assert.equal(openingTarget(prefs({}), undefined), null)
  const seen = ['content', 'community', 'clip', 'chain'] as AppsPrefs['seen']
  assert.deepEqual(openingTarget(prefs({}), ADMIN), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen, open: 'portal' }), ADMIN), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'community' }), ADMIN), { tab: '/inbox' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'chain' }), ADMIN), { screen: '/chain' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'clip' }), ADMIN), { tab: '/clip' })
  assert.equal(openingTarget(prefs({ seen, last: 'content' }), ADMIN), null)
  assert.deepEqual(openingTarget(prefs({ seen, open: 'community', last: 'chain' }), ADMIN), { tab: '/inbox' })
  assert.deepEqual(openingTarget(prefs({ seen: ['content', 'community'], last: 'community' }), MEMBER), { tab: '/inbox' })
  const alone = { content: false, community: true, clip: false, chain: false }
  assert.equal(openingTarget(prefs({ seen: ['community'], last: 'community' }), alone), null)
})

test('ouverture : seulement depuis la route d’arrivée, connexion comprise', () => {
  for (const s of [['(tabs)'], ['(tabs)', 'index'], ['(tabs)', 'inbox']]) assert.equal(launchHome(s), true, s.join('/'))
  for (const s of [['(tabs)', 'comments'], ['(tabs)', 'drafts'], ['(tabs)', 'clip'], ['post', '[id]'], ['welcome'], ['onboarding'], ['waitlist'], ['new'], ['join']]) assert.equal(launchHome(s), false, s.join('/'))
  for (const s of [[], ['login'], ['auth']]) assert.equal(launchNeutral(s), true, s.join('/'))
  for (const s of [['welcome'], ['onboarding'], ['(tabs)', 'comments']]) assert.equal(launchNeutral(s), false, s.join('/'))
})
