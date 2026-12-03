import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fromKeyboard, menuKeyStep, opensMenu, placeMenu } from './action-menu-logic.ts'

const view = { w: 400, h: 800 }
const size = { w: 240, h: 200 }

test('placeMenu : ancré sous le bouton, aligné à droite ; au-dessus s\'il manque de place en dessous', () => {
  assert.deepEqual(placeMenu({ rect: { left: 340, top: 100, right: 376, bottom: 136 } }, size, view), { left: 136, top: 140 })
  // Près du bas : au-dessus du bouton.
  assert.deepEqual(placeMenu({ rect: { left: 340, top: 700, right: 376, bottom: 736 } }, size, view), { left: 136, top: 496 })
  // Bouton à gauche : jamais hors de la fenêtre (marge 8 px).
  assert.equal(placeMenu({ rect: { left: 0, top: 100, right: 30, bottom: 130 } }, size, view).left, 8)
})

test('placeMenu : au point d\'un clic droit, retourné près des bords, toujours dans la fenêtre', () => {
  assert.deepEqual(placeMenu({ x: 50, y: 60 }, size, view), { left: 50, top: 60 })
  assert.deepEqual(placeMenu({ x: 390, y: 790 }, size, view), { left: 150, top: 590 })
  // Menu plus haut que la fenêtre : collé en haut.
  assert.equal(placeMenu({ x: 10, y: 10 }, { w: 100, h: 900 }, view).top, 8)
})

test('menuKeyStep : flèches en boucle, Début / Fin, autres touches sans effet', () => {
  assert.equal(menuKeyStep('ArrowDown', 0, 3), 1)
  assert.equal(menuKeyStep('ArrowDown', 2, 3), 0)
  assert.equal(menuKeyStep('ArrowUp', 0, 3), 2)
  assert.equal(menuKeyStep('Home', 2, 3), 0)
  assert.equal(menuKeyStep('End', 0, 3), 2)
  assert.equal(menuKeyStep('a', 0, 3), null)
  assert.equal(menuKeyStep('ArrowDown', 0, 0), null)
})

test('opensMenu et fromKeyboard', () => {
  assert.equal(opensMenu('ArrowDown'), 'first')
  assert.equal(opensMenu('ArrowUp'), 'last')
  assert.equal(opensMenu('Enter'), null)   // Entrée / Espace : par le clic du bouton
  assert.equal(fromKeyboard({ clientX: 0, clientY: 0 }), true)
  assert.equal(fromKeyboard({ clientX: 120, clientY: 40, pointerType: '' }), true)
  assert.equal(fromKeyboard({ clientX: 120, clientY: 40, pointerType: 'mouse' }), false)
  assert.equal(fromKeyboard({ clientX: 120, clientY: 40 }), false)
})
