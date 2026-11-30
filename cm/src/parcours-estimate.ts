// Estimation de la place à laisser dans Google Drive (parcours « discussion », pages/parcours/Discussion.tsx).
// Logique pure, testée (parcours-estimate.test.ts). Les limites des plateformes viennent de l'API
// (GET /api/cm/journeys/discussion/state → platform_limits), qui les reprend des constantes du code :
// tiktok_service.MAX_DURATION_SEC (600 s) et max_upload_bytes(), youtube_service.MAX_DURATION_SEC (180 s, Shorts) et
// max_upload_bytes(), instagram_service.MAX_VIDEO_SIZE (300 Mo), MIN_DURATION_SEC (3 s), MAX_DURATION_SEC (900 s),
// le tout borné par CM_MAX_UPLOAD_MB (1 Go par défaut) — les mêmes que cm_service.check_video_for.
// Les débits ci-dessous sont des ordres de grandeur d'une vidéo verticale filmée au téléphone (H.264 / HEVC) :
// c'est une estimation, qui se précise avec la vidéo de test de la personne.
import type { Platform } from './api'

const PLATFORMS: Platform[] = ['tiktok', 'youtube', 'instagram', 'threads', 'facebook']

export const MB = 1024 ** 2
export const GB = 1024 ** 3

/** Débit typique (octets par seconde) par qualité : 720p ≈ 4 Mbit/s, 1080p ≈ 10 Mbit/s, 4K ≈ 45 Mbit/s. */
export const RATES = { '720p': 4e6 / 8, '1080p': 10e6 / 8, '4k': 45e6 / 8 } as const
export const DEFAULT_RATE = RATES['1080p']
export const DEFAULT_SECONDS = 30

export interface PlatformLimit { max_bytes: number; max_duration_sec: number; min_duration_sec: number }
/** Plateformes dont l'API donne les limites (TikTok, YouTube, Instagram ; Threads et Facebook si elle les donne). */
export type PlatformLimits = Partial<Record<Platform, PlatformLimit>> & { upload_max_bytes: number }
export type Typical = 'yes' | 'longer' | 'shorter'
export type Fit = 'ok' | 'too_big' | 'too_long' | 'too_short'

/** « Une vidéo de N secondes pèse entre X et Y selon le format » (720p à 4K), en octets. */
export function sizeRange(seconds: number): { low: number; high: number } {
  const s = Math.max(1, seconds)
  return { low: Math.round(s * RATES['720p']), high: Math.round(s * RATES['4k']) }
}

/** Débit mesuré sur la vidéo de test (octets par seconde), ou null si la durée est inconnue. */
export function measuredRate(size: number | null | undefined, seconds: number | null | undefined): number | null {
  if (!size || !seconds || seconds < 1 || !Number.isFinite(seconds)) return null
  return size / seconds
}

/** Durée habituelle : celle de la vidéo de test, ajustée par « mes vidéos sont plus longues / plus courtes ». */
export function typicalSeconds(testSeconds: number | null | undefined, typical: Typical | null | undefined): number {
  const base = testSeconds && testSeconds >= 1 && Number.isFinite(testSeconds) ? testSeconds : DEFAULT_SECONDS
  return Math.round(typical === 'longer' ? base * 2 : typical === 'shorter' ? base / 2 : base)
}

/** Place à prévoir pour `perTime` vidéos programmées en même temps, arrondie au demi-Go supérieur (0,5 Go au moins).
 *  10 % de marge : couvertures, légendes et écarts d'encodage. */
export function estimate(perTime: number, seconds = DEFAULT_SECONDS, rate: number | null = null): { bytes: number; gb: number } {
  const bytes = Math.max(0, perTime) * Math.max(1, seconds) * (rate ?? DEFAULT_RATE) * 1.1
  return { bytes, gb: Math.max(0.5, Math.ceil((bytes / GB) * 2) / 2) }
}

/** Place libre annoncée (Go ; null = « je ne sais pas ») face au besoin : suffit, un peu juste, ou inconnu. */
export function driveFit(freeGb: number | null, needGb: number): 'ok' | 'tight' | 'none' | 'unknown' {
  if (freeGb == null) return 'unknown'
  if (freeGb <= 0) return 'none'
  return freeGb >= needGb ? 'ok' : 'tight'
}

/** La vidéo de test passe-t-elle sur chaque plateforme (mêmes règles que le serveur) ? */
export function platformFit(limits: PlatformLimits, size: number, seconds: number | null): Partial<Record<Platform, Fit>> {
  const out: Partial<Record<Platform, Fit>> = {}
  for (const p of PLATFORMS) {
    const l = limits[p]
    if (!l) continue
    out[p] = size > l.max_bytes ? 'too_big'
      : seconds != null && seconds > l.max_duration_sec ? 'too_long'
      : seconds != null && seconds < l.min_duration_sec ? 'too_short' : 'ok'
  }
  return out
}
