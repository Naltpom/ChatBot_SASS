// Registre des apps du site : chaque adresse a le titre, le retour et le libellé de flèche de la table figée
// nav-reference.json, et chaque route mène à une page qui existe.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { APPS } from './index.ts'
import type { AppRoute } from './define.ts'
import { backLabel, backTo, pageTitle, tabTitle } from '../shell/nav.ts'

const REFERENCE = JSON.parse(readFileSync(new URL('./nav-reference.json', import.meta.url), 'utf8')) as Record<string, [string | null, string | null, string | null]>

test('titre, retour et libellé du retour : les mêmes pour chaque adresse, superadmin ou non', () => {
  for (const [key, expected] of Object.entries(REFERENCE)) {
    const [path, su] = key.split('|')
    const back = backTo(path, su === 'true')
    assert.deepEqual([pageTitle(path, su === 'true'), back, back ? backLabel(back) : null], expected, key)
  }
})

test('titre de l\'onglet : adresse exacte seulement', () => {
  assert.equal(tabTitle('/stats'), 'Statistiques')
  assert.equal(tabTitle('/videos'), 'Vidéos')
  assert.equal(tabTitle('/videos/12'), null)
  assert.equal(tabTitle('/admin/chain/plans'), 'Plans de Chain Maker')
  assert.equal(tabTitle('/reglages/compte'), 'Mon compte')
  assert.equal(tabTitle('/inconnue'), null)
})

const flat = (routes: AppRoute[], base = ''): { path: string; route: AppRoute }[] => routes.flatMap(r => {
  const path = r.index ? `${base}#index` : r.path?.startsWith('/') ? r.path : `${base}/${r.path}`
  return [{ path, route: r }, ...flat(r.children ?? [], r.index ? base : path)]
})

test('chaque route a une page, une redirection ou des routes dessous, et aucune adresse en double', () => {
  const all = APPS.flatMap(a => flat(a.routes))
  for (const { path, route } of all) assert.ok(route.page || route.redirect || route.children, path)
  const paths = all.map(r => r.path)
  assert.deepEqual(paths.filter((p, i) => paths.indexOf(p) !== i), [])
})

test('chaque page chargée par une route existe', () => {
  const loaders = APPS.flatMap(a => [...flat(a.routes).map(r => r.route.page), a.frame].filter(Boolean).map(load => ({ app: a.id, load })))
  for (const { app, load } of loaders) {
    const spec = /import\('([^']+)'\)/.exec(String(load))?.[1]
    assert.ok(spec, String(load))
    const url = new URL(spec, new URL(`./${app}/`, import.meta.url))
    assert.ok(['.tsx', '.ts'].some(ext => existsSync(url.pathname + ext)), spec)
  }
})
