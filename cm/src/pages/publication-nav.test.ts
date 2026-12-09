import { test } from 'node:test'
import assert from 'node:assert/strict'
import { frozenList, keyDirection, navOf, type NavKeyEvent } from './publication-nav.ts'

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
