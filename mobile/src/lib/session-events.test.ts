import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { changeListeners, sessionStore } from './session-events.ts'

test('changement de session : chaque abonné est prévenu, plus après le désabonnement', () => {
  const l = changeListeners()
  let a = 0, b = 0
  const offA = l.on(() => { a++ })
  l.on(() => { b++ })
  l.emit()
  assert.deepEqual([a, b], [1, 1])
  offA()
  l.emit()
  assert.deepEqual([a, b], [1, 2])
})

test('un abonné en erreur ne prive pas les suivants', () => {
  const l = changeListeners()
  let n = 0
  l.on(() => { throw new Error('x') })
  l.on(() => { n++ })
  l.emit()
  assert.equal(n, 1)
})

test('se désabonner pendant l’annonce ne saute pas les autres abonnés', () => {
  const l = changeListeners()
  const seen: string[] = []
  const off = l.on(() => { seen.push('a'); off() })
  l.on(() => { seen.push('b') })
  l.emit()
  l.emit()
  assert.deepEqual(seen, ['a', 'b', 'b'])
})

test('session renouvelée ou re-vérifiée : chaque abonné prévenu une fois, fin de session changée, plus après le désabonnement', () => {
  let now = 1_000_000
  const s = sessionStore(() => now)
  let a = 0, b = 0
  const offA = s.onChange(() => { a++ })
  s.onChange(() => { b++ })
  assert.equal(s.expiresAt(), null)

  s.renew('ordinaire', 3600)
  assert.deepEqual([a, b], [1, 1])
  assert.equal(s.expiresAt(), 1_000_000 + 3_600_000)
  assert.equal(s.get()?.token, 'ordinaire')

  now += 60_000
  offA()
  s.renew('verifiee', 600)
  assert.deepEqual([a, b], [1, 2])
  assert.equal(s.expiresAt(), 1_060_000 + 600_000)
})

test('session de la connexion ou effacée : personne n’est prévenu', () => {
  const s = sessionStore(() => 0)
  let n = 0
  s.onChange(() => { n++ })
  s.set('connexion', 3600)
  assert.equal(s.expiresAt(), 3_600_000)
  s.set(null)
  assert.equal(s.get(), null)
  assert.equal(n, 0)
})

test('http.ts : refresh() et setVerifiedSession() passent par renew, qui prévient les abonnés', () => {
  const src = readFileSync(join(import.meta.dirname, 'http.ts'), 'utf8')
  const body = (head: string) => {
    const i = src.indexOf(head)
    assert.ok(i >= 0, head)
    return src.slice(i, src.indexOf('\n}\n', i))
  }
  assert.match(body('async function refresh('), /session\.renew\(body\.session, body\.expires_in\)/)
  assert.match(body('export function setVerifiedSession('), /session\.renew\(token, expiresIn\)/)
  assert.match(src, /export const onSessionChange = \(fn: \(\) => void\) => session\.onChange\(fn\)/)
  assert.match(src, /export const sessionExpiresAt = \(\): number \| null => session\.expiresAt\(\)/)
})
