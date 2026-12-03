import { test } from 'node:test'
import assert from 'node:assert/strict'
import { biggestDrop, relativeLevel, retentionPath, type RetentionPoint } from './youtube-analytics.ts'

const pts: RetentionPoint[] = [[0.01, 1.2, 0.7], [0.03, 0.8, 0.7], [0.5, 0.7, 0.65], [0.6, 0.4, 0.6], [1, 0.35, 0.62]]

test('retentionPath : aire fermée, échelle au plus haut point', () => {
  const { d, top } = retentionPath(pts, 100, 50)
  assert.equal(top, 1.2)
  assert.ok(d.startsWith('M1,50 L1,2'))
  assert.ok(d.endsWith('L100,50 Z'))
  assert.equal(retentionPath([], 100, 50).d, '')
})

test('biggestDrop ignore le tout début', () => {
  assert.deepEqual(biggestDrop(pts), { at: 0.6, drop: 30 })
  assert.equal(biggestDrop([[0.1, 0.5, null], [0.2, 0.495, null]]), null)
})

test('relativeLevel', () => {
  assert.equal(relativeLevel(pts), 'above')
  assert.equal(relativeLevel([[0.5, 1, 0.3]]), 'below')
  assert.equal(relativeLevel([[0.5, 1, null]]), null)
})
