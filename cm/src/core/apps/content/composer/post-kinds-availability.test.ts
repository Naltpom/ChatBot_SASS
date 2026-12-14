// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/post-kinds-availability.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { KIND_OFF_TEXTS, kindAvailability, platformLabel, registryOrder, type KindAccount } from './post-kinds-availability.ts'
import { POST_KINDS_TEXTS } from './post-kinds.ts'

const acc = (platform: string, extra: Partial<KindAccount> = {}): KindAccount => ({ platform, can_publish: true, mode: 'api', ...extra })
const OPEN = { video: ['tiktok', 'linkedin'], image: ['instagram', 'threads', 'facebook', 'linkedin'], story: ['instagram', 'facebook'], document: ['linkedin'], poll: [] }

test('type disponible dès qu’un compte où je publie le reçoit ; sinon le réseau à connecter', () => {
  assert.deepEqual(kindAvailability('document', [acc('linkedin')], OPEN), { available: true, reason: null })
  assert.deepEqual(kindAvailability('document', [acc('tiktok')], OPEN),
    { available: false, reason: { text: 'Connectez un compte {platform}', values: { platform: 'LinkedIn' } } })
  assert.deepEqual(kindAvailability('story', [], OPEN),
    { available: false, reason: { text: 'Connectez un compte {platforms} ou {last}', values: { platforms: 'Instagram', last: 'Facebook' } } })
  assert.deepEqual(kindAvailability('image', [], OPEN).reason?.values, { platforms: 'Instagram, Threads, Facebook', last: 'LinkedIn' })
})

test('comptes qui ne comptent pas : lecture seule, sans droit de publier, réseau fermé au compte', () => {
  for (const a of [acc('linkedin', { role: 'viewer' }), acc('linkedin', { can_publish: false }), acc('linkedin', { can_post: false })]) {
    assert.equal(kindAvailability('document', [a], OPEN).available, false)
  }
})

test('Instagram géré par la routine : Reel seulement, sauf si un autre compte reçoit le type', () => {
  const routine = acc('instagram', { mode: 'routine' })
  assert.deepEqual(kindAvailability('story', [routine], OPEN),
    { available: false, reason: { text: 'Reel seulement : compte géré par la routine', values: {} } })
  assert.equal(kindAvailability('story', [routine, acc('facebook')], OPEN).available, true)
})

test('vidéo toujours disponible ; type fermé partout ; sans post_kinds, natures du registre', () => {
  assert.deepEqual(kindAvailability('video', [], OPEN), { available: true, reason: null })
  assert.deepEqual(kindAvailability('poll', [acc('threads')], OPEN).reason, { text: 'Aucune plateforme ne propose ce type pour l’instant.', values: {} })
  assert.equal(kindAvailability('image', [acc('threads')], null).available, true)
  assert.equal(kindAvailability('image', [acc('instagram')], null).available, false)
})

test('réseaux dans l’ordre du registre, inconnus après dans leur ordre ; nom d’un réseau inconnu : son identifiant', () => {
  assert.deepEqual(registryOrder(['zz', 'linkedin', 'tiktok', 'aa', 'instagram']), ['tiktok', 'instagram', 'linkedin', 'zz', 'aa'])
  assert.equal(platformLabel('linkedin'), 'LinkedIn')
  assert.equal(platformLabel('mastodon'), 'mastodon')
})

test('motifs à traduire avec les textes des types ; module sans le référentiel, qui l’importe', () => {
  assert.deepEqual(Object.values(KIND_OFF_TEXTS).filter(s => !POST_KINDS_TEXTS.includes(s)), [])
  const imports = [...readFileSync(new URL('./post-kinds-availability.ts', import.meta.url), 'utf8').matchAll(/from '([^']+)'/g)].map(m => m[1])
  assert.deepEqual(imports.filter(f => f.startsWith('./post-kinds')), [])
})
