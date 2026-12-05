import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  badgesOf, choiceOf, countByStatus, eraseConfirmed, filterStories, historyLine, memberActions, needsStepUp, storiesActive, withChoice,
} from './logic.ts'
import type { AdminUser, UserStory } from '../../lib/api-admin'

const story = (id: number, over: Partial<UserStory> = {}): UserStory => ({
  id, title: `Story ${id}`, story: 'En tant que…', details: null, area: null, status: 'idea', priority: 'medium',
  created_at: '2026-12-01T10:00:00Z', updated_at: `2026-12-0${id}T10:00:00Z`, ...over,
})

const user = (over: Partial<AdminUser> = {}): AdminUser => ({
  id: 2, email: 'p@t.dev', name: 'P', avatar_url: null, created_at: '', last_login: null, is_active: true, is_superadmin: false,
  is_staff: false, cm_access: null, access: 'ok', waitlist: false, features: {}, role: 'member', status: 'active', ...over,
})

test('re-vérification demandée : 403 twofa_session_required seulement', () => {
  assert.equal(needsStepUp({ status: 403, message: 'twofa_session_required' }), true)
  assert.equal(needsStepUp({ status: 403, message: 'Réservé aux administrateurs' }), false)
  assert.equal(needsStepUp({ status: 401, message: 'twofa_session_required' }), false)
})

test('stories : filtre par état et texte, priorité haute puis plus récentes', () => {
  const items = [story(1, { priority: 'low' }), story(2), story(3, { priority: 'high', status: 'planned' }), story(4, { title: 'Admin mobile' })]
  assert.deepEqual(filterStories(items, null, '').map(s => s.id), [3, 4, 2, 1])
  assert.deepEqual(filterStories(items, 'planned', '').map(s => s.id), [3])
  assert.deepEqual(filterStories(items, null, 'mobile').map(s => s.id), [4])
  assert.deepEqual(filterStories(items, null, '#2').map(s => s.id), [2])
  const c = countByStatus(items)
  assert.equal(c.idea, 3); assert.equal(c.planned, 1)
  assert.equal(storiesActive({ idea: 2, planned: 1, in_progress: 1, done: 9 }), 4)
})

test('historique : états et priorités en clair', () => {
  assert.deepEqual(historyLine({ kind: 'status', field: 'status', old_value: 'idea', new_value: 'in_progress' }),
    { text: 'État : {avant} → {apres}', vars: { avant: 'Idée', apres: 'En cours' } })
  assert.equal(historyLine({ kind: 'edited', field: 'title', old_value: 'a', new_value: 'b' }).vars.champ, 'titre')
})

test('utilisateurs : actions, badges et exceptions comme le site', () => {
  assert.deepEqual(memberActions(user(), 1), ['waitlist', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ status: 'waitlist' }), 1), ['give', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ id: 1, is_superadmin: true }), 1), [])
  assert.deepEqual(memberActions(user({ owner: true }), 1), [])
  assert.deepEqual(badgesOf(user({ status: 'waitlist', access: 'waitlist' })).map(b => b.label), ['Liste d’attente'])
  const u = withChoice(user({ features: { flags: { on: false, source: 'auto', override: null, note: null } } }), 'flags', 'on')
  assert.equal(choiceOf(u.features.flags), 'on')
  assert.equal(u.features.flags.source, 'user')
})

test('RGPD : le mot de confirmation', () => {
  assert.equal(eraseConfirmed(' effacer '), true)
  assert.equal(eraseConfirmed('EFFACE'), false)
})
