// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-access.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CLIP_ERROR, GUEST_LIMITS, canLaunch, canUseSource, claudeReady, clipErrorCode, clipRights, clipSources, clipTabOf, clipTabs, costUserLabel,
  guestLimitValue, isAdminSettings, quotaLines, sourceTooLong,
} from './clip-access.ts'
import type { ClipQuota, LaunchSettings, Settings } from './clip.ts'

const guest = clipRights({ appsClip: true, clipRelay: false, admin: false })
const friend = clipRights({ appsClip: true, clipRelay: true, admin: false })
const admin = clipRights({ admin: true })
const none = clipRights({ appsClip: false, clipRelay: true, admin: false })

const quota = (left: Partial<ClipQuota['left']> = {}): ClipQuota => ({
  limits: { projects_day: 3, active: 1, minutes_day: 120, minutes_video: 60, claude_day: 20, keep: 10 },
  used: { projects: 1, minutes: 45, claude: 0, active: 0 },
  left: { projects: 2, minutes: 75, claude: 20, active: 1, ...left },
  resets_at: '2026-12-07T00:00:00+01:00',
})
const launch = (p: Partial<LaunchSettings> = {}): LaunchSettings => ({
  clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', instructions: '', language: 'auto', whisper_model: 'base',
  whisper_models: ['base'], max_source_min: 90, montage_auto: true, review: true, sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13,
  access: { admin: false, relay: false }, quota: quota(), ...p,
})

test('droits : Clip sans recherche, avec recherche, admin, sans Clip', () => {
  assert.deepEqual(guest, { clip: true, relay: false, admin: false })
  assert.deepEqual(friend, { clip: true, relay: true, admin: false })
  assert.deepEqual(admin, { clip: true, relay: true, admin: true })
  assert.deepEqual(none, { clip: false, relay: false, admin: false }, '« recherche et liens » sans Clip ne donne rien')
})

test('droits : access de GET /settings fait foi sur /config', () => {
  assert.deepEqual(clipRights({ appsClip: false, clipRelay: true, admin: true, access: { admin: false, relay: false } }),
    { clip: true, relay: false, admin: false })
  assert.deepEqual(clipRights({ access: { admin: false, relay: true } }), { clip: true, relay: true, admin: false })
  assert.deepEqual(clipRights({ access: { admin: true, relay: false } }), { clip: true, relay: true, admin: true })
})

test('onglets : Nouveau et Projets toujours, Réglages pour un admin seulement', () => {
  assert.deepEqual(clipTabs(guest), ['nouveau', 'projets'])
  assert.deepEqual(clipTabs(friend), ['nouveau', 'projets'])
  assert.deepEqual(clipTabs(admin), ['nouveau', 'projets', 'reglages'])
  assert.deepEqual(clipTabs(none), [])
})

test('onglet de ?onglet= : non permis ou inconnu → Nouveau', () => {
  assert.equal(clipTabOf('reglages', guest), 'nouveau')
  assert.equal(clipTabOf('reglages', admin), 'reglages')
  assert.equal(clipTabOf('projets', guest), 'projets')
  assert.equal(clipTabOf(null, admin), 'nouveau')
  assert.equal(clipTabOf('autre', admin), 'nouveau')
})

test('sources : import toujours ; recherche, filtres, tendances, lien et lien + fichier avec « recherche et liens »', () => {
  assert.deepEqual(clipSources(guest), ['upload'])
  assert.deepEqual(clipSources(friend), ['upload', 'search', 'filters', 'trending', 'url', 'url_upload'])
  assert.deepEqual(clipSources(admin), clipSources(friend))
  assert.deepEqual(clipSources(none), [])
  for (const s of ['search', 'filters', 'trending', 'url', 'url_upload'] as const) assert.equal(canUseSource(guest, s), false, s)
  assert.equal(canUseSource(guest, 'upload'), true)
})

test('réglages d’admin et Claude au lancement', () => {
  const adm = { ...launch({ access: { admin: true, relay: true }, quota: null }), has_key: false } as unknown as Settings
  assert.equal(isAdminSettings(adm), true)
  assert.equal(isAdminSettings(launch()), false)
  assert.equal(claudeReady(adm), false)
  assert.equal(claudeReady({ ...adm, has_key: true }), true)
  assert.equal(claudeReady(launch()), true, 'un invité ne voit pas la clé')
  assert.equal(claudeReady(null), false)
})

test('codes des refus de Clip Maker', () => {
  assert.equal(clipErrorCode({ code: 'clip_quota', message: 'Limite du jour atteinte' }), CLIP_ERROR.quota)
  assert.equal(clipErrorCode({ code: 'clip_relay_off', message: '…' }), 'clip_relay_off')
  assert.equal(clipErrorCode({ code: 'admin_only' }), 'admin_only')
  assert.equal(clipErrorCode({ code: 'clip_off' }), 'clip_off')
  assert.equal(clipErrorCode({ code: 'twofa_session_required' }), null)
  assert.equal(clipErrorCode('clip_quota'), null)
  assert.equal(clipErrorCode(null), null)
})

test('ce qui reste aujourd’hui : « 2 projets, 75 min » et la durée par vidéo', () => {
  assert.deepEqual(quotaLines(quota()), [
    { text: 'Reste aujourd’hui : {projects} projets, {minutes} min', vars: { projects: 2, minutes: 75 }, tone: 'muted' },
    { text: '{n} min au plus par vidéo.', vars: { n: 60 }, tone: 'muted' },
  ])
  assert.equal(quotaLines(quota({ projects: 1, minutes: 12.9 }))[0].text, 'Reste aujourd’hui : {projects} projet, {minutes} min')
  assert.deepEqual(quotaLines(quota({ minutes: 12.9 }))[0].vars, { projects: 2, minutes: 12 })
  assert.deepEqual(quotaLines(null), [], 'admin : aucune limite')
  assert.equal(canLaunch(null), true)
  assert.equal(canLaunch(quota()), true)
})

test('limites atteintes : les mots des refus de l’API, lancement bloqué', () => {
  const day = quotaLines(quota({ projects: 0 }))
  assert.deepEqual(day, [{ text: 'Limite du jour atteinte : {n} projets par jour. De nouveau possible demain.', vars: { n: 3 }, tone: 'danger' }])
  assert.equal(canLaunch(quota({ projects: 0 })), false)
  assert.equal(quotaLines(quota({ minutes: 0 }))[0].text, 'Limite du jour atteinte : {n} min de vidéo par jour. De nouveau possible demain.')
  assert.equal(canLaunch(quota({ minutes: 0 })), false)
  const busy = quotaLines(quota({ active: 0 }))
  assert.equal(busy.at(-1)?.text, 'Un projet en file ou en cours : le suivant pourra partir à sa fin.')
  assert.equal(busy.at(-1)?.tone, 'warn')
  assert.equal(canLaunch(quota({ active: 0 })), false)
  const one = quota({ projects: 0 })
  one.limits.projects_day = 1
  assert.equal(quotaLines(one)[0].text, 'Limite du jour atteinte : {n} projet par jour. De nouveau possible demain.')
})

test('vidéo trop longue : la limite la plus basse l’emporte', () => {
  const s = launch()
  assert.equal(sourceTooLong({ duration: 30 * 60 }, s), null)
  assert.deepEqual(sourceTooLong({ duration: 61 * 60 }, s), { text: 'Vidéo trop longue : {n} min au plus par vidéo.', vars: { n: 60 }, tone: 'danger' })
  assert.deepEqual(sourceTooLong({ duration: 50 * 60 }, launch({ quota: quota({ minutes: 40.5 }) })),
    { text: 'Vidéo plus longue que ce qui reste aujourd’hui ({n} min).', vars: { n: 40 }, tone: 'danger' })
  assert.deepEqual(sourceTooLong({ duration: 100 * 60 }, launch({ quota: null })), { text: 'Vidéo plus longue que la limite ({n} min).', vars: { n: 90 }, tone: 'danger' })
  assert.equal(sourceTooLong({ duration: null }, s), null)
  assert.equal(sourceTooLong({ duration: 100 * 60 }, null), null)
})

test('limites des invités : six réglages, valeur saisie dans les bornes de l’API', () => {
  assert.deepEqual(GUEST_LIMITS.map(l => l.key),
    ['guest_projects_day', 'guest_active', 'guest_minutes_day', 'guest_minutes_video', 'guest_claude_day', 'guest_keep'])
  assert.equal(guestLimitValue('guest_projects_day', '5'), 5)
  assert.equal(guestLimitValue('guest_projects_day', ' 50 '), 50)
  assert.equal(guestLimitValue('guest_projects_day', '51'), null)
  assert.equal(guestLimitValue('guest_projects_day', '0'), null)
  assert.equal(guestLimitValue('guest_claude_day', '0'), 0, 'aucun appel de Claude permis')
  assert.equal(guestLimitValue('guest_minutes_day', '1440'), 1440)
  assert.equal(guestLimitValue('guest_active', '2.5'), null)
  assert.equal(guestLimitValue('guest_keep', ''), null)
  assert.equal(guestLimitValue('guest_keep', '-1'), null)
})

test('dépenses par personne : nom, e-mail, numéro, ou sans personne', () => {
  assert.deepEqual(costUserLabel({ user_id: 4, name: 'Léa', email: 'lea@example.com' }), { name: 'Léa' })
  assert.deepEqual(costUserLabel({ user_id: 4, name: null, email: 'lea@example.com' }), { name: 'lea@example.com' })
  assert.deepEqual(costUserLabel({ user_id: 4, name: '', email: null }), { text: 'Personne n° {id}', vars: { id: 4 } })
  assert.deepEqual(costUserLabel({ user_id: null, name: null, email: null }), { text: 'Sans personne connue', vars: {} })
})
