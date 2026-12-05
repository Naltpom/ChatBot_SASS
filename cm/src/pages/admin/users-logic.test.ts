import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { AdminFeature, AdminUser } from '../../api/admin'
import {
  badgesOf, brickGroupLabel, brickGroups, choiceOf, defaultLabel, enabledOf, featureDescription, featureLabel,
  globalChoiceOf, memberActions, memberLine, overridesOf, roleOf, statusOf, withChoice,
} from './users-logic.ts'

const feat = (o: Partial<AdminFeature> = {}): AdminFeature => ({
  key: 'flags', label: 'Étiquettes', description: '', auto: '', default: null, users_on: 0, users_off: 0, ...o,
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
  assert.equal(overridesOf(withChoice(u, 'flags', 'off', feat())), 1)
})

test('badges', () => {
  assert.deepEqual(badgesOf(user({ is_superadmin: true, is_staff: true })).map(b => b.label), ['Admin de CM'])
  assert.deepEqual(badgesOf(user({ is_superadmin: true, owner: true })).map(b => b.label), ['Propriétaire'])
  assert.deepEqual(badgesOf(user({ is_staff: true, cm_access: 'beta' })).map(b => b.label), ['Équipe', 'Bêta'])
  assert.deepEqual(badgesOf(user({ role: 'service', is_staff: true })).map(b => b.label), ['Service'])
  assert.deepEqual(badgesOf(user({ access: 'waitlist', is_active: false })).map(b => b.label), ['Liste d’attente', 'Désactivé'])
  // Refusée : ni « Bêta » ni « Liste d'attente » (l'accès répond pourtant « waitlist »).
  assert.deepEqual(badgesOf(user({ status: 'blocked', access: 'waitlist', cm_access: 'beta' })).map(b => b.label), ['Refusé'])
})

test('rôle et adhésion', () => {
  assert.equal(roleOf(user()), 'member')
  assert.equal(roleOf(user({ is_superadmin: true, role: 'admin' })), 'admin')
  assert.equal(roleOf(user({ owner: true })), 'admin')
  assert.equal(roleOf(user({ role: 'service' })), 'service')
  assert.equal(statusOf(user({ status: 'blocked' })), 'blocked')
  assert.equal(statusOf(user({ status: null, access: 'waitlist' })), null)
  // API plus ancienne (sans `status`) : déduit de l'accès.
  assert.equal(statusOf(user({ access: 'waitlist' })), 'waitlist')
  assert.equal(statusOf(user({ cm_access: 'beta' })), 'active')
  assert.equal(statusOf(user()), null)
  assert.deepEqual(memberLine(user({ role: 'member', status: 'active' })), ['Membre', 'Accès donné'])
  assert.deepEqual(memberLine(user({ owner: true, is_superadmin: true, status: 'active' })), ['Propriétaire', 'Accès donné'])
})

test('actions de la fiche', () => {
  assert.deepEqual(memberActions(user({ owner: true, is_superadmin: true, status: 'active' }), 2), [])
  assert.deepEqual(memberActions(user({ role: 'member', status: 'active' }), 2), ['waitlist', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ role: 'member', status: 'waitlist' }), 2), ['give', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ role: 'member', status: 'blocked' }), 2), ['give', 'waitlist', 'admin'])
  assert.deepEqual(memberActions(user({ is_superadmin: true, role: 'admin', status: 'active' }), 2), ['waitlist', 'block', 'unadmin'])
  // Soi-même : rien qui retire son accès ou son rôle d'admin.
  assert.deepEqual(memberActions(user({ id: 2, is_superadmin: true, role: 'admin', status: 'active' }), 2), [])
  assert.deepEqual(memberActions(user({ id: 2, role: 'service', status: 'waitlist' }), 2), ['give'])
})

test('libellé et description dans la langue, repli sur le français puis sur la clé', () => {
  const brick = feat({ key: 'brick.content.post.publish', label: 'Publier', label_en: 'Publish', description: 'publier', description_en: 'publish' })
  assert.equal(featureLabel(brick, 'en'), 'Publish')
  assert.equal(featureLabel(brick, 'fr'), 'Publier')
  assert.equal(featureDescription(brick, 'en'), 'publish')
  assert.equal(featureLabel(feat({ label_en: null }), 'en'), 'Étiquettes')
  assert.equal(featureDescription(feat({ description: 'trier' }), 'en'), 'trier')
  assert.equal(featureLabel(feat({ key: 'brick.x.y.z', label: '' }), 'fr'), 'brick.x.y.z')
})

test('briques groupées par fournisseur dans l’ordre de l’API', () => {
  const groups = brickGroups([
    feat({ key: 'brick.content.post.publish', group: 'content' }),
    feat({ key: 'brick.community.comment.reply', group: 'community' }),
    feat({ key: 'brick.content.target.retry', group: 'content' }),
    feat({ key: 'brick.twitch.stream.online' }),
  ])
  assert.deepEqual(groups.map(g => [g.group, g.items.map(f => f.key)]), [
    ['content', ['brick.content.post.publish', 'brick.content.target.retry']],
    ['community', ['brick.community.comment.reply']],
    ['twitch', ['brick.twitch.stream.online']],
  ])
  assert.deepEqual(brickGroups([]), [])
})

test('nom d’un groupe de briques, repli sur l’identifiant du fournisseur', () => {
  assert.equal(brickGroupLabel('content'), 'Content : publications et vidéos')
  assert.equal(brickGroupLabel('community'), 'Community : commentaires et messages')
  assert.equal(brickGroupLabel('account'), 'Comptes : abonnés et connexion')
  assert.equal(brickGroupLabel('storage'), 'Stockage : Drive')
  assert.equal(brickGroupLabel('library'), 'Bibliothèque : nouvelles vidéos des dossiers')
  assert.equal(brickGroupLabel('webhook'), 'Webhooks : appels d’URL')
  assert.equal(brickGroupLabel('twitch'), 'twitch')
})
