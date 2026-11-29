import { test } from 'node:test'
import assert from 'node:assert/strict'
import { avatarBadge, backTo, pageTitle } from './nav.ts'
import { legacyTarget, SECTIONS } from './pages/settings/sections.ts'

test('titre de la page dans la barre du haut, rubriques des Réglages comprises', () => {
  assert.equal(pageTitle('/planning'), 'Planning')
  assert.equal(pageTitle('/videos/12'), 'Stats')
  assert.equal(pageTitle('/reglages'), 'Réglages')
  assert.equal(pageTitle('/reglages/preferences'), 'Préférences')
  assert.equal(pageTitle('/reglages/securite'), 'Sécurité et connexion')
  assert.equal(pageTitle('/a-valider'), 'À valider')
  assert.equal(pageTitle('/partage'), 'Partage')
  // Un préfixe ne vaut que pour un segment entier.
  assert.equal(pageTitle('/planningx'), null)
  assert.equal(pageTitle('/inconnue'), null)
  for (const s of SECTIONS) assert.equal(pageTitle(`/reglages/${s.id}`), s.label)
})

test('flèche de retour sur téléphone : composeur et rubriques des Réglages seulement', () => {
  assert.equal(backTo('/nouvelle'), '/planning')
  assert.equal(backTo('/reglages/compte'), '/reglages')
  assert.equal(backTo('/reglages'), null)
  assert.equal(backTo('/planning'), null)
})

test('pastille de l’avatar : les invitations comptées, le reste en simple point, jamais additionnés', () => {
  assert.deepEqual(avatarBadge({ invitations: 2, reconnect: 3, drafts: 7 }), { kind: 'count', n: 2 })
  assert.deepEqual(avatarBadge({ invitations: 0, reconnect: 1, drafts: 0 }), { kind: 'dot' })
  assert.deepEqual(avatarBadge({ invitations: 0, reconnect: 0, drafts: 4 }), { kind: 'dot' })
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0 }), null)
})

test('administration : titre de chaque rubrique, retour au tableau de bord ; nouveautés hors pastille de l’avatar', () => {
  assert.equal(pageTitle('/admin'), 'Administration')
  assert.equal(pageTitle('/admin/legal'), 'Textes légaux')
  assert.equal(pageTitle('/admin/nouveautes'), 'Nouveautés')
  assert.equal(pageTitle('/quoi-de-neuf'), 'Quoi de neuf')
  assert.equal(backTo('/admin/notifications'), '/admin')
  assert.equal(backTo('/admin'), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 3 }), null)
})

test('anciennes adresses de /reglages : vers la bonne rubrique', () => {
  assert.equal(legacyTarget('#notifications', ''), '/reglages/notifications')
  assert.equal(legacyTarget('#2fa', ''), '/reglages/securite')
  assert.equal(legacyTarget('#mot-de-passe', ''), '/reglages/compte')
  assert.equal(legacyTarget('#supprimer', ''), '/reglages/compte')
  assert.equal(legacyTarget('', '?avis=1'), '/reglages/aide?avis=1')
  assert.equal(legacyTarget('#notifications', '?avis=1'), '/reglages/aide?avis=1')
  assert.equal(legacyTarget('', ''), null)
  assert.equal(legacyTarget('#inconnue', '?x=1'), null)
})
