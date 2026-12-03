import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { AdminFeature, AdminUser } from '../../api/admin'
import { badgesOf, choiceOf, defaultLabel, enabledOf, globalChoiceOf, overridesOf, withChoice } from './users-logic.ts'

const feat = (o: Partial<AdminFeature> = {}): AdminFeature => ({
  key: 'flags', label: 'Étiquettes', description: '', auto: '', default: null, env_forced: false, users_on: 0, users_off: 0, ...o,
})
const user = (o: Partial<AdminUser> = {}): AdminUser => ({
  id: 1, email: 'a@b.c', name: 'A', avatar_url: null, created_at: '2026-01-01T00:00:00Z', last_login: null, is_active: true,
  is_superadmin: false, is_staff: false, cm_access: null, access: 'ok', waitlist: false,
  features: { flags: { on: false, source: 'auto', override: null, note: null } }, ...o,
})

test('choix et valeur envoyée', () => {
  assert.equal(choiceOf({ override: null }), 'default')
  assert.equal(choiceOf({ override: true }), 'on')
  assert.equal(choiceOf({ override: false }), 'off')
  assert.equal(choiceOf(undefined), 'default')
  assert.equal(enabledOf('default'), null)
  assert.equal(enabledOf('auto'), null)
  assert.equal(enabledOf('on'), true)
  assert.equal(enabledOf('off'), false)
  assert.equal(globalChoiceOf({ default: null }), 'auto')
  assert.equal(globalChoiceOf({ default: false }), 'off')
})

test('libellé « Par défaut » avec sa valeur seulement sans exception', () => {
  assert.equal(defaultLabel({ on: true, source: 'auto', override: null, note: null }), 'Par défaut (oui)')
  assert.equal(defaultLabel({ on: false, source: 'default', override: null, note: null }), 'Par défaut (non)')
  assert.equal(defaultLabel({ on: true, source: 'user', override: true, note: null }), 'Par défaut')
  assert.equal(defaultLabel(undefined), 'Par défaut')
})

test('mise à jour optimiste', () => {
  const u = user()
  assert.deepEqual(withChoice(u, 'flags', 'on', feat()).features.flags, { on: true, source: 'user', override: true, note: null })
  assert.deepEqual(withChoice(u, 'flags', 'default', feat({ default: true })).features.flags, { on: true, source: 'default', override: null, note: null })
  assert.equal(withChoice(u, 'flags', 'off', feat({ env_forced: true })).features.flags.on, true)
  assert.equal(overridesOf(withChoice(u, 'flags', 'off', feat())), 1)
})

test('badges', () => {
  assert.deepEqual(badgesOf(user({ is_superadmin: true, is_staff: true })).map(b => b.label), ['Superadmin'])
  assert.deepEqual(badgesOf(user({ is_staff: true, cm_access: 'beta' })).map(b => b.label), ['Équipe', 'Bêta'])
  assert.deepEqual(badgesOf(user({ access: 'waitlist', is_active: false })).map(b => b.label), ['Liste d’attente', 'Désactivé'])
})
