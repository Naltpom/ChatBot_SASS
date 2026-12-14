import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import {
  activeHref, appBar, appTarget, avatarBadge, BADGE_KEYS, barApp, drivePromptHere, hasScreenBelow, hrefMove, isTabHref, launcherDot, launcherRowA11y,
  launcherTileA11y, launchHome, launchNeutral, meItems, notifMove, openedForUser, openHref, openingTarget, opensInTab, reachableTabs, SCOPED_TABS, TAB_NAMES,
  tabA11y, tabBackTitle, TAB_TITLES, tabUnder, type Phrase,
} from './nav-logic.ts'
import { APPS, DEFAULT_APPS_PREFS, launcherApps, type AppsPrefs } from '../core/socle/apps.ts'
import APPS_EN from '../i18n/en/apps.ts'

test('pastille de l’avatar : seulement un point pour les nouveautés, jamais ce que la cloche montre déjà', () => {
  assert.deepEqual(avatarBadge({ invitations: 2, reconnect: 3, news: 1 }), { kind: 'dot' })
  assert.equal(avatarBadge({ invitations: 2, reconnect: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 1, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, news: 0 }), null)
  assert.deepEqual(BADGE_KEYS, ['news'])
})

const meTo = (items: { to: string }[]) => items.map(i => i.to)

test('feuille « Moi » : Bibliothèque dès que Content est disponible, jamais Brouillons, sans lien avec l’Assistant', () => {
  const content = meItems(true, true)
  assert.equal(meTo(content).includes('/library'), true)
  assert.equal(meTo(content).includes('/drafts'), false)
  assert.equal(meTo(meItems(true, false)).includes('/library'), true)
  assert.equal(meTo(meItems(false, true)).includes('/library'), false)
  assert.equal(meTo(meItems(false, true)).includes('/drafts'), false)
  assert.deepEqual(content.find(i => i.to === '/library'), { to: '/library', label: 'Bibliothèque', icon: 'folder' })
  assert.deepEqual(content.filter(i => i.wait).map(i => [i.to, i.wait]),
    [['/accounts', 'reconnect'], ['/people', 'invitations'], ['/whats-new', 'news']])
  assert.equal(meTo(meItems(true, false)).includes('/whats-new'), false)
  assert.deepEqual(meTo(meItems(false, false)), ['/accounts', '/people', '/settings', '/settings/help'])
})

test('feuille « Moi » : pas de Bibliothèque pour un tiroir sans Google Drive', () => {
  assert.equal(meTo(meItems(true, true, false)).includes('/library'), false)
  assert.equal(meTo(meItems(true, true, true)).includes('/library'), true)
})

test('écran « Connecter votre Google Drive » : seulement là où le Drive compte', () => {
  for (const s of [['(tabs)'], ['(tabs)', 'index'], ['(tabs)', 'library'], ['(tabs)', 'drafts'], ['new'], ['accounts']]) assert.equal(drivePromptHere(s), true, s.join('/'))
  for (const s of [['settings'], ['settings', 'help'], ['people'], ['(tabs)', 'stats'], ['(tabs)', 'comments'], ['(tabs)', 'clip'], ['(tabs)', 'assistant'], ['whats-new'], ['activity']]) assert.equal(drivePromptHere(s), false, s.join('/'))
})

test('puce « Afficher » : Planning, Stats, Brouillons et les vues de Community, jamais Assistant, Clip ni Chain', () => {
  assert.deepEqual([...SCOPED_TABS], ['index', 'stats', 'drafts', 'comments', 'inbox', 'messages', 'keyword'])
  const scoped = SCOPED_TABS as readonly string[]
  for (const name of ['assistant', 'clip', 'chain', 'library', 'publish']) assert.equal(scoped.includes(name), false, name)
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

test('barre de Clip d’un admin de CM : Nouveau · Projets · Réglages · Assistant, rubriques dans `?onglet=`', () => {
  const bar = appBar('clip', { ...on, clipAdmin: true })
  assert.deepEqual(labels(bar), ['Nouveau', 'Projets', 'Réglages', 'Assistant'])
  assert.deepEqual(bar.map(e => e.href), ['/clip', '/clip?onglet=projets', '/clip?onglet=reglages', '/assistant'])
  assert.deepEqual(bar.map(e => e.name), ['clip', 'clip', 'clip', 'assistant'])
  assert.deepEqual(labels(appBar('clip', { ...noWebView, clipAdmin: true })), ['Nouveau', 'Projets', 'Réglages'])
  assert.equal(appBar('clip', noWebView).some(e => e.name === 'library'), false)
})

test('barre de Clip d’un invité : pas de Réglages', () => {
  assert.deepEqual(labels(appBar('clip', on)), ['Nouveau', 'Projets', 'Assistant'])
  assert.deepEqual(labels(appBar('clip', { ...noWebView, clipAdmin: false })), ['Nouveau', 'Projets'])
  assert.equal(appBar('clip', on).some(e => e.href.includes('reglages')), false)
})

test('barre de Chain : Automatisations · Assistant, Automatisations seule sans WebView', () => {
  const bar = appBar('chain', on)
  assert.deepEqual(labels(bar), ['Automatisations', 'Assistant'])
  assert.deepEqual(bar.map(e => e.href), ['/chain', '/assistant'])
  assert.deepEqual(bar.map(e => [e.name, e.icon, e.badge]), [['chain', 'bolt', null], ['assistant', 'star', null]])
  assert.deepEqual(labels(appBar('chain', noWebView)), ['Automatisations'])
  assert.deepEqual(labels(appBar('chain', { ...on, comments: false, clipAdmin: true })), ['Automatisations', 'Assistant'])
  assert.equal('Automatisations' in APPS_EN, true)
  assert.equal(activeHref(bar, 'chain'), '/chain')
  assert.equal(activeHref(bar, 'assistant'), '/assistant')
  assert.equal(activeHref(bar, 'index'), null)
})

test('barre : chaque appel rend une liste et des entrées neuves', () => {
  const a = appBar('content', noWebView)
  a.push(a[0])
  a[0].label = 'changé'
  const b = appBar('content', on)
  const last = b.at(-1)
  assert.ok(last)
  last.href = '/ailleurs'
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
  const clip = appBar('clip', { ...on, clipAdmin: true })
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
    sorted(['index', 'stats', 'publish', 'drafts', 'assistant', 'inbox', 'keyword', 'messages', 'comments', 'library', 'clip', 'chain']))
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

test('onglet Chain : joignable seulement avec Chain disponible, Assistant compris sans autre app que Chain', () => {
  assert.equal(reachableTabs(launcherApps(ADMIN), on).includes('chain'), true)
  assert.equal(reachableTabs(launcherApps(ADMIN), noWebView).includes('chain'), true)
  assert.equal(reachableTabs(launcherApps(MEMBER), on).includes('chain'), false)
  assert.equal(reachableTabs(launcherApps({ ...MEMBER, clip: true }), on).includes('chain'), false)
  const chain = { content: true, community: false, clip: false, chain: true }
  assert.deepEqual(sorted(reachableTabs(launcherApps(chain), on)), sorted(['index', 'stats', 'publish', 'drafts', 'assistant', 'library', 'chain']))
})

test('ouvrir une app : onglets de Content, Community (Boîte), Clip et Chain', () => {
  assert.deepEqual(appTarget('content'), { tab: '/' })
  assert.deepEqual(appTarget('community'), { tab: '/inbox' })
  assert.deepEqual(appTarget('clip'), { tab: '/clip' })
  assert.deepEqual(appTarget('chain'), { tab: '/chain' })
})

test('app ouverte : chacune des quatre apps, ouvertes en onglet', () => {
  for (const id of ['content', 'community', 'clip', 'chain'] as const) assert.equal(opensInTab(id), true, id)
})

test('app ouverte au changement de personne : gardée pour la même, oubliée à la déconnexion et pour une autre', () => {
  assert.equal(openedForUser('clip', 7, 7), 'clip')
  assert.equal(openedForUser(null, null, null), null)
  assert.equal(openedForUser('clip', 7, 8), null)
  assert.equal(openedForUser('community', 7, null), null)
  assert.equal(openedForUser('community', null, 8), null)
})

test('barre affichée : l’app de la route ou l’app ouverte, retenue seulement une fois /config lu', () => {
  assert.deepEqual(barApp('clip', { apps: ADMIN }, null), { app: 'clip', remember: true })
  assert.deepEqual(barApp('clip', { apps: ADMIN }, 'community'), { app: 'clip', remember: true })
  assert.deepEqual(barApp('inbox', { apps: MEMBER }, 'content'), { app: 'community', remember: true })
  assert.deepEqual(barApp('drafts', { apps: MEMBER }, 'community'), { app: 'content', remember: true })
  assert.deepEqual(barApp('assistant', { apps: ADMIN }, 'clip'), { app: 'clip', remember: true })
  assert.deepEqual(barApp('assistant', { apps: MEMBER }, 'community'), { app: 'community', remember: true })
  assert.deepEqual(barApp('assistant', { apps: MEMBER }, 'clip'), { app: 'content', remember: true })
  assert.deepEqual(barApp('clip', { apps: MEMBER }, null), { app: 'content', remember: true })
  assert.deepEqual(barApp('chain', { apps: ADMIN }, 'content'), { app: 'chain', remember: true })
  assert.deepEqual(barApp('assistant', { apps: ADMIN }, 'chain'), { app: 'chain', remember: true })
  assert.deepEqual(barApp('library', { apps: ADMIN }, 'chain'), { app: 'chain', remember: true })
  assert.deepEqual(barApp('chain', { apps: MEMBER }, null), { app: 'content', remember: true })
  assert.deepEqual(barApp('assistant', { apps: MEMBER }, 'chain'), { app: 'content', remember: true })
})

test('barre affichée sans /config (lent, en erreur, hors ligne) : celle de la maison, jamais retenue', () => {
  assert.deepEqual(barApp('index', null, null), { app: 'content', remember: false })
  assert.deepEqual(barApp('stats', undefined, null), { app: 'content', remember: false })
  for (const route of ['inbox', 'comments', 'keyword', 'messages']) {
    assert.deepEqual(barApp(route, null, null), { app: 'community', remember: false }, route)
  }
  assert.deepEqual(barApp('assistant', null, 'community'), { app: 'community', remember: false })
  assert.deepEqual(barApp('library', null, null), { app: 'content', remember: false })
  assert.deepEqual(barApp('clip', null, 'clip'), { app: 'content', remember: false })
  assert.deepEqual(barApp('chain', null, 'chain'), { app: 'content', remember: false })
})

test('point du lanceur : des non lus hors de Community, et seulement si Community est disponible', () => {
  assert.equal(launcherDot(3, 'content', MEMBER), true)
  assert.equal(launcherDot(3, 'clip', ADMIN), true)
  assert.equal(launcherDot(3, 'community', MEMBER), false)
  assert.equal(launcherDot(0, 'content', MEMBER), false)
  assert.equal(launcherDot(3, 'content', { content: true, community: false, clip: true, chain: false }), false)
})

test('adresses des onglets : celles du groupe (tabs), rubriques de Clip et liste de Chain comprises ; un projet de Clip, une fiche ou l’éditeur de Chain sont des écrans', () => {
  for (const h of ['/', '/stats', '/drafts', '/inbox', '/comments', '/keyword', '/messages', '/assistant', '/library', '/clip',
    '/clip?onglet=projets', '/clip/', '/?day=2026-12-05', '/chain', '/chain/']) assert.equal(isTabHref(h), true, h)
  for (const h of ['/clip/12', '/clip/abc?x=1', '/new', '/activity', '/post/3', '/chain/12', '/chain/edit', '/chain/edit?modele=x',
    '/storage', '/accounts', '/drafts/1']) {
    assert.equal(isTabHref(h), false, h)
  }
})

test('ouvrir une adresse : onglet rejoint sans deuxième groupe d’onglets, écran empilé', () => {
  assert.equal(hrefMove('/inbox', true), 'navigate')
  assert.equal(hrefMove('/clip?onglet=projets', true), 'navigate')
  assert.equal(hrefMove('/comments', false), 'dismissTo')
  assert.equal(hrefMove('/drafts', false), 'dismissTo')
  assert.equal(hrefMove('/clip', false), 'dismissTo')
  assert.equal(hrefMove('/clip/7', false), 'push')
  assert.equal(hrefMove('/clip/7', true), 'push')
  assert.equal(hrefMove('/storage', true), 'push')
  assert.equal(hrefMove('/chain', true), 'navigate')
  assert.equal(hrefMove('/chain', false), 'dismissTo')
  assert.equal(hrefMove('/chain/12', true), 'push')
  assert.equal(hrefMove('/chain/12', false), 'push')
  const calls: string[] = []
  const router = {
    navigate: (h: string) => { calls.push(`navigate ${h}`) },
    dismissTo: (h: string) => { calls.push(`dismissTo ${h}`) },
    push: (h: string) => { calls.push(`push ${h}`) },
  }
  openHref(router, '/drafts', false)
  openHref(router, '/inbox', true)
  openHref(router, '/clip/9', false)
  assert.deepEqual(calls, ['dismissTo /drafts', 'navigate /inbox', 'push /clip/9'])
})

test('ouverture : portail la première fois dès deux apps, membre compris, puis la dernière app', () => {
  assert.deepEqual(openingTarget(prefs({}), MEMBER), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen: ['content', 'community'], last: 'community' }), MEMBER),
    appTarget('community'))
  assert.equal(openingTarget(prefs({}), undefined), null)
  const seen = ['content', 'community', 'clip', 'chain'] as AppsPrefs['seen']
  assert.deepEqual(openingTarget(prefs({}), ADMIN), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen, open: 'portal' }), ADMIN), { screen: '/portal' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'community' }), ADMIN), { tab: '/inbox' })
  assert.deepEqual(openingTarget(prefs({ seen, last: 'chain' }), ADMIN), { tab: '/chain' })
  assert.deepEqual(openingTarget(prefs({ seen, open: 'chain' }), ADMIN), { tab: '/chain' })
  assert.equal(openingTarget(prefs({ seen, last: 'chain' }), MEMBER), null)
  assert.deepEqual(openingTarget(prefs({ seen, last: 'clip' }), ADMIN), { tab: '/clip' })
  assert.equal(openingTarget(prefs({ seen, last: 'content' }), ADMIN), null)
  assert.deepEqual(openingTarget(prefs({ seen, open: 'community', last: 'chain' }), ADMIN), { tab: '/inbox' })
  assert.deepEqual(openingTarget(prefs({ seen: ['content', 'community'], last: 'community' }), MEMBER), { tab: '/inbox' })
  const alone = { content: false, community: true, clip: false, chain: false }
  assert.equal(openingTarget(prefs({ seen: ['community'], last: 'community' }), alone), null)
})

test('ouverture : seulement depuis la route d’arrivée, connexion comprise', () => {
  for (const s of [['(tabs)'], ['(tabs)', 'index'], ['(tabs)', 'inbox']]) assert.equal(launchHome(s), true, s.join('/'))
  for (const s of [['(tabs)', 'comments'], ['(tabs)', 'drafts'], ['(tabs)', 'clip'], ['(tabs)', 'chain'], ['post', '[id]'], ['welcome'], ['onboarding'], ['waitlist'], ['new'], ['join']]) assert.equal(launchHome(s), false, s.join('/'))
  for (const s of [[], ['login'], ['auth']]) assert.equal(launchNeutral(s), true, s.join('/'))
  for (const s of [['welcome'], ['onboarding'], ['(tabs)', 'comments']]) assert.equal(launchNeutral(s), false, s.join('/'))
})

const translated = (p: Phrase) => assert.equal(p.key in APPS_EN, true, p.key)

test('libellé accessible d’un onglet : rien sans pastille, « en attente » pour Brouillons, non lus au singulier et au pluriel', () => {
  for (const n of [0, 1, 3, 120]) assert.equal(tabA11y('Planning', null, n), null)
  assert.equal(tabA11y('Brouillons', 'drafts', 0), null)
  assert.equal(tabA11y('Boîte', 'unread', 0), null)
  assert.deepEqual(tabA11y('Brouillons', 'drafts', 1), { key: '{onglet}, {n} en attente', vars: { onglet: 'Brouillons', n: 1 } })
  assert.deepEqual(tabA11y('Brouillons', 'drafts', 3), { key: '{onglet}, {n} en attente', vars: { onglet: 'Brouillons', n: 3 } })
  assert.deepEqual(tabA11y('Brouillons', 'drafts', 120), { key: '{onglet}, {n} en attente', vars: { onglet: 'Brouillons', n: 120 } })
  assert.deepEqual(tabA11y('Boîte', 'unread', 1), { key: '{onglet}, 1 non lu', vars: { onglet: 'Boîte' } })
  assert.deepEqual(tabA11y('Boîte', 'unread', 3), { key: '{onglet}, {n} non lus', vars: { onglet: 'Boîte', n: 3 } })
  assert.deepEqual(tabA11y('Boîte', 'unread', 120), { key: '{onglet}, {n} non lus', vars: { onglet: 'Boîte', n: 120 } })
  for (const n of [1, 3, 120]) for (const b of ['drafts', 'unread'] as const) {
    const p = tabA11y('X', b, n)
    assert.ok(p)
    translated(p)
  }
})

test('libellé accessible de la tuile du lanceur : non lus seulement quand le point est affiché', () => {
  assert.deepEqual(launcherTileA11y('Content Manager', 'Community Manager', 0, false), { key: '{app}. Changer d’app', vars: { app: 'Content Manager' } })
  assert.deepEqual(launcherTileA11y('Community Manager', 'Community Manager', 3, false), { key: '{app}. Changer d’app', vars: { app: 'Community Manager' } })
  assert.deepEqual(launcherTileA11y('Content Manager', 'Community Manager', 1, true),
    { key: '{app}. Changer d’app. 1 non lu dans {community}', vars: { app: 'Content Manager', community: 'Community Manager' } })
  assert.deepEqual(launcherTileA11y('Content Manager', 'Community Manager', 3, true),
    { key: '{app}. Changer d’app. {n} non lus dans {community}', vars: { app: 'Content Manager', community: 'Community Manager', n: 3 } })
  assert.deepEqual(launcherTileA11y('Clip Maker', 'Community Manager', 120, true),
    { key: '{app}. Changer d’app. {n} non lus dans {community}', vars: { app: 'Clip Maker', community: 'Community Manager', n: 120 } })
  for (const n of [0, 1, 3, 120]) translated(launcherTileA11y('A', 'B', n, true))
})

test('libellé accessible d’une ligne de « Tes apps » : phrase entière, non lus au singulier et au pluriel', () => {
  assert.deepEqual(launcherRowA11y('Content Manager', 'Planning', 0), { key: '{app}. {usage}', vars: { app: 'Content Manager', usage: 'Planning' } })
  assert.deepEqual(launcherRowA11y('Community Manager', 'Boîte', 1), { key: '{app}. {usage}. 1 non lu', vars: { app: 'Community Manager', usage: 'Boîte' } })
  assert.deepEqual(launcherRowA11y('Community Manager', 'Boîte', 3),
    { key: '{app}. {usage}. {n} non lus', vars: { app: 'Community Manager', usage: 'Boîte', n: 3 } })
  assert.deepEqual(launcherRowA11y('Community Manager', 'Boîte', 120),
    { key: '{app}. {usage}. {n} non lus', vars: { app: 'Community Manager', usage: 'Boîte', n: 120 } })
  for (const n of [0, 1, 3, 120]) translated(launcherRowA11y('A', 'B', n))
})

test('routes du groupe (tabs) : une par fichier de app/(tabs)/, et chaque onglet joignable a son adresse', () => {
  const files = readdirSync(new URL('../app/(tabs)/', import.meta.url)).filter(f => f !== '_layout.tsx').map(f => f.replace(/\.tsx$/, ''))
  assert.deepEqual(sorted([...TAB_NAMES]), sorted(files))
  for (const apps of [MEMBER, ADMIN, { content: false, community: true, clip: false, chain: false }]) {
    for (const opts of [on, noWebView, { assistant: true, comments: false }]) {
      for (const name of reachableTabs(launcherApps(apps), opts)) {
        assert.equal(isTabHref(name === 'index' ? '/' : `/${name}`), true, name)
        assert.equal((TAB_NAMES as readonly string[]).includes(name), true, name)
      }
    }
  }
})

test('notification touchée : comme une adresse, sauf sur le compositeur, qui ne se ferme pas (envoi en cours)', () => {
  assert.equal(notifMove('/comments', ['(tabs)', 'index']), 'navigate')
  assert.equal(notifMove('/drafts', ['activity']), 'dismissTo')
  assert.equal(notifMove('/clip?onglet=projets', ['post', '[id]']), 'dismissTo')
  assert.equal(notifMove('/clip/4', ['(tabs)', 'clip']), 'push')
  assert.equal(notifMove('/chain/12', ['(tabs)', 'index']), 'push')
  assert.equal(notifMove('/chain/12', []), 'push')
  assert.equal(notifMove('/chain', ['chain', '[id]']), 'dismissTo')
  for (const href of ['/comments', '/drafts', '/clip', '/clip/4']) assert.equal(notifMove(href, ['new']), 'push', href)
  assert.equal(notifMove('/comments', []), 'dismissTo')
})

test('flèche d’un écran posé : titre de l’onglet affiché dessous, « Retour » sans onglet connu, jamais « (tabs) »', () => {
  const expected: Record<string, string> = {
    index: 'Planning', stats: 'Stats', publish: 'Planifier', drafts: 'Brouillons', clip: APPS.clip.name, chain: APPS.chain.name,
    inbox: 'Boîte', comments: 'Boîte', keyword: 'Mots‑clés', messages: 'Messages', assistant: 'Assistant', library: 'Bibliothèque',
  }
  assert.deepEqual(sorted(Object.keys(expected)), sorted([...TAB_NAMES]))
  for (const name of TAB_NAMES) assert.equal(tabBackTitle(name), expected[name], name)
  for (const name of [undefined, '', '(tabs)', 'settings', 'toString', 'constructor']) assert.equal(tabBackTitle(name), 'Retour', String(name))
})

test('flèche d’un écran posé : mêmes titres que les onglets de app/(tabs)/_layout.tsx', () => {
  const src = readFileSync(new URL('../app/(tabs)/_layout.tsx', import.meta.url), 'utf8')
  const declared = new Map<string, string>()
  for (const m of src.matchAll(/<Tabs\.Screen name="([^"]+)" options=\{\{ title: (?:t\('([^']+)'\)|APPS\.(\w+)\.name)/g)) {
    declared.set(m[1], m[2] ?? APPS[m[3] as keyof typeof APPS].name)
  }
  assert.deepEqual(sorted([...declared.keys()]), sorted([...TAB_NAMES]))
  for (const [name, title] of declared) assert.equal(TAB_TITLES[name as keyof typeof TAB_TITLES], title, name)
})

test("onglet sous un écran posé : celui du groupe (tabs) juste sous l'écran de cette clé, rien sous un autre écran ni seul dans la pile", () => {
  const tabs = (name: string, params?: object) => ({ key: 't', name: '(tabs)', state: { index: 1, routes: [{ name: 'index' }, { name, params }] } })
  const fiche = { key: 'f', name: 'chain/[id]' }
  const editeur = { key: 'e', name: 'chain/edit' }
  assert.deepEqual(tabUnder({ index: 1, routes: [tabs('chain'), fiche] }, 'f'), { name: 'chain', params: undefined })
  assert.deepEqual(tabUnder({ index: 1, routes: [tabs('index'), fiche] }, 'f'), { name: 'index', params: undefined })
  assert.deepEqual(tabUnder({ index: 1, routes: [tabs('clip', { onglet: 'projets' }), { key: 'p', name: 'clip/[id]' }] }, 'p'),
    { name: 'clip', params: { onglet: 'projets' } })
  assert.equal(tabUnder({ index: 2, routes: [tabs('chain'), fiche, editeur] }, 'e'), undefined)
  assert.equal(tabUnder({ index: 0, routes: [fiche] }, 'f'), undefined)
  assert.deepEqual(tabUnder({ index: 1, routes: [{ key: 't', name: '(tabs)' }, fiche] }, 'f'), { name: undefined, params: undefined })
  assert.equal(tabUnder(undefined, 'f'), undefined)
})

test("onglet sous un écran posé : la fiche garde l'onglet dessous quand l'éditeur est en haut de la pile", () => {
  const tabs = { key: 't', name: '(tabs)', state: { index: 0, routes: [{ name: 'chain' }] } }
  const pile = { index: 2, routes: [tabs, { key: 'f', name: 'chain/[id]' }, { key: 'e', name: 'chain/edit' }] }
  assert.deepEqual(tabUnder(pile, 'f'), { name: 'chain', params: undefined })
  assert.equal(tabUnder(pile, 'e'), undefined)
})

test("onglet sous un écran posé : absent de la pile, l'écran se pose sur celui du haut", () => {
  const tabs = { key: 't', name: '(tabs)', state: { index: 0, routes: [{ name: 'chain' }] } }
  assert.deepEqual(tabUnder({ index: 0, routes: [tabs] }, 'e'), { name: 'chain', params: undefined })
  assert.deepEqual(tabUnder({ index: 0, routes: [{ key: 't', name: '(tabs)' }] }, 'e'), { name: undefined, params: undefined })
  assert.equal(tabUnder({ index: 1, routes: [tabs, { key: 'f', name: 'chain/[id]' }] }, 'e'), undefined)
})

test("écran dessous : la fiche posée sur les onglets ou sous l'éditeur en a un, seule dans la pile aucun", () => {
  const tabs = { key: 't', name: '(tabs)', state: { index: 0, routes: [{ name: 'chain' }] } }
  const fiche = { key: 'f', name: 'chain/[id]' }
  const editeur = { key: 'e', name: 'chain/edit' }
  assert.equal(hasScreenBelow({ index: 1, routes: [tabs, fiche] }, 'f'), true)
  assert.equal(hasScreenBelow({ index: 0, routes: [fiche] }, 'f'), false)
  assert.equal(hasScreenBelow({ index: 2, routes: [tabs, fiche, editeur] }, 'f'), true)
  assert.equal(hasScreenBelow({ index: 2, routes: [tabs, fiche, editeur] }, 'e'), true)
  assert.equal(hasScreenBelow({ index: 0, routes: [tabs] }, 'f'), true)
  assert.equal(hasScreenBelow({ index: 0, routes: [] }, 'f'), false)
  assert.equal(hasScreenBelow(undefined, 'f'), false)
})
