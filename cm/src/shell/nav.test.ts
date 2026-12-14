import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { avatarBadge, backLabel, backTo, badgeKeys, desktopAvatarBadge, driveMatters, pageTitle } from './nav.ts'
import { clipMakerPath } from '../apps/clip/manifest.ts'
import { podcastShowPath } from '../apps/content/manifest.ts'
import { legacyTarget, SECTIONS } from '../pages/settings/sections.ts'

/** Clés du dictionnaire anglais, lues comme scripts/i18n-check.mjs. */
function englishKeys(): Set<string> {
  const dir = fileURLToPath(new URL('../lib/i18n/en/', import.meta.url))
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  return keys
}

test('titre de la page dans la barre du haut, rubriques des Réglages comprises', () => {
  assert.equal(pageTitle('/planning'), 'Planning')
  assert.equal(pageTitle('/videos/12'), 'Stats')
  assert.equal(pageTitle('/reglages'), 'Réglages')
  assert.equal(pageTitle('/reglages/preferences'), 'Préférences')
  assert.equal(pageTitle('/reglages/securite'), 'Sécurité')
  assert.equal(pageTitle('/reglages/stockage'), 'Stockage')
  assert.equal(pageTitle('/a-valider'), 'Brouillons')
  assert.equal(pageTitle('/brouillons'), 'Brouillons')
  assert.equal(pageTitle('/partage'), 'Partage')
  // Un préfixe ne vaut que pour un segment entier.
  assert.equal(pageTitle('/planningx'), null)
  assert.equal(pageTitle('/inconnue'), null)
  for (const s of SECTIONS) assert.equal(pageTitle(`/reglages/${s.id}`), s.short ?? s.label)
})

test('flèche de retour sur téléphone : composeur et rubriques des Réglages seulement', () => {
  assert.equal(backTo('/nouvelle'), '/planning')
  assert.equal(backTo('/reglages/compte'), '/reglages')
  assert.equal(backTo('/reglages'), null)
  assert.equal(backTo('/planning'), null)
})

test('podcasts : plus de page à part, l’émission s’ouvre dans Mes réseaux', () => {
  assert.equal(pageTitle('/podcasts'), null)
  assert.equal(pageTitle('/podcasts/3'), null)
  assert.equal(backTo('/podcasts/3'), null)
  assert.equal(pageTitle('/stats/podcasts'), 'Stats')
  assert.equal(podcastShowPath('3'), '/comptes?compte=podcast:3')
  assert.equal(podcastShowPath('abc'), '/comptes')
  assert.equal(podcastShowPath('12345678901'), '/comptes')
  assert.equal(podcastShowPath(undefined), '/comptes')
})

test('pastille de l’avatar : seulement un point pour les nouveautés, jamais ce que la cloche montre déjà', () => {
  assert.deepEqual(avatarBadge({ invitations: 2, reconnect: 3, drafts: 7, news: 1 }), { kind: 'dot' })
  assert.equal(avatarBadge({ invitations: 2, reconnect: 0, drafts: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 1, drafts: 0, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 4, news: 0 }), null)
  assert.equal(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 0 }), null)
  assert.deepEqual(badgeKeys(), ['news'])
})

test('bandeau et fenêtre Google Drive : seulement sur les pages où le Drive compte', () => {
  for (const p of ['/', '/planning', '/nouvelle', '/brouillon/3', '/a-valider', '/bibliotheque', '/comptes']) assert.equal(driveMatters(p), true, p)
  for (const p of ['/reglages', '/reglages/aide', '/reglages/preferences', '/partage', '/admin', '/admin/utilisateurs', '/quoi-de-neuf', '/stats', '/commentaires', '/planningx']) assert.equal(driveMatters(p), false, p)
})

test('étiquettes des commentaires : titre propre, retour à la page Commentaires', () => {
  assert.equal(pageTitle('/commentaires/etiquettes'), 'Étiquettes')
  assert.equal(pageTitle('/commentaires'), 'Commentaires')
  assert.equal(pageTitle('/commentaires/etiquettesx'), 'Commentaires')
  assert.equal(backTo('/commentaires/etiquettes'), '/commentaires')
  assert.equal(backTo('/commentaires/etiquettes/'), '/commentaires')
  assert.equal(backTo('/commentaires'), null)
  assert.equal(driveMatters('/commentaires/etiquettes'), false)
})

test('administration : titre de chaque rubrique, retour au tableau de bord ; nouveautés en point de l’avatar', () => {
  assert.equal(pageTitle('/admin'), 'Administration')
  assert.equal(pageTitle('/admin/legal'), 'Textes légaux')
  assert.equal(pageTitle('/admin/nouveautes'), 'Nouveautés')
  assert.equal(pageTitle('/quoi-de-neuf'), 'Quoi de neuf')
  assert.equal(backTo('/admin/notifications'), '/admin')
  assert.equal(backTo('/admin'), null)
  assert.equal(backTo('/admin/user-stories/12'), '/admin/user-stories')
  assert.equal(backTo('/admin/nouveautes/nouvelle'), '/admin/nouveautes')
  assert.equal(backTo('/admin/legal/terms'), '/admin/legal')
  assert.equal(pageTitle('/admin/user-stories/12'), 'User stories')
  assert.deepEqual(avatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 3 }), { kind: 'dot' })
  assert.deepEqual(avatarBadge({ invitations: 1, reconnect: 0, drafts: 0, news: 3 }), { kind: 'dot' })
  assert.equal(pageTitle('/admin/utilisateurs'), 'Utilisateurs')
  assert.equal(pageTitle('/admin/utilisateurs/attente'), 'Utilisateurs')
  assert.equal(backTo('/admin/utilisateurs'), '/admin')
  assert.equal(backTo('/admin/utilisateurs/attente'), '/admin/utilisateurs')
  // Ordinateur : la barre latérale montre le reste, seul « Quoi de neuf » (menu de l'avatar) donne un point.
  assert.deepEqual(desktopAvatarBadge({ invitations: 0, reconnect: 0, drafts: 0, news: 2 }), { kind: 'dot' })
  assert.equal(desktopAvatarBadge({ invitations: 3, reconnect: 1, drafts: 2, news: 0 }), null)
  assert.deepEqual(badgeKeys(), ['news'])
  // Sans être superadmin : l'administration est une adresse inconnue (ni titre ni retour).
  assert.equal(pageTitle('/admin', false), null)
  assert.equal(pageTitle('/admin/legal', false), null)
  assert.equal(backTo('/admin/legal', false), null)
  assert.equal(pageTitle('/planning', false), 'Planning')
})

test('apps : portail, Chain Maker et Réglages › Apps', () => {
  assert.equal(pageTitle('/apps'), 'Tes apps')
  assert.equal(pageTitle('/chain'), 'Chain Maker')
  assert.equal(pageTitle('/chainx'), null)
  assert.equal(pageTitle('/reglages/apps'), 'Apps')
  assert.equal(backTo('/reglages/apps'), '/reglages')
  assert.equal(backTo('/apps'), null)
  assert.equal(backTo('/chain'), null)
})

test('Clip Maker : titre de l’app, pas de retour à sa racine, un projet revient à la liste des projets', () => {
  assert.equal(pageTitle('/clip-maker'), 'Clip Maker')
  assert.equal(pageTitle('/clip-maker/12'), 'Clip Maker')
  assert.equal(pageTitle('/clip-maker', false), 'Clip Maker')
  assert.equal(pageTitle('/clip-makers'), null)
  assert.equal(backTo('/clip-maker'), null)
  assert.equal(backTo('/clip-maker/'), null)
  assert.equal(backTo('/clip-maker/12'), '/clip-maker?onglet=projets')
  assert.equal(backTo('/clip-maker/12/'), '/clip-maker?onglet=projets')
  assert.equal(backTo('/clip-maker/12', false), '/clip-maker?onglet=projets')
  assert.equal(backTo('/clip-makers/12'), null)
})

test('adresses /admin/proto-cut : la même page sous /clip-maker', () => {
  assert.equal(clipMakerPath('/admin/proto-cut'), '/clip-maker')
  assert.equal(clipMakerPath('/admin/proto-cut/'), '/clip-maker/')
  assert.equal(clipMakerPath('/admin/proto-cut', '?onglet=projets'), '/clip-maker?onglet=projets')
  assert.equal(clipMakerPath('/admin/proto-cut', '?onglet=reglages', '#x'), '/clip-maker?onglet=reglages#x')
  assert.equal(clipMakerPath('/admin/proto-cut/20261204-141530-a1b2c3'), '/clip-maker/20261204-141530-a1b2c3')
  assert.equal(clipMakerPath('/admin/proto-cutx'), '/admin/proto-cutx')
})

test('éditeur de Chain Maker : titre de /chain/new et /chain/:id, retour à la liste', () => {
  assert.equal(pageTitle('/chain/new'), 'Nouvelle automatisation')
  assert.equal(pageTitle('/chain/new/'), 'Nouvelle automatisation')
  assert.equal(pageTitle('/chain/12'), 'Automatisation')
  assert.equal(pageTitle('/chain/12/'), 'Automatisation')
  assert.equal(pageTitle('/chain/newsletter'), 'Automatisation')
  assert.equal(pageTitle('/chain/'), 'Chain Maker')
  assert.equal(backTo('/chain/new'), '/chain')
  assert.equal(backTo('/chain/12'), '/chain')
  assert.equal(pageTitle('/chain/12/edit'), 'Modifier l’automatisation')
  assert.equal(backTo('/chain/12/edit'), '/chain/12')
  assert.equal(backTo('/chain/12/edit/'), '/chain/12')
  assert.equal(backTo('/chain'), null)
  assert.equal(backTo('/chainx/12'), null)
  assert.equal(driveMatters('/chain/new'), false)
})

test('titres de Chain Maker et de Clip Maker traduits (passés à t() par variable : `npm run i18n:check` ne les voit pas)', () => {
  const keys = englishKeys()
  for (const p of ['/chain', '/chain/new', '/chain/12', '/chain/12/edit', '/clip-maker']) {
    const title = pageTitle(p)
    assert.ok(title && keys.has(title), `${p} : ${title}`)
  }
})

const BACK_PAGES = ['/nouvelle', '/reglages/compte', '/reglages/apps', '/commentaires/etiquettes', '/chain/new', '/chain/12',
  '/chain/newsletter', '/chain/12/edit', '/clip-maker/abc', '/admin/notifications', '/admin/legal', '/admin/legal/terms',
  '/admin/user-stories/12', '/admin/nouveautes/3', '/admin/utilisateurs', '/admin/utilisateurs/attente', '/admin/rgpd']

test('flèche de retour : son libellé nomme la page où elle mène', () => {
  const label = (path: string) => { const back = backTo(path); assert.ok(back, path); return backLabel(back) }
  assert.equal(label('/nouvelle'), 'Retour au planning')
  assert.equal(label('/reglages/compte'), 'Retour aux réglages')
  assert.equal(label('/commentaires/etiquettes'), 'Retour aux commentaires')
  assert.equal(label('/chain/new'), 'Retour aux automatisations')
  assert.equal(label('/chain/12'), 'Retour aux automatisations')
  assert.equal(label('/chain/12/edit'), 'Retour à l’automatisation')
  assert.equal(label('/chain/newsletter/edit'), 'Retour à l’automatisation')
  assert.equal(label('/clip-maker/abc'), 'Retour aux projets')
  assert.equal(label('/admin/legal'), 'Retour à l’administration')
  assert.equal(label('/admin/notifications'), 'Retour à l’administration')
  assert.equal(label('/admin/user-stories/12'), 'Retour aux user stories')
  assert.equal(label('/admin/nouveautes/3'), 'Retour aux nouveautés')
  assert.equal(label('/admin/legal/terms'), 'Retour aux textes légaux')
  assert.equal(label('/admin/utilisateurs/attente'), 'Retour aux utilisateurs')
  assert.equal(backLabel('/planning'), 'Retour au planning')
  assert.equal(backLabel('/chain/new'), 'Retour')
  assert.equal(backLabel('/chain/12/edit'), 'Retour')
  assert.equal(backLabel('/admin/rgpd'), 'Retour')
  assert.equal(backLabel('/inconnue'), 'Retour')
  assert.equal(backLabel('/clip-maker'), 'Retour')
})

test('flèche de retour : « Retour au planning » seulement vers le planning, chaque libellé traduit', () => {
  const keys = englishKeys()
  const destinations = new Set([...BACK_PAGES.map(p => backTo(p)).filter((b): b is string => !!b), '/inconnue', '/chain', '/admin/rgpd'])
  for (const back of destinations) {
    const label = backLabel(back)
    if (back !== '/planning') assert.notEqual(label, 'Retour au planning', back)
    // Passé à t() par variable : `npm run i18n:check` ne le voit pas.
    assert.ok(keys.has(label), `${back} : ${label}`)
  }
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
