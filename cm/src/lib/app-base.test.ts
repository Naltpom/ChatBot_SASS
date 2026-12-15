import { test } from 'node:test'
import assert from 'node:assert/strict'
import { APP_BASE, openAddress, routerPath, zoneExit } from './app-base.ts'

const site = new Set(['/', '/cgv', '/en', '/fonctionnalites'])
const isSite = (p: string) => site.has(p)

test('openAddress laisse la vitrine à la racine', () => {
  assert.deepEqual(openAddress('/', isSite), { zone: 'site', pathname: '/' })
  assert.deepEqual(openAddress('/cgv', isSite), { zone: 'site', pathname: '/cgv' })
})

test('openAddress garde une adresse déjà sous le préfixe', () => {
  assert.deepEqual(openAddress(APP_BASE, isSite), { zone: 'app', pathname: APP_BASE })
  assert.deepEqual(openAddress(`${APP_BASE}/planning`, isSite), { zone: 'app', pathname: `${APP_BASE}/planning` })
})

test('openAddress place un lien d’e-mail ou un retour OAuth sous le préfixe', () => {
  assert.deepEqual(openAddress('/partage', isSite), { zone: 'app', pathname: `${APP_BASE}/partage` })
  assert.deepEqual(openAddress('/youtube/callback', isSite), { zone: 'app', pathname: `${APP_BASE}/youtube/callback` })
  assert.deepEqual(openAddress('/connexion', isSite), { zone: 'app', pathname: `${APP_BASE}/connexion` })
})

test('openAddress ne prend pas un chemin qui commence seulement comme le préfixe', () => {
  assert.equal(openAddress(`${APP_BASE}s`, isSite).pathname, `${APP_BASE}${APP_BASE}s`)
})

test('zoneExit envoie dans l’app un lien de la vitrine vers une page de l’app', () => {
  assert.equal(zoneExit('site', '/connexion', isSite), `${APP_BASE}/connexion`)
  assert.equal(zoneExit('site', '/cgv', isSite), null)
  assert.equal(zoneExit('site', '/', isSite), null)
})

test('zoneExit sort de l’app vers une page de la vitrine, sauf l’accueil de l’app', () => {
  assert.equal(zoneExit('app', '/cgv', isSite), '/cgv')
  assert.equal(zoneExit('app', '/en', isSite), '/en')
  assert.equal(zoneExit('app', '/', isSite), null)
  assert.equal(zoneExit('app', '/planning', isSite), null)
})

test('routerPath retire le préfixe de l’app, et seulement lui', () => {
  assert.equal(routerPath(`${APP_BASE}/bibliotheque`), '/bibliotheque')
  assert.equal(routerPath(APP_BASE), '/')
  assert.equal(routerPath('/cgv'), '/cgv')
  assert.equal(routerPath(`${APP_BASE}s/x`), `${APP_BASE}s/x`)
})
