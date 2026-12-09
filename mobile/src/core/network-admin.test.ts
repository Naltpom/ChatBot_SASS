// FICHIER COPIÉ depuis shared/cm-core/network-admin.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  adminUserPlatformsPath, isNetworkFeatureKey, networkAccessSource, networkQuotaChanges, networkQuotaDraft, networkQuotaFallback,
  overrideChoice, overrideValue, sortAdminNetworks,
} from './network-admin.ts'

test('adresse de la section Réseaux d’une personne', () => {
  assert.equal(adminUserPlatformsPath(12), '/api/cm/admin/users/12/platforms')
})

test('ordre : registre, Twitch, puis réseaux inconnus dans l’ordre reçu', () => {
  const out = sortAdminNetworks([{ platform: 'twitch' }, { platform: 'zz' }, { platform: 'youtube' }, { platform: 'aa' }, { platform: 'tiktok' }])
  assert.deepEqual(out.map(n => n.platform), ['tiktok', 'youtube', 'twitch', 'zz', 'aa'])
})

test('exception : Défaut / Activé / Désactivé', () => {
  assert.equal(overrideChoice(null), 'default')
  assert.equal(overrideChoice(true), 'on')
  assert.equal(overrideChoice(false), 'off')
  assert.equal(overrideValue('default'), null)
  assert.equal(overrideValue('on'), true)
  assert.equal(overrideValue('off'), false)
})

test('source de l’accès', () => {
  assert.equal(networkAccessSource({ effective: true, source: 'user', user_override: true }), 'Exception : activé pour cette personne')
  assert.equal(networkAccessSource({ effective: false, source: 'user', user_override: false }), 'Exception : désactivé pour cette personne')
  assert.equal(networkAccessSource({ effective: false, source: 'default', user_override: null }), 'Réglage global : désactivé')
  assert.equal(networkAccessSource({ effective: true, source: 'default', user_override: null }), 'Réglage global : activé')
})

test('fonctionnalités regroupées dans Réseaux : platform_* et kind_*', () => {
  assert.equal(isNetworkFeatureKey('platform_twitch'), true)
  assert.equal(isNetworkFeatureKey('kind_story'), true)
  assert.equal(isNetworkFeatureKey('app_clip'), false)
})

test('quotas : brouillon des règles personnelles, repli, changements', () => {
  const nets = [{ platform: 'instagram', quotas: [
    { kind: 'video', max_posts: 5, scope: 'user' as const }, { kind: 'story', max_posts: 10, scope: 'global' as const },
    { kind: 'image', max_posts: null, scope: null },
  ] }]
  const before = networkQuotaDraft(nets)
  assert.deepEqual(before, { 'instagram:video': '5', 'instagram:story': '', 'instagram:image': '' })
  assert.deepEqual(networkQuotaFallback(nets[0].quotas[1]), ['globale : {n}', { n: 10 }])
  assert.deepEqual(networkQuotaFallback(nets[0].quotas[2]), ['sans limite', {}])
  assert.deepEqual(networkQuotaChanges(before, { ...before, 'instagram:video': '', 'instagram:story': '3' }),
    [{ platform: 'instagram', kind: 'video', max_posts: null }, { platform: 'instagram', kind: 'story', max_posts: 3 }])
  assert.deepEqual(networkQuotaChanges(before, before), [])
  assert.equal(networkQuotaChanges(before, { ...before, 'instagram:image': '2,5' }), null)
})
