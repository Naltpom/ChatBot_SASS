// FICHIER COPIÉ depuis shared/cm-core/apps/admin/users/admin-profile.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  PROFILE_TABS, appsExceptionCount, appsOpenCount, gridQuotaChanges, kindFeatures, networkQuotaGrid, networksOpenCount, parseProfileTab,
  parseQuotaCell, personalRuleCount, profileTabSummary, quotaRuleDraft,
} from './admin-profile.ts'
import type { AdminNetwork, AdminNetworkQuota } from '../../../socle/network-admin.ts'

const feat = (key: string, on = true, override: boolean | null = null) => ({ key, on, override })

test('onglets : ordre, valeur lue dans l’adresse, inconnue ou absente → Apps', () => {
  assert.deepEqual([...PROFILE_TABS], ['apps', 'reseaux', 'quotas', 'stockage'])
  assert.equal(parseProfileTab('reseaux'), 'reseaux')
  assert.equal(parseProfileTab('stockage'), 'stockage')
  assert.equal(parseProfileTab('inconnu'), 'apps')
  assert.equal(parseProfileTab(''), 'apps')
  assert.equal(parseProfileTab(null), 'apps')
  assert.equal(parseProfileTab(undefined), 'apps')
})

test('apps ouvertes : app sans accès réglable ouverte, app refusée fermée', () => {
  const apps = [
    { access: feat('app_content'), features: [] },
    { access: null, features: [] },
    { access: feat('app_clip', false, false), features: [] },
    { access: feat('app_chain', false), features: [] },
  ]
  assert.deepEqual(appsOpenCount(apps), { open: 2, total: 4 })
  assert.deepEqual(appsOpenCount([]), { open: 0, total: 0 })
})

test('exceptions de l’onglet Apps : accès et fonctionnalités, kind_* et platform_* exclus', () => {
  const apps = [
    { access: feat('app_content', true, true), features: [
      feat('planning', true, true), feat('kind_story', false, false), feat('platform_tiktok', false, false), feat('stats'),
    ] },
    { access: null, features: [feat('inbox', false, false)] },
    { access: feat('app_clip', false, false), features: [feat('clip_editor', true, true)] },
    { access: feat('app_chain'), features: [feat('chain_hooks')] },
  ]
  assert.equal(appsExceptionCount(apps), 5)
  assert.equal(appsExceptionCount([{ access: null, features: [feat('kind_text', true, true)] }]), 0)
  assert.equal(appsExceptionCount([]), 0)
})

test('natures réglables : kind_* seulement, sans doublon, dans l’ordre reçu', () => {
  const story = { ...feat('kind_story', false, false), label: 'Story' }
  const apps = [
    { features: [{ ...feat('planning'), label: 'Planning' }, story, { ...feat('platform_x'), label: 'X' }] },
    { features: [{ ...feat('kind_text'), label: 'Texte' }, { ...story, label: 'Story (doublon)' }] },
  ]
  const out = kindFeatures(apps)
  assert.deepEqual(out.map(f => f.key), ['kind_story', 'kind_text'])
  assert.equal(out[0], story)
  assert.deepEqual(kindFeatures([{ features: [feat('stats')] }]), [])
})

const access = (effective: boolean): AdminNetwork['access'] => ({ effective, source: 'default', user_override: null })
const quota = (kind: string, max_posts: number | null = null, scope: AdminNetworkQuota['scope'] = null): AdminNetworkQuota =>
  ({ kind, max_posts, scope })
const net = (platform: string, effective: boolean, quotas: AdminNetworkQuota[]) => ({ platform, access: access(effective), quotas })

test('réseaux ouverts d’après l’accès effectif', () => {
  assert.deepEqual(networksOpenCount([net('instagram', true, []), net('tiktok', false, []), net('twitch', true, [])]),
    { open: 2, total: 3 })
  assert.deepEqual(networksOpenCount([]), { open: 0, total: 0 })
})

test('grille des quotas : réseaux ouverts dans l’ordre affiché, colonnes stables, nature non acceptée = null', () => {
  const igStory = quota('story', 10, 'global')
  const nets = [
    net('threads', true, [quota('text', 3, 'user'), quota('image')]),
    net('tiktok', false, [quota('video', 1, 'user'), quota('carousel')]),
    net('instagram', true, [quota('video', 5, 'user'), igStory, quota('image')]),
  ]
  const grid = networkQuotaGrid(nets)
  assert.deepEqual(grid.rows.map(r => r.network.platform), ['instagram', 'threads'])
  assert.deepEqual(grid.columns, ['video', 'story', 'image', 'text'])
  assert.deepEqual(grid.rows[0].cells.map(c => c?.max_posts ?? null), [5, 10, null, null])
  assert.equal(grid.rows[0].cells[1], igStory)
  assert.equal(grid.rows[0].cells[2]?.kind, 'image')
  assert.equal(grid.rows[0].cells[3], null)
  assert.deepEqual(grid.rows[1].cells.map(c => (c ? c.kind : null)), [null, null, 'image', 'text'])
  assert.equal(grid.columns.includes('carousel'), false)
  assert.deepEqual(networkQuotaGrid([net('tiktok', false, [quota('video')])]), { columns: [], rows: [] })
})

test('règles personnelles : comptées sur les règles du profil, communes et réseaux fermés compris', () => {
  const rules = [
    { platform: 'instagram', kind: 'video', max_posts: 50 },
    { platform: '*', kind: 'story', max_posts: 2 },
    { platform: 'tiktok', kind: '*', max_posts: 0 },
    { platform: 'threads', kind: 'text', max_posts: null },
  ]
  assert.equal(personalRuleCount(rules), 3)
  assert.equal(personalRuleCount([]), 0)
})

test('règle personnelle au-dessus de la globale : comptée et préremplie même si la globale s’applique', () => {
  // GET …/platforms rend alors cette case en `scope: 'global'`.
  const rules = [{ platform: 'instagram', kind: 'video', max_posts: 50 }]
  assert.equal(personalRuleCount(rules), 1)
  assert.deepEqual(quotaRuleDraft(rules), { 'instagram:video': '50' })
})

test('brouillon de la grille : règles exactes seulement, `*` ignorée', () => {
  const rules = [
    { platform: 'instagram', kind: 'video', max_posts: 5 },
    { platform: 'instagram', kind: 'story', max_posts: 0 },
    { platform: '*', kind: 'story', max_posts: 2 },
    { platform: 'tiktok', kind: '*', max_posts: 1 },
    { platform: 'threads', kind: 'text', max_posts: null },
  ]
  assert.deepEqual(quotaRuleDraft(rules), { 'instagram:video': '5', 'instagram:story': '0' })
  assert.deepEqual(quotaRuleDraft([]), {})
})

test('case de la grille : vide → null, entier positif ou nul, le reste invalide', () => {
  assert.equal(parseQuotaCell(undefined), null)
  assert.equal(parseQuotaCell('  '), null)
  assert.equal(parseQuotaCell(' 12 '), 12)
  assert.equal(parseQuotaCell('0'), 0)
  for (const bad of ['-1', '2.5', 'abc', '1e3']) assert.equal(parseQuotaCell(bad), undefined)
})

test('envoi de la grille : cases affichées et changées seulement, vide → null, invalide → rien', () => {
  const before = { 'instagram:video': '5', 'instagram:story': '2', 'tiktok:video': '1' }
  const open = [net('instagram', true, [quota('video', 5, 'user'), quota('story', 2, 'user'), quota('image')]), net('tiktok', true, [quota('video', 1, 'user')])]
  const draft = { ...before, 'instagram:video': '5', 'instagram:story': '', 'instagram:image': '7', 'tiktok:video': '3' }
  assert.deepEqual(gridQuotaChanges(before, draft, networkQuotaGrid(open)), [
    { platform: 'tiktok', kind: 'video', max_posts: 3 },
    { platform: 'instagram', kind: 'story', max_posts: null },
    { platform: 'instagram', kind: 'image', max_posts: 7 },
  ])
  // TikTok fermé après la saisie : sa case ne part pas, même invalide.
  const closed = [open[0], net('tiktok', false, [quota('video', 1, 'user')])]
  assert.deepEqual(gridQuotaChanges(before, { ...draft, 'tiktok:video': 'abc' }, networkQuotaGrid(closed)), [
    { platform: 'instagram', kind: 'story', max_posts: null },
    { platform: 'instagram', kind: 'image', max_posts: 7 },
  ])
  assert.deepEqual(gridQuotaChanges(before, before, networkQuotaGrid(open)), [])
  assert.equal(gridQuotaChanges(before, { ...before, 'instagram:image': '2.5' }, networkQuotaGrid(open)), null)
})

test('résumés des onglets : rien à 0 ni sans données chargées, « sans limite » pour le stockage sans quota', () => {
  const d = { exceptions: 0, networks: null, rules: 0, storage: null }
  for (const tab of PROFILE_TABS) assert.equal(profileTabSummary(tab, d), null)
  assert.deepEqual(profileTabSummary('apps', { ...d, exceptions: 1 }), ['1 exception', { n: 1 }])
  assert.deepEqual(profileTabSummary('apps', { ...d, exceptions: 3 }), ['{n} exceptions', { n: 3 }])
  assert.deepEqual(profileTabSummary('reseaux', { ...d, networks: { open: 0, total: 5 } }), ['{open} / {total}', { open: 0, total: 5 }])
  assert.equal(profileTabSummary('reseaux', { ...d, networks: { open: 0, total: 0 } }), null)
  assert.deepEqual(profileTabSummary('quotas', { ...d, rules: 1 }), ['1 règle perso', { n: 1 }])
  assert.deepEqual(profileTabSummary('quotas', { ...d, rules: 2 }), ['{n} règles perso', { n: 2 }])
  assert.deepEqual(profileTabSummary('stockage', { ...d, storage: 0 }), ['{percent} %', { percent: 0 }])
  assert.deepEqual(profileTabSummary('stockage', { ...d, storage: 'unlimited' }), ['sans limite', {}])
})
