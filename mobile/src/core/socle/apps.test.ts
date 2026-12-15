// FICHIER COPIÉ depuis shared/cm-core/socle/apps.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  APPS, DEFAULT_APPS_PREFS, homeApp, homeCount, homeMode, launcherApps, launcherCurrentApp, launcherHas,
  launcherNewApps, launcherPrefs, launcherPrunedSeen, launcherRecheckSeen, launcherSeenAfterPortal, openingApp, pathApp, showLauncher, showPortal,
  type AppsConfig, type AppsPrefs,
} from './apps.ts'
import { profileAppsPath } from './api-paths.ts'

const member: AppsConfig = { content: true, community: true, clip: false, chain: false }
const admin: AppsConfig = { content: true, community: true, clip: true, chain: true }
const prefs = (p: Partial<AppsPrefs> = {}): AppsPrefs => ({ ...DEFAULT_APPS_PREFS, ...p })
const seenAll = prefs({ seen: ['content', 'community', 'clip', 'chain'] })

test('registre : couleurs, accueils et clés de droit', () => {
  assert.deepEqual(Object.values(APPS).map(a => a.color), ['#c93f17', '#1d4ed8', '#7e22ce', '#047857'])
  assert.deepEqual(Object.values(APPS).map(a => a.siteHome), ['/planning', '/commentaires', '/clip-maker', '/chain'])
  assert.deepEqual(APPS.community.appHome, { route: '/inbox' })
  assert.deepEqual(APPS.clip.appHome, { route: '/clip' })
  assert.deepEqual(Object.values(APPS).map(a => a.access), ['members', 'members', 'invited', 'cm_admins'])
  assert.deepEqual(Object.values(APPS).map(a => a.featureKey), ['app_content', 'app_community', 'app_clip', 'app_chain'])
  assert.deepEqual(Object.values(APPS).filter(a => a.maison).map(a => a.id), ['content', 'community'])
  assert.equal(profileAppsPath(), '/api/cm/profile/apps')
})

test('apps absent : maison seule, sans lanceur', () => {
  for (const apps of [undefined, null, {}]) {
    assert.deepEqual(launcherApps(apps), ['content', 'community'])
    assert.equal(homeCount(apps), 1)
    assert.equal(showLauncher(apps), false)
    assert.equal(homeMode(apps), 'both')
  }
})

test('membre : Content et Community comptent pour deux, lanceur affiché', () => {
  assert.equal(homeCount(member), 2)
  assert.equal(showLauncher(member), true)
  assert.equal(openingApp(prefs({ open: 'community' }), member, 'site'), 'community')
  assert.equal(openingApp(prefs({ open: 'last', last: 'community' }), member, 'app'), 'community')
  assert.equal(openingApp(prefs({ open: 'last', last: null }), member, 'app'), 'content')
})

test('membre sans seen : portail une fois, puis l\'app choisie', () => {
  assert.equal(showPortal(DEFAULT_APPS_PREFS, member), true)
  const after = prefs({ seen: launcherSeenAfterPortal(member), last: 'community' })
  assert.deepEqual(after.seen, ['content', 'community'])
  assert.equal(showPortal(after, member), false)
  assert.equal(openingApp(after, member, 'site'), 'community')
  assert.equal(openingApp(after, member, 'app'), 'community')
})

test('admin : quatre apps, lanceur affiché', () => {
  assert.deepEqual(launcherApps(admin), ['content', 'community', 'clip', 'chain'])
  assert.equal(homeCount(admin), 4)
  assert.equal(showLauncher(admin), true)
  assert.equal(homeCount({ ...member, chain: true }), 3)
  assert.equal(launcherHas(member, 'chain'), false)
  assert.equal(launcherHas(admin, 'chain'), true)
})

test('app ouverte d\'après l\'adresse du site', () => {
  assert.equal(launcherCurrentApp('/planning', admin), 'content')
  assert.equal(launcherCurrentApp('/commentaires', admin), 'community')
  assert.equal(launcherCurrentApp('/commentaires?vue=messages', admin), 'community')
  assert.equal(launcherCurrentApp('/commentaires/etiquettes', admin), 'community')
  assert.equal(launcherCurrentApp('/clip-maker/12', admin), 'clip')
  assert.equal(launcherCurrentApp('/clip-maker', admin), 'clip')
  assert.equal(launcherCurrentApp('/clip-maker?onglet=projets', { ...member, clip: true }), 'clip')
  assert.equal(launcherCurrentApp('/clip-maker', member), 'content')
  assert.equal(launcherCurrentApp('/clip-makers', admin), 'content')
  assert.equal(launcherCurrentApp('/chain', admin), 'chain')
  assert.equal(launcherCurrentApp('/chain/', admin), 'chain')
  assert.equal(launcherCurrentApp('/chainette', admin), 'content')
  assert.equal(launcherCurrentApp('/reglages', admin), 'content')
  assert.equal(launcherCurrentApp('/reglages', { ...admin, content: false }), 'community')
  assert.equal(launcherCurrentApp('/planning', { ...member, content: false }), 'community')
  assert.equal(launcherCurrentApp('/chain', member), 'content')
})

test('pages de Content sur le site', () => {
  for (const path of ['/brouillons', '/a-valider', '/stats', '/stats/podcasts', '/videos', '/videos/42', '/nouvelle', '/brouillon/7']) {
    assert.equal(launcherCurrentApp(path, admin, 'site', 'community'), 'content', path)
  }
  assert.equal(launcherCurrentApp('/brouillonsx', admin, 'site', 'community'), 'community')
  assert.equal(launcherCurrentApp('/stats', { ...admin, content: false }, 'site', 'clip'), 'clip')
})

test('app d’une adresse du site, disponible ou non : chaque préfixe, segment entier seulement', () => {
  const site: [string, string][] = [
    ['/planning', 'content'], ['/planning/', 'content'], ['/nouvelle', 'content'], ['/brouillon/3', 'content'],
    ['/brouillon/3/lancer', 'content'], ['/brouillons', 'content'], ['/a-valider', 'content'], ['/stats', 'content'],
    ['/stats/podcasts', 'content'], ['/videos', 'content'], ['/videos/5', 'content'], ['/commentaires', 'community'],
    ['/commentaires/etiquettes', 'community'], ['/commentaires?vue=messages', 'community'], ['/clip-maker', 'clip'],
    ['/clip-maker/abc', 'clip'], ['/clip-maker?onglet=projets', 'clip'], ['/chain', 'chain'], ['/chain/12', 'chain'],
    ['/chain/new', 'chain'], ['/chain/12/edit', 'chain'],
  ]
  for (const [path, app] of site) assert.equal(pathApp(path), app, path)
  for (const path of ['/', '/chainx', '/chainx/12', '/clip-makers', '/planningx', '/brouillonsx', '/comptes', '/partage',
    '/bibliotheque', '/reglages', '/reglages/apps', '/quoi-de-neuf', '/admin', '/admin/user-stories/3', '/apps', '/inconnue'])
    assert.equal(pathApp(path), null, path)
  assert.equal(pathApp('/chain', 'site'), pathApp('/chain'))
  assert.equal(pathApp('/', 'app'), 'content')
  assert.equal(pathApp('/inbox', 'app'), 'community')
  assert.equal(pathApp('/clipper', 'app'), null)
  assert.equal(pathApp('/commentaires', 'app'), null)
})

test('app ouverte d\'après la route de l\'app', () => {
  assert.equal(launcherCurrentApp('/', admin, 'app'), 'content')
  assert.equal(launcherCurrentApp('/comments', admin, 'app'), 'community')
  assert.equal(launcherCurrentApp('/inbox', admin, 'app'), 'community')
  assert.equal(launcherCurrentApp('/chain', admin, 'app'), 'chain')
  assert.equal(launcherCurrentApp('/clip', admin, 'app'), 'clip')
  assert.equal(launcherCurrentApp('/clip/20261204-141530-a1b2c3', admin, 'app'), 'clip')
  assert.equal(launcherCurrentApp('/clip', member, 'app'), 'content')
  assert.equal(launcherCurrentApp('/clipper', admin, 'app'), 'content')
  assert.equal(launcherCurrentApp('/stats', admin, 'app'), 'content')
  assert.equal(launcherCurrentApp('/commentaires', admin, 'app'), 'content')
  assert.equal(launcherCurrentApp('/comments', { ...admin, community: false }, 'app'), 'content')
})

test('routes de Content dans l\'app', () => {
  for (const path of ['/', '/index', '/stats', '/publish', '/drafts']) {
    assert.equal(launcherCurrentApp(path, admin, 'app', 'community'), 'content', path)
  }
})

test('écran partagé : app de repli si disponible, sinon la maison', () => {
  assert.equal(launcherCurrentApp('/assistant', member, 'app', 'community'), 'community')
  assert.equal(launcherCurrentApp('/library', admin, 'app', 'clip'), 'clip')
  assert.equal(launcherCurrentApp('/assistant', member, 'app'), 'content')
  assert.equal(launcherCurrentApp('/assistant', member, 'app', null), 'content')
  assert.equal(launcherCurrentApp('/assistant', member, 'app', 'clip'), 'content')
  assert.equal(launcherCurrentApp('/assistant', { ...member, content: false }, 'app', 'content'), 'community')
  assert.equal(launcherCurrentApp('/reglages', admin, 'site', 'chain'), 'chain')
  assert.equal(launcherCurrentApp('/clip', member, 'app', 'community'), 'community')
})

test('app à l\'ouverture', () => {
  assert.equal(openingApp(prefs({ open: 'last', last: 'community' }), admin, 'site'), 'community')
  assert.equal(openingApp(prefs({ open: 'last', last: null }), admin, 'site'), 'content')
  assert.equal(openingApp(prefs({ open: 'last', last: 'chain' }), admin, 'app'), 'chain')
  assert.equal(openingApp(prefs({ open: 'last', last: 'clip' }), admin, 'site'), 'clip')
  assert.equal(openingApp(prefs({ open: 'last', last: 'clip' }), admin, 'app'), 'clip')
  assert.equal(openingApp(prefs({ open: 'clip' }), admin, 'app'), 'clip')
  assert.equal(openingApp(prefs({ open: 'clip' }), { ...admin, clip: false }, 'app'), 'content')
  assert.equal(openingApp(prefs({ open: 'community', last: 'chain' }), admin, 'site'), 'community')
  assert.equal(openingApp(prefs({ open: 'chain' }), { ...admin, chain: false }, 'site'), 'content')
  assert.equal(openingApp(prefs({ open: 'content' }), { ...admin, content: false }, 'site'), 'community')
  assert.equal(openingApp(prefs({ open: 'portal', last: 'chain' }), admin, 'site'), 'chain')
  assert.equal(openingApp(prefs({ open: 'last', last: 'content' }), { ...admin, content: false }, 'site'), 'community')
})

test('portail', () => {
  assert.equal(showPortal(DEFAULT_APPS_PREFS, admin), true)
  assert.deepEqual(launcherNewApps(DEFAULT_APPS_PREFS, admin), [])
  const homeSeen = prefs({ seen: ['content', 'community'] })
  assert.equal(showPortal(homeSeen, admin), true)
  assert.deepEqual(launcherNewApps(homeSeen, admin), ['clip', 'chain'])
  assert.equal(showPortal({ ...homeSeen, portal_new: false }, admin), false)
  assert.equal(showPortal(seenAll, admin), false)
  assert.equal(showPortal({ ...seenAll, open: 'portal' }, admin), true)
  assert.equal(showPortal(prefs({ open: 'portal' }), member), true)
  assert.equal(showPortal(DEFAULT_APPS_PREFS, undefined), false)
  assert.equal(showPortal(DEFAULT_APPS_PREFS, { ...member, content: false }), false)
  const homeBack = prefs({ seen: ['content', 'clip', 'chain'] })
  assert.deepEqual(launcherNewApps(homeBack, admin), ['community'])
  assert.equal(showPortal(homeBack, admin), true)
})

test('seen après le portail : les apps disponibles seulement', () => {
  assert.deepEqual(launcherSeenAfterPortal(admin), ['content', 'community', 'clip', 'chain'])
  assert.deepEqual(launcherSeenAfterPortal({ ...member, clip: true }), ['content', 'community', 'clip'])
  const after = prefs({ seen: launcherSeenAfterPortal(admin) })
  assert.equal(showPortal(after, admin), false)
})

test('clip et chain retirés puis rendus : portail « Nouveau » une fois', () => {
  const seen = prefs({ seen: launcherSeenAfterPortal(admin) })
  assert.equal(launcherPrunedSeen(seen, admin), null)
  // Retirés : le lanceur reste pour Content et Community, `seen` se nettoie sans relecture de plus.
  assert.equal(showLauncher(member), true)
  assert.equal(launcherRecheckSeen(homeCount(admin), member), false)
  const pruned = launcherPrunedSeen(seen, member)
  assert.deepEqual(pruned, ['content', 'community'])
  const after = prefs({ seen: pruned })
  assert.equal(launcherPrunedSeen(after, member), null)
  // Rendus : portail avec les deux apps en « Nouveau », sauf si `portal_new` est faux.
  assert.equal(showPortal(after, admin), true)
  assert.deepEqual(launcherNewApps(after, admin), ['clip', 'chain'])
  assert.equal(showPortal({ ...after, portal_new: false }, admin), false)
  // Seul chain retiré : le lanceur reste, `seen` se nettoie sans relecture de plus.
  assert.deepEqual(launcherPrunedSeen(seen, { ...admin, chain: false }), ['content', 'community', 'clip'])
  assert.equal(launcherRecheckSeen(homeCount(admin), { ...admin, chain: false }), false)
  // Plus qu'une app : le lanceur disparaît ; l'appareil qui l'affichait relit une fois les préférences.
  const communityOnly = { ...member, content: false }
  assert.equal(launcherRecheckSeen(homeCount(admin), communityOnly), true)
  assert.deepEqual(launcherPrunedSeen(seen, communityOnly), ['community'])
})

test('nettoyage de seen : rien sans apps complet, aucune relecture pour un membre', () => {
  const seen = prefs({ seen: ['content', 'community', 'clip', 'chain'] })
  for (const apps of [undefined, null, {}, { content: true, community: true }]) {
    assert.equal(launcherPrunedSeen(seen, apps), null)
    assert.equal(launcherRecheckSeen(3, apps), false)
  }
  const communityOnly = { ...member, content: false }
  assert.equal(launcherRecheckSeen(1, communityOnly), false)
  assert.equal(launcherRecheckSeen(null, communityOnly), false)
  assert.equal(launcherRecheckSeen(undefined, communityOnly), false)
  assert.equal(launcherRecheckSeen(2, member), false)
  assert.equal(launcherRecheckSeen(4, admin), false)
})

test('Content seul et Community seul', () => {
  const contentOnly = { ...admin, community: false }
  assert.equal(homeMode(contentOnly), 'content')
  assert.deepEqual(launcherApps(contentOnly), ['content', 'clip', 'chain'])
  assert.equal(homeCount(contentOnly), 3)
  assert.equal(homeApp(contentOnly), 'content')
  const communityOnly = { ...member, content: false }
  assert.equal(homeMode(communityOnly), 'community')
  assert.deepEqual(launcherApps(communityOnly), ['community'])
  assert.equal(homeApp(communityOnly), 'community')
  assert.equal(homeCount(communityOnly), 1)
  assert.equal(showLauncher(communityOnly), false)
  assert.equal(showLauncher({ ...communityOnly, clip: true }), true)
  const contentAlone = { ...member, community: false }
  assert.equal(homeCount(contentAlone), 1)
  assert.equal(showLauncher(contentAlone), false)
  assert.equal(homeCount({ ...contentAlone, clip: true }), 2)
  assert.equal(showLauncher({ ...contentAlone, clip: true }), true)
})

test('apps partiel sans Content ni Community déclarés : la maison compte pour deux', () => {
  assert.deepEqual(launcherApps({ clip: false }), ['content', 'community'])
  assert.equal(homeCount({ clip: false }), 2)
  assert.equal(showLauncher({ clip: false }), true)
})

test('Content et Community retirés tous deux : maison complète, jamais une barre vide', () => {
  const none = { ...admin, content: false, community: false }
  assert.equal(homeMode(none), 'both')
  assert.deepEqual(launcherApps(none), ['content', 'community', 'clip', 'chain'])
  assert.equal(homeCount(none), 4)
  assert.equal(homeApp(none), 'content')
  assert.equal(homeMode({ content: false, community: false, clip: false, chain: false }), 'both')
})

test('préférences illisibles : valeurs par défaut', () => {
  assert.deepEqual(launcherPrefs(null), DEFAULT_APPS_PREFS)
  assert.deepEqual(launcherPrefs({ open: 'x', last: 'y', seen: 'z', portal_new: 'oui' }), DEFAULT_APPS_PREFS)
  assert.deepEqual(launcherPrefs({ open: 'chain', last: 'clip', seen: ['chain', 'x', 'content'], portal_new: false }),
    { open: 'chain', last: 'clip', seen: ['content', 'chain'], portal_new: false })
})
