// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/apply-others.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { appliedSummary, GONE, initialPicked, otherChoices, othersToSend, type OtherTargetLike } from './apply-others.ts'

const t = (k: string, p: Record<string, string | number> = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const EDITABLE = ['DRAFT', 'SCHEDULED', 'PAUSED']
const tg = (id: number, platform: string, status: string, account_name = `Compte ${id}`): OtherTargetLike =>
  ({ id, platform, status, account_name, can_modify: EDITABLE.includes(status) || (status === 'PUBLISHED' && platform === 'youtube') })

test('otherChoices : la cible modifiée et les annulées exclues, ordre des plateformes, raison des cibles parties', () => {
  const targets = [tg(1, 'instagram', 'SCHEDULED'), tg(2, 'youtube', 'PUBLISHED'), tg(3, 'tiktok', 'PUBLISHED'),
    tg(4, 'facebook', 'CANCELLED'), tg(5, 'threads', 'PAUSED')]
  assert.deepEqual(otherChoices(1, targets), [
    { id: 3, platform: 'tiktok', name: 'TikTok', reason: GONE },
    { id: 2, platform: 'youtube', name: 'YouTube', reason: null },
    { id: 5, platform: 'threads', name: 'Threads', reason: null },
  ])
  assert.deepEqual(otherChoices(1, [targets[0]]), [])
})

test('otherChoices : deux comptes de la même plateforme portent le nom du compte', () => {
  const names = otherChoices(9, [tg(1, 'instagram', 'SCHEDULED', 'kiwi'), tg(2, 'instagram', 'DRAFT', 'ghost'), tg(3, 'tiktok', 'SCHEDULED')])
    .map(c => c.name)
  assert.deepEqual(names, ['TikTok', 'Instagram (kiwi)', 'Instagram (ghost)'])
})

test('initialPicked : toutes les cibles qui peuvent recevoir la modification', () => {
  assert.deepEqual(initialPicked(otherChoices(1, [tg(2, 'youtube', 'SCHEDULED'), tg(3, 'tiktok', 'INBOX'), tg(4, 'threads', 'DRAFT')])), [2, 4])
})

test('otherChoices : une API qui ne donne pas can_modify ne propose rien', () => {
  assert.deepEqual(otherChoices(1, [{ id: 2, platform: 'tiktok', status: 'SCHEDULED' }]), [])
})

test('othersToSend : rien quand la case est décochée ou vide', () => {
  assert.equal(othersToSend(false, [2]), undefined)
  assert.equal(othersToSend(true, []), undefined)
  assert.deepEqual(othersToSend(true, [2, 3]), [2, 3])
})

test('appliedSummary : plateformes reportées, puis une ligne par remarque de l’API', () => {
  const choices = otherChoices(1, [tg(2, 'tiktok', 'SCHEDULED'), tg(3, 'youtube', 'PUBLISHED'), tg(4, 'threads', 'SCHEDULED')])
  const report = [
    { id: 2, platform: 'tiktok', applied: true, note: null },
    { id: 3, platform: 'youtube', applied: true, note: "Déjà publiée : l'heure ne change pas." },
    { id: 4, platform: 'threads', applied: false, note: 'Rien à reporter sur cette plateforme.' },
  ]
  assert.deepEqual(appliedSummary(report, choices, t), [
    'Modification reportée sur TikTok et YouTube.',
    "YouTube : Déjà publiée : l'heure ne change pas.",
    'Threads : Rien à reporter sur cette plateforme.',
  ])
  assert.deepEqual(appliedSummary([], choices, t), [])
})
