import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { ANCHOR_SUPPORTS, anchorFits, EDGE_MARGIN, FLIP_SUPPORTS, keepOpen, placePanel, popoverMode } from './popover-logic.ts'

const all = () => true
const none = () => false
const only = (...ok: string[]) => (c: string) => ok.includes(c)

test('popoverMode : popover natif seulement si le navigateur le connaît', () => {
  assert.deepEqual(popoverMode(false, all, { anchor: true, flip: false }), { native: false, anchored: false })
  assert.deepEqual(popoverMode(true, none, { anchor: true, flip: false }), { native: true, anchored: false })
})

test('popoverMode : ancrage CSS avec un élément de référence et la condition des feuilles de style', () => {
  assert.deepEqual(popoverMode(true, only(ANCHOR_SUPPORTS), { anchor: true, flip: false }), { native: true, anchored: true })
  // Clic droit : pas d'élément de référence, position calculée.
  assert.equal(popoverMode(true, all, { anchor: false, flip: false }).anchored, false)
  // Retournement demandé mais inconnu : position calculée.
  assert.equal(popoverMode(true, only(ANCHOR_SUPPORTS), { anchor: true, flip: true }).anchored, false)
  assert.equal(popoverMode(true, only(ANCHOR_SUPPORTS, FLIP_SUPPORTS), { anchor: true, flip: true }).anchored, true)
})

test('ANCHOR_SUPPORTS : même condition que les @supports des règles d\'ancrage des feuilles de style', () => {
  for (const file of ['../styles.css', '../apps/accueil/promo/promo.css', './launch.css']) {
    const css = readFileSync(new URL(file, import.meta.url), 'utf8')
    const blocks = [...css.matchAll(/@supports ([^{]*anchor[^{]*)\{/g)].map(m => m[1].trim())
    assert.ok(blocks.length > 0, file)
    for (const b of blocks) assert.equal(b, ANCHOR_SUPPORTS, file)
  }
})

test('anchorFits : panneau ancré gardé à 8 px au moins du bord gauche, sinon position calculée', () => {
  assert.equal(EDGE_MARGIN, 8)
  assert.equal(anchorFits(8), true)
  assert.equal(anchorFits(120), true)
  assert.equal(anchorFits(7.5), false)
  assert.equal(anchorFits(-170), false)
})

test('keepOpen : appui commencé avant l\'ouverture gardé ; bouton (invoqueur natif), clic dehors et Échap ferment', () => {
  assert.equal(keepOpen('trigger', false), false)
  assert.equal(keepOpen('stray', false), true)
  assert.equal(keepOpen('other', false), false)
  assert.equal(keepOpen('none', false), false)
  assert.equal(keepOpen('trigger', true), false)
  assert.equal(keepOpen('stray', true), false)
})

test('placePanel : sous le bord droit (comme le menu d\'actions) ou sous le bord gauche décalé', () => {
  const view = { w: 1280, h: 800 }, size = { w: 400, h: 300 }
  const bell = { left: 1200, top: 12, right: 1240, bottom: 52 }
  assert.deepEqual(placePanel(bell, size, view, { align: 'end', gap: 8 }), { left: 840, top: 60 })
  // Bouton collé au bord droit : panneau gardé à 8 px du bord.
  assert.equal(placePanel({ ...bell, right: 1278 }, size, view, { align: 'end', gap: 8 }).left, 872)
  const bar = { left: 240, top: 64, right: 1280, bottom: 124 }
  assert.deepEqual(placePanel(bar, size, view, { align: 'start', gap: 6, offset: 32 }), { left: 272, top: 130 })
})
