import { test } from 'node:test'
import assert from 'node:assert/strict'
import { audienceOf, widgetDataset, type Look } from './assistant-logic.ts'

const look: Look = { color: '#C93F17', colorText: '#ffffff', theme: 'light' }

test('audienceOf : visiteur si non connecté, membre si connecté', () => {
  assert.equal(audienceOf(false), 'guest')
  assert.equal(audienceOf(true), 'member')
})

test('widgetDataset : apparence, chemin seul et audience', () => {
  assert.deepEqual(widgetDataset(look, 'guest', false), {
    color: '#C93F17', colorText: '#ffffff', theme: 'light', urlMode: 'path', audience: 'guest',
  })
  assert.equal(widgetDataset(look, 'member', false).audience, 'member')
})

test('widgetDataset : ouverture seulement si demandée', () => {
  assert.equal('open' in widgetDataset(look, 'guest', false), false)
  assert.equal(widgetDataset(look, 'member', true).open, 'true')
})

test('widgetDataset : aucune donnée de compte', () => {
  const keys = Object.keys(widgetDataset(look, 'member', true)).sort()
  assert.deepEqual(keys, ['audience', 'color', 'colorText', 'open', 'theme', 'urlMode'])
})
