// FICHIER COPIÉ depuis shared/cm-core/storage.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Stockage d'un tiroir (GET /api/cm/spaces → storage, GET /api/cm/drive/storage) : jauge, phrase « sans limite »,
// médias qui partiraient en premier et visibilité des options Google Drive. Pur : chaque projet affiche et passe les
// clés françaises rendues ici à son `t` (STORAGE_TEXTS les liste toutes, pour les tests de traduction des projets).
import type { RotationCandidate, StorageInfo, StorageState } from './types.ts'

const GB = 1024 ** 3
const MB = 1024 ** 2
/** Même seuil que l'API (presque plein à 90 % du quota). */
export const STORAGE_ALMOST = 0.9

const TEXT = {
  unlimited: 'Pendant la bêta, le stockage est sans limite pour tout ce que vous programmez.',
  used: '{used} utilisés',
  usedOf: '{used} utilisés sur {quota}',
  almostFull: 'Presque plein',
  full: 'Plein',
  rotationTitle: 'Si la place manque, ces médias partiront en premier',
  rotationRule: 'Seuls les médias publiés depuis plus de 72 h partent, les plus anciens d’abord. Couverture, légende, statistiques et liens restent.',
  untitled: 'Publication sans titre',
} as const

export interface StorageTextRef { key: string; params?: Record<string, string> }

/** Taille lisible, en unités binaires comme l'API (« 9,5 Go », « 300 Mo ») ; Mo sous 0,1 Go. */
export function fmtBytes(n: number | null | undefined): string {
  const v = Math.max(0, n ?? 0)
  if (v >= GB / 10) return `${(v / GB).toFixed(1).replace('.', ',')} Go`
  return `${v > 0 ? Math.max(1, Math.floor(v / MB)) : 0} Mo`
}

type Info = Pick<StorageInfo, 'used_bytes' | 'quota_bytes'> & Partial<Pick<StorageInfo, 'state' | 'unlimited'>>

/** Sans quota pour ce tiroir. `unlimited` absent : déduit de `quota_bytes`. */
export const isUnlimited = (s: Info): boolean => s.unlimited ?? !(s.quota_bytes && s.quota_bytes > 0)

/** État du stockage : celui de l'API, sinon calculé sur la place prise. Jamais 'missing' : ce module ne parle que du
 *  stockage Chapote. */
export function storageState(s: Info): Exclude<StorageState, 'missing'> {
  if (s.state === 'ok' || s.state === 'almost_full' || s.state === 'full') return s.state
  if (isUnlimited(s) || !s.quota_bytes) return 'ok'
  if (s.used_bytes >= s.quota_bytes) return 'full'
  return s.used_bytes >= STORAGE_ALMOST * s.quota_bytes ? 'almost_full' : 'ok'
}

export interface StorageGauge {
  state: Exclude<StorageState, 'missing'>
  /** Part utilisée entre 0 et 1 ; null sans quota (pas de barre). */
  ratio: number | null
  /** Ligne de place prise. */
  usage: StorageTextRef
  /** « Presque plein » ou « Plein » ; null quand tout va bien. */
  badge: string | null
  /** Phrase « sans limite », seulement quand l'API dit qu'il n'y a pas de quota. */
  notice: string | null
}

/** Jauge du stockage Chapote : barre et « 9,5 Go utilisés sur 10,0 Go » avec un quota ; sans quota, place prise et
 *  phrase « sans limite ». */
export function storageGauge(s: Info): StorageGauge {
  const state = storageState(s)
  const badge = state === 'full' ? TEXT.full : state === 'almost_full' ? TEXT.almostFull : null
  const used = fmtBytes(s.used_bytes)
  if (isUnlimited(s) || !s.quota_bytes) return { state, ratio: null, usage: { key: TEXT.used, params: { used } }, badge, notice: s.unlimited === true ? TEXT.unlimited : null }
  return {
    state, ratio: Math.min(1, Math.max(0, s.used_bytes / s.quota_bytes)),
    usage: { key: TEXT.usedOf, params: { used, quota: fmtBytes(s.quota_bytes) } }, badge, notice: null,
  }
}

export interface RotationRow { postId: number; title: string; untitled: boolean; at: string; size: string }
export interface RotationList { title: string; rule: string; rows: RotationRow[] }

/** Médias qui partiraient en premier, plus anciens d'abord, montrés seulement quand le stockage est presque plein ou
 *  plein (null sinon, ou si l'API n'en donne aucun). `title` d'une ligne sans titre : clé « Publication sans titre ».
 *  `at` : date ISO, formatée par le projet. */
export function rotationList(s: Info & Pick<StorageInfo, 'rotation_next'>, max = 5): RotationList | null {
  if (storageState(s) === 'ok' || isUnlimited(s)) return null
  const rows = [...(s.rotation_next ?? [])]
    .sort((a: RotationCandidate, b: RotationCandidate) => a.at.localeCompare(b.at) || a.post_id - b.post_id)
    .slice(0, Math.max(0, max))
    .map((c): RotationRow => {
      const title = (c.title ?? '').trim()
      return { postId: c.post_id, title: title || TEXT.untitled, untitled: !title, at: c.at, size: fmtBytes(c.bytes) }
    })
  return rows.length ? { title: TEXT.rotationTitle, rule: TEXT.rotationRule, rows } : null
}

/** Options Google Drive à montrer : seulement pour un tiroir qui en a déjà relié un. Sans `provider`, le serveur ne
 *  connaît que le Drive : options montrées. */
export function driveVisible(s: Partial<Pick<StorageInfo, 'provider' | 'drive_available'>> | null | undefined): boolean {
  if (!s) return false
  return s.provider == null ? true : s.drive_available === true
}

/** Tous les textes (clés françaises) de ce module. */
export const STORAGE_TEXTS: readonly string[] = Object.values(TEXT)
