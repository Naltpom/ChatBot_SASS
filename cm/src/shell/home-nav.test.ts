import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CLIP, clipTab, commentsView, INBOX, LABELS, mainNav, manageNav, type MainItem } from './home-nav.ts'
import EN from '../lib/i18n/en/apps.ts'
import { clipRights } from '../core/apps/clip/jobs/clip-access.ts'

const labels = (items: MainItem[]) => items.map(i => i.label)
/** Barre du bas lue de gauche à droite, « + » compris. */
const bottom = (n: ReturnType<typeof mainNav>) => [...labels(n.left), ...(n.fab ? ['+'] : []), ...labels(n.right)]
const all = (n: ReturnType<typeof mainNav>) => [...n.side, ...n.left, ...n.right]
const KEYWORDS = 'Mots‑clés'

test('Content : Planning, Stats, Brouillons avec « + », sans Commentaires ni Bibliothèque', () => {
  for (const flags of [false, true]) {
    const n = mainNav('content', flags, false)
    assert.deepEqual(labels(n.side), ['Planning', 'Stats', 'Brouillons'])
    assert.deepEqual(bottom(n), ['Planning', 'Stats', '+', 'Brouillons'])
    assert.ok(!all(n).some(i => i.to.startsWith('/commentaires') || i.to === '/bibliotheque'))
    assert.deepEqual(n.side.filter(i => i.drafts).map(i => i.label), ['Brouillons'])
    assert.deepEqual(n.side.filter(i => i.unread), [])
  }
})

test('Community : Boîte, Mots-clés, Messages, et Étiquettes avec les étiquettes ; ni Planning ni Stats', () => {
  const plain = mainNav('community', false, false)
  assert.equal(plain.fab, false)
  assert.deepEqual(labels(plain.side), ['Boîte', KEYWORDS, 'Messages'])
  assert.deepEqual(bottom(plain), ['Boîte', KEYWORDS, 'Messages'])
  const flagged = mainNav('community', true, false)
  assert.deepEqual(labels(flagged.side), ['Boîte', KEYWORDS, 'Messages', 'Étiquettes'])
  assert.deepEqual(bottom(flagged), ['Boîte', KEYWORDS, 'Messages', 'Étiquettes'])
  assert.deepEqual(flagged.side.filter(i => i.unread).map(i => i.label), ['Boîte'])
  assert.ok(!all(flagged).some(i => i.to === '/planning' || i.to === '/stats' || i.drafts))
})

test('Clip : Nouveau, Projets, Réglages sur /clip-maker pour un admin de CM, sans « + »', () => {
  for (const flags of [false, true]) {
    const n = mainNav('clip', flags, true)
    assert.equal(n.fab, false)
    assert.deepEqual(labels(n.side), ['Nouveau', 'Projets', 'Réglages'])
    assert.deepEqual(bottom(n), ['Nouveau', 'Projets', 'Réglages'])
    assert.deepEqual(n.side.map(i => i.to),
      ['/clip-maker', '/clip-maker?onglet=projets', '/clip-maker?onglet=reglages'])
  }
})

test('Clip : un invité n’a pas Réglages', () => {
  const n = mainNav('clip', false, false)
  assert.deepEqual(labels(n.side), ['Nouveau', 'Projets'])
  assert.deepEqual(bottom(n), ['Nouveau', 'Projets'])
})

test('Chain : Automatisations seulement', () => {
  const n = mainNav('chain', false, true)
  assert.equal(n.fab, false)
  assert.deepEqual(n.side.map(i => [i.label, i.to]), [['Automatisations', '/chain']])
  assert.ok(n.side[0].on('/chain/12', ''))
})

test('vue de /commentaires lue dans ?vue=', () => {
  assert.equal(commentsView(''), 'todo')
  assert.equal(commentsView('?vue=messages'), 'messages')
  assert.equal(commentsView('?vue=keyword'), 'keyword')
  assert.equal(commentsView('?vue=autre'), 'todo')
  assert.equal(commentsView('?filtre=x&vue=keyword'), 'keyword')
})

test('rubrique de Clip lue dans ?onglet=', () => {
  assert.equal(clipTab(''), 'nouveau')
  assert.equal(clipTab('?onglet=projets'), 'projets')
  assert.equal(clipTab('?onglet=reglages'), 'reglages')
  assert.equal(clipTab('?onglet=autre'), 'nouveau')
  assert.equal(clipTab('?x=1&onglet=projets'), 'projets')
})

test('une seule entrée de Community active par vue, aucune sur Étiquettes', () => {
  const items = [...INBOX, LABELS]
  const active = (path: string, search: string) => items.filter(i => i.on(path, search)).map(i => i.label)
  assert.deepEqual(active('/commentaires', ''), ['Boîte'])
  assert.deepEqual(active('/commentaires', '?vue=messages'), ['Messages'])
  assert.deepEqual(active('/commentaires', '?vue=keyword'), [KEYWORDS])
  assert.deepEqual(active('/commentaires/etiquettes', ''), ['Étiquettes'])
  assert.deepEqual(INBOX.filter(i => i.on('/commentaires/etiquettes', '')), [])
  assert.deepEqual(active('/planning', ''), [])
})

test('une seule rubrique de Clip active ; un projet ouvert allume Projets', () => {
  const active = (path: string, search: string) => CLIP.filter(i => i.on(path, search)).map(i => i.label)
  assert.deepEqual(active('/clip-maker', ''), ['Nouveau'])
  assert.deepEqual(active('/clip-maker', '?onglet=projets'), ['Projets'])
  assert.deepEqual(active('/clip-maker', '?onglet=reglages'), ['Réglages'])
  assert.deepEqual(active('/clip-maker/42', ''), ['Projets'])
  assert.deepEqual(active('/admin/utilisateurs', ''), [])
})

test('Clip : la rubrique ouverte par la page est celle qui s’allume, Réglages non permis compris', () => {
  const active = (admin: boolean, search: string) =>
    mainNav('clip', false, admin).side.filter(i => i.on('/clip-maker', search)).map(i => i.label)
  assert.deepEqual(active(false, '?onglet=reglages'), ['Nouveau'])
  assert.deepEqual(active(false, '?onglet=projets'), ['Projets'])
  assert.deepEqual(active(true, '?onglet=reglages'), ['Réglages'])
  assert.equal(clipTab('?onglet=reglages', clipRights({ appsClip: true, admin: false })), 'nouveau')
})

test('Brouillons actif sur la liste et sur un brouillon ouvert', () => {
  const drafts = mainNav('content', false, false).side.find(i => i.drafts)
  assert.ok(drafts)
  assert.ok(drafts.on('/brouillons', ''))
  assert.ok(drafts.on('/brouillon/7', ''))
  assert.ok(!drafts.on('/planning', ''))
})

test('« Gérer » : jamais Brouillons, Bibliothèque seulement avec Content', () => {
  const items = [{ to: '/comptes' }, { to: '/partage' }, { to: '/bibliotheque' }, { to: '/brouillons' }]
  assert.deepEqual(manageNav(items, true).map(i => i.to), ['/comptes', '/partage', '/bibliotheque'])
  assert.deepEqual(manageNav(items, false).map(i => i.to), ['/comptes', '/partage'])
})

test('libellés propres aux menus des apps traduits', () => {
  assert.equal(EN[KEYWORDS], 'Keywords')
  assert.equal(EN['Projets'], 'Projects')
})
