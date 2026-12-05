import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash, randomBytes } from 'node:crypto'
import { appleNonce, appleSignIn, loadAppleSignIn, type AppleModule, type NonceTools } from './apple.ts'

const APP_ID = 'fr.chapote.cm'
const FAIL = 'Apple n’a pas confirmé votre identité. Réessayez.'
const CONFIG = { apple_client_ids: [APP_ID, 'fr.chapote.cm.web'] }

const tools: NonceTools = {
  randomBytes: n => new Uint8Array(randomBytes(n)),
  sha256: async data => new Uint8Array(createHash('sha256').update(data).digest()),
}

type SignInOptions = Parameters<AppleModule['signInAsync']>[0]

function fakeApple(opts: { available?: boolean; identityToken?: string | null; given?: string | null } = {}) {
  const calls: SignInOptions[] = []
  const apple = {
    AppleAuthenticationScope: { FULL_NAME: 0, EMAIL: 1 },
    isAvailableAsync: async () => opts.available ?? true,
    signInAsync: async (o: SignInOptions) => {
      calls.push(o)
      return {
        identityToken: opts.identityToken === undefined ? 'jeton' : opts.identityToken,
        authorizationCode: 'code',
        fullName: { givenName: opts.given ?? null, familyName: opts.given ? 'Martin' : null },
      }
    },
  } as unknown as AppleModule
  return { apple, calls }
}

test('bouton Apple : seulement sur iOS, identifiant accepté par le serveur, appareil compatible', async () => {
  const { apple } = fakeApple()
  let loads = 0
  const load = async () => { loads++; return apple }
  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, APP_ID, load), apple)
  assert.equal(loads, 1)

  let configRead = false
  for (const os of ['android', 'web']) {
    assert.equal(await loadAppleSignIn(os, async () => { configRead = true; return CONFIG }, APP_ID, load), null)
  }
  assert.equal(configRead, false, 'hors iOS, ni config lue ni module chargé')
  assert.equal(loads, 1)

  assert.equal(await loadAppleSignIn('ios', async () => ({ apple_client_ids: [] }), APP_ID, load), null)
  assert.equal(await loadAppleSignIn('ios', async () => ({}), APP_ID, load), null)
  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, 'fr.chapote.cm.preview', load), null)
  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, null, load), null)
  assert.equal(loads, 1, 'module chargé seulement si le serveur accepte cet identifiant')

  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, APP_ID, async () => fakeApple({ available: false }).apple), null)
})

test('bouton Apple : build sans le module natif, le module de repli d’Expo cache le bouton', async () => {
  const fallback = { isAvailableAsync: async () => false } as unknown as AppleModule
  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, APP_ID, async () => fallback), null)
})

test('bouton Apple : config injoignable, chargement ou module qui lève, pas de bouton et pas d’erreur', async () => {
  const { apple } = fakeApple()
  assert.equal(await loadAppleSignIn('ios', async () => { throw new Error('réseau') }, APP_ID, async () => apple), null)
  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, APP_ID, async () => { throw new Error('chargement') }), null)
  const broken = { isAvailableAsync: async () => { throw new Error('module') } } as unknown as AppleModule
  assert.equal(await loadAppleSignIn('ios', async () => CONFIG, APP_ID, async () => broken), null)
})

test('nonce : brut en hexadécimal, Apple reçoit son SHA-256 hexadécimal (comparé par le serveur)', async () => {
  const a = await appleNonce(tools)
  const b = await appleNonce(tools)
  assert.match(a.raw, /^[0-9a-f]{64}$/)
  assert.match(a.hashed, /^[0-9a-f]{64}$/)
  assert.equal(a.hashed, createHash('sha256').update(a.raw).digest('hex'))
  assert.notEqual(a.raw, b.raw)
  const fixed = await appleNonce({ ...tools, randomBytes: n => new Uint8Array(n).fill(0xab) })
  assert.equal(fixed.raw, 'ab'.repeat(32))
})

test('feuille Apple : nom et e-mail demandés, empreinte du nonce à Apple, nonce brut au serveur', async () => {
  const { apple, calls } = fakeApple({ given: 'Léa' })
  const body = await appleSignIn(apple, tools, FAIL)
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0]?.requestedScopes, [0, 1])
  assert.ok(body)
  assert.equal(calls[0]?.nonce, createHash('sha256').update(body.nonce).digest('hex'))
  assert.deepEqual(body, { id_token: 'jeton', nonce: body.nonce, name: 'Léa Martin', authorization_code: 'code' })

  const again = await appleSignIn(fakeApple().apple, tools, FAIL)
  assert.equal(again?.name, undefined, 'nom absent des autorisations suivantes : pas envoyé')
})

const failing = (err: unknown) =>
  ({ ...fakeApple().apple, signInAsync: async () => { throw err } }) as unknown as AppleModule

test('feuille Apple : sans jeton d’identité, message traduit', async () => {
  await assert.rejects(appleSignIn(fakeApple({ identityToken: null }).apple, tools, FAIL), { message: FAIL })
})

test('feuille Apple : fermée par la personne, null et aucun message', async () => {
  const cancelled = Object.assign(new Error('The user canceled the authorization attempt'), { code: 'ERR_REQUEST_CANCELED' })
  assert.equal(await appleSignIn(failing(cancelled), tools, FAIL), null)
})

test('feuille Apple : autre erreur native, message traduit à la place du texte d’Expo', async () => {
  for (const code of ['ERR_REQUEST_UNKNOWN', 'ERR_REQUEST_FAILED', 'ERR_REQUEST_NOT_HANDLED', 'ERR_REQUEST_NOT_INTERACTIVE']) {
    const native = Object.assign(new Error('The authorization attempt failed for an unknown reason'), { code })
    await assert.rejects(appleSignIn(failing(native), tools, FAIL), e => {
      assert.ok(e instanceof Error)
      assert.equal(e.message, FAIL, code)
      assert.equal(e.cause, native)
      return true
    })
  }
  await assert.rejects(appleSignIn(failing({ code: 'ERR_REQUEST_UNKNOWN' }), tools, FAIL), { message: FAIL })
})
