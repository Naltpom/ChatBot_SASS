import { test } from 'node:test'
import assert from 'node:assert/strict'

const { DEFAULT_RATE, GB, MB, RATES, driveFit, estimate, measuredRate, platformFit, sizeRange, typicalSeconds } = await import('./parcours-estimate.ts')

// Limites telles que l'API les rend (constantes de tiktok_service, youtube_service, instagram_service, CM_MAX_UPLOAD_MB).
const LIMITS = {
  upload_max_bytes: 1024 * MB,
  tiktok: { max_bytes: 1024 * MB, max_duration_sec: 600, min_duration_sec: 0 },
  youtube: { max_bytes: 1024 * MB, max_duration_sec: 180, min_duration_sec: 0 },
  instagram: { max_bytes: 300 * MB, max_duration_sec: 900, min_duration_sec: 3 },
}

test('poids d’une vidéo de N secondes : du 720p au 4K', () => {
  const r = sizeRange(30)
  assert.equal(r.low, 30 * RATES['720p'])          // 15 Mo
  assert.equal(r.high, 30 * RATES['4k'])           // ~169 Mo
  assert.ok(r.low < 30 * DEFAULT_RATE && 30 * DEFAULT_RATE < r.high)
  assert.equal(sizeRange(0).low, RATES['720p'])    // au moins une seconde
})

test('estimation : N vidéos à la fois, arrondie au demi-Go supérieur, 0,5 Go au moins', () => {
  // 30 vidéos de 30 s en 1080p : 30 × 30 × 1,25 Mo × 1,1 ≈ 1,15 Go -> 1,5 Go.
  assert.equal(estimate(30).gb, 1.5)
  assert.equal(estimate(1).gb, 0.5)
  assert.equal(estimate(0).gb, 0.5)
  // 100 vidéos : linéaire.
  const e = estimate(100, 30)
  assert.ok(Math.abs(e.bytes - 100 * 30 * DEFAULT_RATE * 1.1) < 1)
  assert.equal(e.gb, 4)
  // Débit mesuré sur la vidéo de test : remplace l'ordre de grandeur.
  assert.equal(estimate(10, 60, 4 * MB).gb, Math.ceil((10 * 60 * 4 * MB * 1.1 / GB) * 2) / 2)
})

test('vidéo de test : débit mesuré et durée habituelle ajustée', () => {
  assert.equal(measuredRate(40 * MB, 20), 2 * MB)
  assert.equal(measuredRate(40 * MB, null), null)
  assert.equal(measuredRate(0, 20), null)
  assert.equal(measuredRate(10, Number.NaN), null)
  assert.equal(typicalSeconds(40, 'yes'), 40)
  assert.equal(typicalSeconds(40, 'longer'), 80)
  assert.equal(typicalSeconds(40, 'shorter'), 20)
  assert.equal(typicalSeconds(null, 'yes'), 30)          // durée inconnue : 30 s
})

test('place du Drive face au besoin', () => {
  assert.equal(driveFit(null, 1.5), 'unknown')
  assert.equal(driveFit(0, 1.5), 'none')
  assert.equal(driveFit(5, 1.5), 'ok')
  assert.equal(driveFit(5, 6), 'tight')
})

test('limites des plateformes : taille, durée maximale, durée minimale d’un Reel', () => {
  assert.deepEqual(platformFit(LIMITS, 50 * MB, 30), { tiktok: 'ok', youtube: 'ok', instagram: 'ok' })
  assert.deepEqual(platformFit(LIMITS, 400 * MB, 30), { tiktok: 'ok', youtube: 'ok', instagram: 'too_big' })
  assert.deepEqual(platformFit(LIMITS, 50 * MB, 240), { tiktok: 'ok', youtube: 'too_long', instagram: 'ok' })
  assert.deepEqual(platformFit(LIMITS, 1 * MB, 2), { tiktok: 'ok', youtube: 'ok', instagram: 'too_short' })
  assert.equal(platformFit(LIMITS, 2 * GB, 30).tiktok, 'too_big')
  assert.deepEqual(platformFit(LIMITS, 50 * MB, null), { tiktok: 'ok', youtube: 'ok', instagram: 'ok' })
})
