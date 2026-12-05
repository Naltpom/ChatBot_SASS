import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { appReturnUrl, PREVIEW_APP_ID } from './session-logic.ts'

type ResolvedConfig = {
  name: string
  scheme: string
  ios: { bundleIdentifier: string; usesAppleSignIn?: boolean }
  android: {
    package: string
    intentFilters: { autoVerify?: boolean }[]
    adaptiveIcon: Record<string, unknown>
    googleServicesFile?: string
  }
  extra: { posthogKey?: string }
  runtimeVersion: unknown
}
type AppJson = { expo: Record<string, unknown> & { android: { adaptiveIcon: Record<string, unknown> } } }

const require = createRequire(import.meta.url)
const appConfig = require('../../app.config.js') as (ctx: { config: Record<string, unknown> }) => ResolvedConfig
const appJson = require('../../app.json') as AppJson

const ENV_KEYS = ['APP_VARIANT', 'GOOGLE_SERVICES_JSON', 'GOOGLE_SERVICES_JSON_PREVIEW', 'EXPO_PUBLIC_POSTHOG_KEY',
  'EXPO_PUBLIC_POSTHOG_DEV', 'EXPO_GO'] as const

/** Config résolue pour ces variables d'environnement seulement ; l'environnement du processus est rendu ensuite. */
function resolve(env: Partial<Record<(typeof ENV_KEYS)[number], string>>): ResolvedConfig {
  const saved = ENV_KEYS.map(k => [k, process.env[k]] as const)
  for (const k of ENV_KEYS) Reflect.deleteProperty(process.env, k)
  Object.assign(process.env, env)
  try {
    return appConfig({ config: structuredClone(appJson.expo) })
  } finally {
    for (const [k, v] of saved) if (v === undefined) Reflect.deleteProperty(process.env, k); else process.env[k] = v
  }
}

const FULL_ENV = { GOOGLE_SERVICES_JSON: '/secrets/google-services.json', EXPO_PUBLIC_POSTHOG_KEY: 'phc_test', EXPO_GO: '1' }

/** Identifiant ou lien de la production : package et ses dérivés (hors préversion), schéma `chapotecm`. */
const isProductionId = (s: string) =>
  s === 'fr.chapote.cm' || (s.startsWith('fr.chapote.cm.') && !s.startsWith(PREVIEW_APP_ID)) || /^chapotecm(:|$)/.test(s)

function strings(value: unknown, out: string[] = []): string[] {
  if (typeof value === 'string') out.push(value)
  else if (Array.isArray(value)) value.forEach(v => strings(v, out))
  else if (value && typeof value === 'object') Object.values(value).forEach(v => strings(v, out))
  return out
}

test('production : identité de l’app inchangée', () => {
  for (const env of [{}, FULL_ENV]) {
    const c = resolve(env)
    assert.equal(c.name, 'Chapote CM')
    assert.equal(c.scheme, 'chapotecm')
    assert.equal(c.android.package, 'fr.chapote.cm')
    assert.equal(c.ios.bundleIdentifier, 'fr.chapote.cm')
    assert.equal(c.ios.usesAppleSignIn, true)
    assert.equal(c.android.intentFilters.length, 2)
    assert.ok(c.android.intentFilters.every(f => f.autoVerify === true))
    assert.deepEqual(c.android.adaptiveIcon, appJson.expo.android.adaptiveIcon)
  }
  const full = resolve(FULL_ENV)
  assert.equal(full.android.googleServicesFile, FULL_ENV.GOOGLE_SERVICES_JSON)
  assert.equal(full.extra.posthogKey, FULL_ENV.EXPO_PUBLIC_POSTHOG_KEY)
  assert.equal(full.runtimeVersion, 'exposdk:58.0.0')
  assert.deepEqual(resolve({}).runtimeVersion, { policy: 'appVersion' })
})

test('repérage des identifiants de la production', () => {
  for (const shared of ['fr.chapote.cm', 'fr.chapote.cm.xxx', 'chapotecm', 'chapotecm://join', 'chapotecm:auth']) {
    assert.equal(isProductionId(shared), true)
  }
  for (const own of [PREVIEW_APP_ID, 'chapotecmpreview', 'chapotecmpreview://auth', 'https://cm.chapote.fr']) {
    assert.equal(isProductionId(own), false)
  }
})

test('préversion : aucun identifiant partagé avec la production', () => {
  for (const env of [{}, FULL_ENV]) {
    const c = resolve({ ...env, APP_VARIANT: 'preview' })
    assert.notEqual(c.android.package, 'fr.chapote.cm')
    assert.notEqual(c.ios.bundleIdentifier, 'fr.chapote.cm')
    assert.equal(c.ios.usesAppleSignIn, true)
    assert.notEqual(c.scheme, 'chapotecm')
    assert.deepEqual(c.android.intentFilters, [])
    assert.equal(c.android.googleServicesFile, undefined)
    assert.equal(c.extra.posthogKey, undefined)
    assert.deepEqual(strings(c).filter(isProductionId), [])
    assert.equal(c.android.package, PREVIEW_APP_ID)
    assert.equal(`${c.scheme}://auth`, appReturnUrl(c.android.package, 'auth'))
  }
  assert.equal(`${resolve({}).scheme}://auth`, appReturnUrl(resolve({}).android.package, 'auth'))
  const own = resolve({ ...FULL_ENV, APP_VARIANT: 'preview', GOOGLE_SERVICES_JSON_PREVIEW: '/secrets/preview.json' })
  assert.equal(own.android.googleServicesFile, '/secrets/preview.json')
})
