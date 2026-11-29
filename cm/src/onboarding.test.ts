import { test } from 'node:test'
import assert from 'node:assert/strict'

// sessionStorage minimal pour node.
const store = new Map<string, string>()
;(globalThis as any).sessionStorage = {
  getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v) }, removeItem: (k: string) => { store.delete(k) },
}
const { markNewAccount, takeNewAccount, markWelcomeLeave, takeWelcomeReturn } = await import('./onboarding.ts')

test('le drapeau « nouveau compte » ne se lit qu’une fois', () => {
  assert.equal(takeNewAccount(), false)
  markNewAccount()
  assert.equal(takeNewAccount(), true)
  assert.equal(takeNewAccount(), false)
})

test('le retour vers /bienvenue expire après 30 minutes et ne sert qu’une fois', () => {
  assert.equal(takeWelcomeReturn(), false)
  markWelcomeLeave()
  assert.equal(takeWelcomeReturn(), true)
  assert.equal(takeWelcomeReturn(), false)
  markWelcomeLeave()
  assert.equal(takeWelcomeReturn(Date.now() + 31 * 60_000), false)
})
