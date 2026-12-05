import { test } from 'node:test'
import assert from 'node:assert/strict'
import { sharedCount } from './unread-store.ts'

function fake() {
  const log: string[] = []
  let push: ((n: number) => void) | null = null
  const start = (set: (n: number) => void) => {
    log.push('start')
    push = set
    return () => { log.push('stop'); push = null }
  }
  return { log, start, set: (n: number) => push?.(n) }
}

test('un seul relevé pour tous les abonnés, prévenus à chaque changement', () => {
  const f = fake()
  const store = sharedCount(f.start, () => true)
  let a = 0
  let b = 0
  const offA = store.subscribe(() => { a++ })
  const offB = store.subscribe(() => { b++ })
  assert.deepEqual(f.log, ['start'])
  f.set(3)
  assert.equal(store.get(), 3)
  assert.deepEqual([a, b], [1, 1])
  f.set(3)
  assert.deepEqual([a, b], [1, 1])
  offA()
  assert.deepEqual(f.log, ['start'])
  assert.equal(store.get(), 3)
  offB()
})

test('au dernier abonné parti : arrêt et retour à 0, puis nouveau relevé au suivant', () => {
  const f = fake()
  const store = sharedCount(f.start, () => true)
  const off = store.subscribe(() => {})
  f.set(5)
  off()
  assert.deepEqual(f.log, ['start', 'stop'])
  assert.equal(store.get(), 0)
  const again = store.subscribe(() => {})
  assert.deepEqual(f.log, ['start', 'stop', 'start'])
  assert.equal(store.get(), 0)
  f.set(2)
  assert.equal(store.get(), 2)
  again()
  assert.deepEqual(f.log, ['start', 'stop', 'start', 'stop'])
})

test('relevé coupé : rien ne démarre, le nombre reste à 0', () => {
  const f = fake()
  const store = sharedCount(f.start, () => false)
  const off = store.subscribe(() => {})
  assert.deepEqual(f.log, [])
  assert.equal(store.get(), 0)
  off()
  assert.deepEqual(f.log, [])
})
