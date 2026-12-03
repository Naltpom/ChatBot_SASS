import { test } from 'node:test'
import assert from 'node:assert/strict'
import { activeSide, contentMax, isWide, showsSidebar, sideItems, sideMove, CONTENT_MAX, WIDE_MIN } from './layout-logic.ts'

test('barre latérale : web à partir de 1 024 px seulement, jamais en natif (tablette comprise)', () => {
  assert.equal(WIDE_MIN, 1024)
  assert.equal(isWide('web', 1024), true)
  assert.equal(isWide('web', 1440), true)
  assert.equal(isWide('web', 1023), false)
  assert.equal(isWide('web', 390), false)
  for (const os of ['ios', 'android']) for (const w of [390, 1024, 1366]) assert.equal(isWide(os, w), false, `${os} ${w}`)
})

test('largeur du contenu : 820 comme avant sous le seuil, plus large à côté de la barre latérale', () => {
  assert.equal(contentMax(false), 820)
  assert.equal(CONTENT_MAX, 820)
  assert.ok(contentMax(true) > 820)
})

test('pas de barre latérale sur la connexion, l’inscription et les écrans d’attente', () => {
  assert.equal(showsSidebar(['(tabs)'], true), true)
  assert.equal(showsSidebar(['settings', 'help'], true), true)
  assert.equal(showsSidebar(['(tabs)'], false), false)
  for (const s of ['login', 'onboarding', 'welcome', 'waitlist', 'maintenance', 'blocked', 'reset-password', 'join']) assert.equal(showsSidebar([s], true), false, s)
})

test('entrées : celles du site, Commentaires et Assistant selon les fonctions', () => {
  const all = sideItems({ comments: true, assistant: true, whatsNew: true })
  assert.deepEqual(all.main.map(i => i.key), ['planning', 'stats', 'comments', 'assistant'])
  assert.deepEqual(all.manage.map(i => i.key), ['drafts', 'accounts', 'people', 'library'])
  assert.deepEqual(all.foot.map(i => i.key), ['settings', 'whats-new', 'help'])
  const few = sideItems({ comments: false, assistant: false, whatsNew: false })
  assert.deepEqual(few.main.map(i => i.key), ['planning', 'stats'])
  assert.deepEqual(few.foot.map(i => i.key), ['settings', 'help'])
})

test('entrée allumée : la plus précise gagne', () => {
  const s = sideItems({ comments: true, assistant: true, whatsNew: true })
  const items = [...s.main, ...s.manage, ...s.foot]
  const cases: [string, string | null][] = [
    ['/', 'planning'], ['/stats', 'stats'], ['/videos', 'stats'], ['/video/12', 'stats'], ['/comments', 'comments'],
    ['/drafts', 'drafts'], ['/accounts', 'accounts'], ['/account-sheet/tiktok:3', 'accounts'], ['/people', 'people'],
    ['/library', 'library'], ['/asset/4', 'library'], ['/settings', 'settings'], ['/settings/security', 'settings'],
    ['/settings/help', 'help'], ['/account', 'settings'], ['/storage', 'settings'], ['/whats-new', 'whats-new'],
    ['/activity', null], ['/new', null], ['/post/4', null], ['/stats/', 'stats'],
  ]
  for (const [p, k] of cases) assert.equal(activeSide(p, items), k, p)
})

test('déplacement : la pile se referme au-dessus des onglets, puis onglet ou écran', () => {
  const s = sideItems({ comments: true, assistant: false, whatsNew: false })
  const stats = s.main[1], people = s.manage[2]
  assert.deepEqual(sideMove(stats, true), { dismiss: false, how: 'navigate' })
  assert.deepEqual(sideMove(stats, false), { dismiss: true, how: 'navigate' })
  assert.deepEqual(sideMove(people, true), { dismiss: false, how: 'push' })
  assert.deepEqual(sideMove(people, false), { dismiss: true, how: 'push' })
})
