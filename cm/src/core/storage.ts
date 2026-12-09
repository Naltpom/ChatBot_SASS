// FICHIER COPIÉ depuis shared/cm-core/storage.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Stockage d'un tiroir (GET /api/cm/spaces → storage, GET /api/cm/drive/storage) : jauge, phrase « sans limite »,
// médias qui partiraient en premier et visibilité des options Google Drive ; écrans d'administration du stockage
// (GET /api/cm/admin/storage…) : tailles, saisie d'un quota en Go, remplissage et courbe. Pur : chaque projet affiche et passe les
// clés françaises rendues ici à son `t` (STORAGE_TEXTS les liste toutes, pour les tests de traduction des projets).
import type { AdminStorageDay, AdminStorageQuota, AdminStorageQuotaImpact, AdminStorageSeries, RotationCandidate, StorageInfo, StorageState } from './types.ts'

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
  rotationAfter: 'Espace plein : les médias les plus anciens déjà publiés pourront être supprimés à partir du {date}.',
  rotationNow: 'Espace plein : les médias les plus anciens déjà publiés peuvent être supprimés dès maintenant.',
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

/** Début de la rotation passive, montré seulement quand le stockage est plein et que l'API le donne ; date passée à
 *  `now` : phrase « dès maintenant », sans date. `at` : date ISO, formatée par le projet dans `{date}`. */
export function rotationNotice(s: Info & Partial<Pick<StorageInfo, 'rotation_after'>>, now: Date = new Date()): { key: string; at: string } | null {
  if (storageState(s) !== 'full' || isUnlimited(s) || !s.rotation_after) return null
  const due = Date.parse(s.rotation_after) <= now.getTime()
  return { key: due ? TEXT.rotationNow : TEXT.rotationAfter, at: s.rotation_after }
}

/** Options Google Drive à montrer : seulement pour un tiroir qui en a déjà relié un. Sans `provider`, le serveur ne
 *  connaît que le Drive : options montrées. */
export function driveVisible(s: Partial<Pick<StorageInfo, 'provider' | 'drive_available'>> | null | undefined): boolean {
  if (!s) return false
  return s.provider == null ? true : s.drive_available === true
}


// --- administration du stockage ---
/** 1 Go de la saisie et de l'affichage : unités binaires, comme l'API. */
export const GIB = GB
const TIB = 1024 ** 4
/** Plus grand quota accepté par l'API (100 To). */
export const MAX_QUOTA_BYTES = 100 * TIB
/** Périodes proposées pour la courbe, en jours. */
export const STORAGE_RANGES = [30, 90, 365] as const
export const STORAGE_DEFAULT_RANGE = 90

const SIZE = { tb: '{n} To', gb: '{n} Go', mb: '{n} Mo' } as const
/** Taille lisible (clé et nombre pour le `t` du projet, qui formate le nombre) : To dès 1 To, Go dès 0,1 Go, sinon
 *  Mo entiers. */
export function sizeText(bytes: number | null | undefined): { text: string; n: number } {
  const v = Math.max(0, bytes ?? 0)
  if (v >= TIB) return { text: SIZE.tb, n: Math.round((v / TIB) * 100) / 100 }
  if (v >= GB / 10) return { text: SIZE.gb, n: Math.round((v / GB) * 10) / 10 }
  return { text: SIZE.mb, n: Math.round(v / MB) }
}

/** Valeur du champ « Go » d'un quota : vide sans limite (null ou 0), sinon en Go, deux décimales au plus. */
export function gbInput(bytes: number | null | undefined): string {
  if (!bytes) return ''
  return String(Math.round((bytes / GB) * 100) / 100)
}

/** Saisie en Go → octets : vide ou 0 = 0 (sans limite), virgule ou point ; négatif, texte ou plus de 100 To :
 *  undefined (invalide). */
export function parseGb(s: string | undefined): number | undefined {
  const v = (s ?? '').trim().replace(',', '.')
  if (!v) return 0
  if (!/^\d+(\.\d+)?$/.test(v)) return undefined
  const bytes = Math.round(Number(v) * GB)
  return bytes > MAX_QUOTA_BYTES ? undefined : bytes
}

export type StorageTone = 'ok' | 'warn' | 'danger' | 'muted'

/** Couleur d'un remplissage en % : rouge plein, orange dès le seuil « presque plein » de l'API, gris sans plafond. */
export function storageTone(percent: number | null | undefined): StorageTone {
  if (percent == null) return 'muted'
  if (percent >= 100) return 'danger'
  return percent >= STORAGE_ALMOST * 100 ? 'warn' : 'ok'
}

/** Part utilisée en % (entier), null sans plafond. */
export const usedPercent = (used: number, limit: number | null | undefined): number | null =>
  limit ? Math.round((used / limit) * 100) : null

/** Quota qui s'applique à une personne : son exception, sinon le défaut ; `bytes` null = sans limite. */
export function effectiveQuota(exception: Pick<AdminStorageQuota, 'quota_bytes'> | null | undefined,
  defaultBytes: number | null | undefined): { bytes: number | null; source: 'exception' | 'default' } {
  if (exception) return { bytes: exception.quota_bytes || null, source: 'exception' }
  return { bytes: defaultBytes || null, source: 'default' }
}

const IMPACT = {
  one: '1 tiroir dépasse ce quota ({over} en trop). Les médias les plus anciens publiés pourront être supprimés après un préavis de {days} jours. Confirmer ?',
  many: '{n} tiroirs dépassent ce quota ({over} en trop). Les médias les plus anciens publiés pourront être supprimés après un préavis de {days} jours. Confirmer ?',
} as const

/** Quota à mesurer avant de l'enregistrer : un quota posé (> 0) plus bas que celui qui s'applique (null ou 0 = sans
 *  limite). */
export function quotaLowered(current: number | null | undefined, next: number | null | undefined): boolean {
  if (!next) return false
  return !current || next < current
}

export interface QuotaImpactQuestion { key: string; n: number; bytesOver: number; days: number }

/** Question à poser quand des tiroirs dépassent le quota mesuré ; null si aucun. `{over}` : taille de `bytesOver`
 *  formatée par le projet. */
export function quotaImpactQuestion(i: Pick<AdminStorageQuotaImpact, 'drawers_over' | 'bytes_over' | 'notice_days'>): QuotaImpactQuestion | null {
  if (!(i.drawers_over > 0)) return null
  return { key: i.drawers_over === 1 ? IMPACT.one : IMPACT.many, n: i.drawers_over, bytesOver: i.bytes_over, days: i.notice_days }
}

/** Avant d'enregistrer `next` à la place de `current` : un quota abaissé est mesuré (`measure`), et s'il fait déborder
 *  des tiroirs, la personne confirme (`ask`). `true` : on peut enregistrer. */
export async function confirmLoweredQuota(current: number | null | undefined, next: number | null | undefined,
  measure: () => Promise<Pick<AdminStorageQuotaImpact, 'drawers_over' | 'bytes_over' | 'notice_days'>>,
  ask: (q: QuotaImpactQuestion) => Promise<boolean>): Promise<boolean> {
  if (!quotaLowered(current, next)) return true
  const q = quotaImpactQuestion(await measure())
  return q ? ask(q) : true
}

/** Espace occupé à la fin de la période (le dernier jour, sinon l'avant-période). */
export const lastTotal = (s: Pick<AdminStorageSeries, 'days' | 'start_total_bytes'>): number =>
  s.days.at(-1)?.total_bytes ?? s.start_total_bytes

/** Courbe de l'espace occupé dans un cadre `w` × `h` : points SVG (`x,y` séparés par des espaces), de 0 en bas au
 *  plus haut total en haut ; un seul jour : un trait plat sur toute la largeur. */
export function curvePoints(days: Pick<AdminStorageDay, 'total_bytes'>[], w: number, h: number): { points: string; max: number } {
  const max = days.reduce((m, d) => Math.max(m, d.total_bytes), 0)
  if (!days.length) return { points: '', max }
  const y = (v: number) => Math.round((max ? h - (v / max) * h : h) * 10) / 10
  if (days.length === 1) return { points: `0,${y(days[0].total_bytes)} ${w},${y(days[0].total_bytes)}`, max }
  const step = w / (days.length - 1)
  return { points: days.map((d, i) => `${Math.round(i * step * 10) / 10},${y(d.total_bytes)}`).join(' '), max }
}

/** Tous les textes (clés françaises) de ce module. */
export const STORAGE_TEXTS: readonly string[] = [...Object.values(TEXT), ...Object.values(SIZE), ...Object.values(IMPACT)]
