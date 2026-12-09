import { test } from 'node:test'
import assert from 'node:assert/strict'
import { frozenList, keyDirection, navOf, shownGroupsOf, type NavKeyEvent } from './publication-nav.ts'

const key = (k: string, more: Partial<NavKeyEvent> = {}): NavKeyEvent =>
  ({ key: k, altKey: false, ctrlKey: false, metaKey: false, defaultPrevented: false, target: { tagName: 'DIV' }, ...more })

test('← précédente, → suivante, autres touches ignorées', () => {
  assert.equal(keyDirection(key('ArrowLeft')), 'prev')
  assert.equal(keyDirection(key('ArrowRight')), 'next')
  assert.equal(keyDirection(key('ArrowRight', { target: { tagName: 'BUTTON' } })), 'next')
  assert.equal(keyDirection(key('ArrowRight', { target: null })), 'next')
  assert.equal(keyDirection(key('ArrowUp')), null)
  assert.equal(keyDirection(key('Enter')), null)
})

test('refus dans un champ de saisie ou un lecteur', () => {
  for (const tagName of ['INPUT', 'TEXTAREA', 'SELECT', 'VIDEO', 'AUDIO', 'input', 'video']) {
    assert.equal(keyDirection(key('ArrowLeft', { target: { tagName } })), null, tagName)
  }
  assert.equal(keyDirection(key('ArrowRight', { target: { tagName: 'DIV', isContentEditable: true } })), null)
})

test('refus d’une touche déjà prise (carrousel, visionneuse) ou avec Alt, Ctrl, Meta', () => {
  assert.equal(keyDirection(key('ArrowRight', { defaultPrevented: true })), null)
  assert.equal(keyDirection(key('ArrowRight', { altKey: true })), null)
  assert.equal(keyDirection(key('ArrowLeft', { ctrlKey: true })), null)
  assert.equal(keyDirection(key('ArrowLeft', { metaKey: true })), null)
})

test('refus dans une zone qui défile aux flèches', () => {
  const inside = { tagName: 'TD', closest: (sel: string) => (sel.includes('.trial-scroll') ? {} : null) }
  const outside = { tagName: 'BUTTON', closest: () => null }
  assert.equal(keyDirection(key('ArrowRight', { target: inside })), null)
  assert.equal(keyDirection(key('ArrowRight', { target: outside })), 'next')
})

const g = (key: string, at: string) => ({ key, at })

test('liste figée : la publication ouverte retrouvée par sa clé et son heure', () => {
  const shown = [g('a', '2026-12-07T10:00'), g('b', '2026-12-07T12:00'), g('a', '2026-12-08T10:00')]
  const r = frozenList(shown, g('a', '2026-12-08T10:00'))
  assert.deepEqual(r.list, shown)
  assert.equal(r.current, shown[2])
  assert.notEqual(r.list, shown)
})

test('liste figée : publication absente de la liste affichée, seule', () => {
  const lone = g('z', '2026-12-09T08:00')
  assert.deepEqual(frozenList([g('a', '2026-12-07T10:00')], lone), { list: [lone], current: lone })
})

test('navigation : voisines, pas de boucle, publication seule sans voisine', () => {
  const list = [g('a', '1'), g('b', '2'), g('c', '3')]
  const shown: string[] = []
  const show = (x: { key: string }) => { shown.push(x.key) }
  const first = navOf(list, list[0], show)
  assert.equal(first?.index, 0)
  assert.equal(first?.total, 3)
  assert.equal(first?.prev, null)
  first?.next?.()
  const last = navOf(list, list[2], show)
  assert.equal(last?.next, null)
  last?.prev?.()
  assert.deepEqual(shown, ['b', 'b'])
  const one = navOf([list[0]], list[0], show)
  assert.deepEqual({ prev: one?.prev, next: one?.next, total: one?.total }, { prev: null, next: null, total: 1 })
  assert.equal(navOf(list, g('a', '1'), show), undefined)
})

const byDay = new Map([['2026-12-07', ['a1', 'a2']], ['2026-12-08', ['b1']], ['2026-12-13', ['c1']], ['2026-12-14', ['d1']]])
const weekDays = ['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13']
const shownOf = (more: Partial<Parameters<typeof shownGroupsOf<string, string>>[0]>) =>
  shownGroupsOf<string, string>({ search: '', view: 'week', results: [], weekDays, byDay, selected: '2026-12-08', group: list => list.map(i => `g:${i}`), ...more })

test('liste affichée : vue Semaine, les 7 jours dans l’ordre, rien hors de la semaine', () => {
  assert.deepEqual(shownOf({}), ['g:a1', 'g:a2', 'g:b1', 'g:c1'])
})

test('liste affichée : Jour, Agenda et Mois, le jour choisi seulement', () => {
  for (const view of ['day', 'agenda', 'month']) assert.deepEqual(shownOf({ view }), ['g:b1'], view)
  assert.deepEqual(shownOf({ view: 'day', selected: '2026-12-09' }), [])
})

test('liste affichée : une recherche en cours passe avant la vue', () => {
  const results: [string, string[]][] = [['2026-12-14', ['r2']], ['2026-12-01', ['r1', 'r0']]]
  assert.deepEqual(shownOf({ search: 'reel', results }), ['g:r2', 'g:r1', 'g:r0'])
  assert.deepEqual(shownOf({ search: 'reel', view: 'day', results: [] }), [])
})
