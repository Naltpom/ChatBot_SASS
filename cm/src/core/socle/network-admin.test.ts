// FICHIER COPIÉ depuis shared/cm-core/socle/network-admin.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  adminUserPlatformsPath, isNetworkFeatureKey, kindNetworkLabels, kindScopeText, networkAccessSource, networkQuotaChanges,
  networkQuotaDraft, networkQuotaFallback, overrideChoice, overrideValue, sortAdminNetworks,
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
  assert.deepEqual(networkQuotaFallback({ kind: 'video', max_posts: 5, scope: 'user', global_max_posts: 20 }),
    ['globale : {n}', { n: 20 }])
  assert.deepEqual(networkQuotaFallback({ kind: 'video', max_posts: 5, scope: 'user', global_max_posts: null }),
    ['sans limite', {}])
  assert.deepEqual(networkQuotaFallback({ kind: 'story', max_posts: 3, scope: 'global', global_max_posts: 3 }),
    ['globale : {n}', { n: 3 }])
  assert.deepEqual(networkQuotaChanges(before, { ...before, 'instagram:video': '', 'instagram:story': '3' }),
    [{ platform: 'instagram', kind: 'video', max_posts: null }, { platform: 'instagram', kind: 'story', max_posts: 3 }])
  assert.deepEqual(networkQuotaChanges(before, before), [])
  assert.equal(networkQuotaChanges(before, { ...before, 'instagram:image': '2,5' }), null)
})

test('nature : réglage de la personne, réseaux qui l’acceptent', () => {
  const story = { kind: 'story', feature_key: 'kind_story', effective: true, user_override: null }
  const text = { kind: 'text', feature_key: 'kind_text', effective: true, user_override: null }
  const video = { kind: 'video', feature_key: null, effective: true, user_override: null }
  const nets = [
    { label: 'Instagram', kinds: [video, story] }, { label: 'Threads', kinds: [text] },
    { label: 'Facebook', kinds: [video, story, text] }, { label: 'Twitch', kinds: [] },
  ]
  assert.deepEqual(kindNetworkLabels(nets, 'kind_story'), ['Instagram', 'Facebook'])
  assert.deepEqual(kindNetworkLabels(nets, 'kind_audio'), [])
  assert.deepEqual(kindScopeText(nets, 'kind_text'), ['Réglage de la personne, valable sur : {networks}', { networks: 'Threads, Facebook' }])
})
