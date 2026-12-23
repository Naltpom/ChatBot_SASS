// Registre des apps de l'app mobile : chaque écran et chaque onglet déclaré a son fichier de route, et la pile garde
// exactement les écrans connus (manifestes et écrans propres à la coque).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { APPS } from './index.ts'
import { TAB_NAMES } from '../lib/nav-logic.ts'

const routeFile = (name: string) => ['.tsx', '.ts'].some(ext => existsSync(new URL(`../app/${name}${ext}`, import.meta.url)))
const shellScreens = [...readFileSync(new URL('../shell/Gate.tsx', import.meta.url), 'utf8').matchAll(/<Stack\.Screen name="([^"]+)"/g)].map(m => m[1])

const SCREENS = ['(tabs)', 'login', 'auth', 'welcome', 'new', 'post/[id]', 'video/[id]', 'asset/[id]', 'accounts', 'people', 'videos',
  'settings/index', 'settings/preferences', 'settings/notifications', 'settings/security', 'settings/help', 'settings/apps',
  'settings/ai', 'settings/widgets', 'portal', 'chain/[id]', 'chain/edit', 'activity', 'account', 'storage', 'reset-password', 'oauth-return',
  'onboarding', 'blocked', 'whats-new', 'news/[id]', 'waitlist', 'maintenance', 'admin/index', 'admin/stories', 'admin/story/[id]',
  'admin/news', 'admin/users', 'admin/diffusion', 'admin/notifications', 'admin/legal', 'admin/rgpd']

test('la pile déclare les mêmes écrans, chacun une fois', () => {
  const all = [...shellScreens, ...APPS.flatMap(a => a.screens.map(s => s.name))]
  assert.deepEqual([...all].sort(), [...SCREENS].sort())
  assert.equal(all[0], '(tabs)')
})

test('chaque écran et chaque onglet a son fichier de route', () => {
  for (const s of APPS.flatMap(a => a.screens)) assert.ok(routeFile(s.name), s.name)
  for (const tab of APPS.flatMap(a => a.tabs)) assert.ok(routeFile(`(tabs)/${tab.name}`), tab.name)
})

test('chaque onglet du groupe (tabs) est déclaré par une seule app', () => {
  assert.deepEqual(APPS.flatMap(a => a.tabs.map(t => t.name)).sort(), [...TAB_NAMES].sort())
})
