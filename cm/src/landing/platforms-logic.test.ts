import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { PLATFORM_IDS } from '../core/socle/platforms.ts'
import { META } from '../core/apps/accueil/landing/features.ts'
import { CURRENT_APPROVALS, betaNetworkStates, isOpen, networkLine, networkState, networkStates, type Approvals } from './platforms-logic.ts'

const ALL: Approvals[] = [
  { meta: 'standard', tiktok: 'en_revue' }, { meta: 'avance', tiktok: 'en_revue' },
  { meta: 'standard', tiktok: 'accepte' }, { meta: 'avance', tiktok: 'accepte' },
]

test('un état par plateforme du registre, dans son ordre, avec son nom et sa pastille', () => {
  for (const a of ALL) {
    const states = networkStates(a)
    assert.deepEqual(states.map(s => s.platform), [...PLATFORM_IDS])
    for (const s of states) {
      assert.ok(s.name.length > 0, s.platform)
      assert.ok(s.badge.length > 0, s.platform)
    }
  }
})

test('par défaut : les validations du jour', () => {
  assert.deepEqual(networkStates(), networkStates(CURRENT_APPROVALS))
})

test('accès Meta « avance » : Instagram, Threads et Facebook s’ouvrent, les autres ne bougent pas', () => {
  const before = networkStates({ meta: 'standard', tiktok: 'en_revue' })
  const after = networkStates({ meta: 'avance', tiktok: 'en_revue' })
  for (const [i, s] of before.entries()) {
    const meta = META.includes(s.platform)
    if (meta) {
      assert.equal(s.access, 'bientot', s.platform)
      assert.equal(s.detail, 'Validation Meta en cours', s.platform)
      assert.equal(after[i].access, 'oui', s.platform)
      assert.equal(after[i].badge, 'Disponible', s.platform)
      assert.equal(after[i].detail, null, s.platform)
    } else {
      assert.deepEqual(after[i], s, s.platform)
    }
  }
  assert.equal(before.filter(s => !isOpen(s)).length, 3)
})

test('TikTok : brouillon ou privé tant que l’audit est en revue, disponible ensuite', () => {
  const review = networkState('tiktok', { meta: 'standard', tiktok: 'en_revue' })
  assert.equal(review.access, 'limite')
  assert.equal(review.badge, 'Brouillon ou privé')
  assert.equal(review.detail, 'Audit TikTok en cours')
  assert.ok(isOpen(review))
  const accepted = networkState('tiktok', { meta: 'standard', tiktok: 'accepte' })
  assert.equal(accepted.access, 'oui')
  assert.equal(accepted.badge, 'Disponible')
  assert.equal(accepted.detail, null)
})

test('YouTube et Podcast : disponibles quelles que soient les validations', () => {
  for (const a of ALL) {
    for (const p of ['youtube', 'podcast'] as const) assert.equal(networkState(p, a).access, 'oui', p)
  }
  assert.equal(networkState('podcast').detail, 'Par flux RSS')
})

test('LinkedIn : publie, sans statistiques, quelles que soient les validations Meta et TikTok', () => {
  for (const a of ALL) {
    const s = networkState('linkedin', a)
    assert.equal(s.access, 'limite')
    assert.equal(s.badge, 'Sans statistiques')
    assert.equal(s.detail, 'Statistiques : validation LinkedIn en attente')
    assert.ok(isOpen(s))
  }
})

test('vue bêta : sept réseaux disponibles, la limite dite par ce que la personne fait', () => {
  const beta = betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })
  assert.deepEqual(beta.map(s => s.platform), [...PLATFORM_IDS])
  for (const s of beta) {
    assert.ok(isOpen(s), s.platform)
    assert.equal(s.badge, 'Disponible', s.platform)
    assert.doesNotMatch(s.detail ?? '', /bientôt|validation|audit|attente/i, s.platform)
  }
  const by = Object.fromEntries(beta.map(s => [s.platform, s]))
  for (const p of META) assert.deepEqual([by[p].access, by[p].detail], ['oui', null], p)
  assert.deepEqual([by.tiktok.access, by.tiktok.detail], ['limite', 'Publication à valider dans l’app TikTok'])
  assert.deepEqual([by.linkedin.access, by.linkedin.detail], ['limite', 'Sans statistiques pour l’instant'])
  assert.deepEqual([by.youtube.detail, by.podcast.detail], [null, 'Par flux RSS'])
})

test('vue bêta, audit TikTok passé : TikTok disponible sans précision', () => {
  const tiktok = betaNetworkStates({ meta: 'standard', tiktok: 'accepte' }).find(s => s.platform === 'tiktok')
  assert.deepEqual([tiktok?.access, tiktok?.badge, tiktok?.detail], ['oui', 'Disponible', null])
})

test('bandeau des réseaux : les ouverts, puis les autres', () => {
  assert.deepEqual(networkLine(betaNetworkStates({ meta: 'standard', tiktok: 'en_revue' })), {
    open: 'TikTok · YouTube · Instagram · Threads · Facebook · Podcast · LinkedIn', soon: '',
  })
  assert.deepEqual(networkLine(networkStates({ meta: 'standard', tiktok: 'en_revue' })), {
    open: 'TikTok · YouTube · Podcast · LinkedIn', soon: 'Instagram, Threads, Facebook',
  })
})

// Libellés passés à t() par variable : `npm run i18n:check` ne les voit pas. Même lecture des clés que lui.
test('chaque libellé a sa traduction anglaise', () => {
  const dir = new URL('../lib/i18n/en/', import.meta.url).pathname
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  const texts = ALL.flatMap(a => [...networkStates(a), ...betaNetworkStates(a)].flatMap(s => [s.badge, s.detail ?? '']).filter(Boolean))
  assert.deepEqual([...new Set(texts)].filter(s => !keys.has(s)), [])
})
