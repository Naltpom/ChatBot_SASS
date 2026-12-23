// FICHIER COPIÉ depuis shared/cm-core/socle/storage.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Stockage d'un tiroir (GET /api/cm/spaces → storage, GET /api/cm/drive/storage) : jauge, phrase « sans limite »,
// médias qui partiraient en premier et visibilité des options Google Drive ; écrans d'administration du stockage
// (GET /api/cm/admin/storage…) : tailles, saisie d'un quota en Go, remplissage et courbe ; dépôt qui demande de faire de
// la place (409 rotation_required) et durée de conservation des médias publiés. Pur : chaque projet affiche et passe les
// clés françaises rendues ici à son `t` (STORAGE_TEXTS les liste toutes, pour les tests de traduction des projets).
import type { AdminStorageDay, AdminStorageQuota, AdminStorageQuotaImpact, AdminStorageSeries, RetentionDays, RetentionDue, RetentionPurged, RotationCandidate, RotationRequired, StorageInfo, StorageState } from './types.ts'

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


// --- dépôt qui demande de faire de la place ---
const ROTATION_ASK = {
  title: 'Faire de la place ?',
  message: 'Pour faire de la place, ces publications déjà publiées perdront leur média (la légende, les chiffres et les liens restent). Supprimer et publier ?',
  confirm: 'Supprimer et continuer',
  cancel: 'Annuler',
  untitled: 'Sans titre',
  line: '{title} · {kind} · {size} · publiée le {date}',
  lineUndated: '{title} · {kind} · {size}',
  more: '… et {n} autres',
  tooLarge: 'Ce fichier fait {needed}, plus que tout votre espace de stockage ({quota}) : réduisez-le ou demandez plus d’espace.',
  full: 'Quota de stockage atteint : ce fichier fait {needed}, il reste {free}. Ce qui reste est programmé, en cours, publié récemment ou encore relançable, rien ne peut être supprimé pour faire de la place : supprimez des publications dont vous n’avez plus besoin, ou demandez plus d’espace.',
  ownerOnly: 'Le stockage de ce tiroir est plein : seul son propriétaire peut libérer de la place, depuis la page Stockage de cm.chapote.fr.',
} as const
/** Demandes d'accord successives au plus pour un même dépôt (le plan peut changer entre deux envois). */
const ROTATION_ASK_MAX = 3
const KIND: Readonly<Record<string, string>> = {
  video: 'Vidéo', image: 'Image', carousel: 'Carrousel', text: 'Texte', story: 'Story', audio: 'Son', poll: 'Sondage', long_text: 'Texte long', thread: 'Fil de posts',
}
const KIND_OTHER = 'Publication'

/** Lecture d'une erreur d'API (`status`, `data` de l'ApiError de chaque projet) : le 409 rotation_required, sinon
 *  null. */
export function rotationRequired(e: unknown): RotationRequired | null {
  const err = e as { status?: number; data?: Partial<RotationRequired> } | null
  const d = err?.data
  if (err?.status !== 409 || d?.code !== 'rotation_required' || !Array.isArray(d.candidates)) return null
  const ids = Array.isArray(d.candidate_ids) ? d.candidate_ids.filter(n => typeof n === 'number') : d.candidates.map(c => c.post_id)
  return {
    code: 'rotation_required', needed_bytes: d.needed_bytes ?? 0, free_bytes: d.free_bytes ?? 0, freed_bytes: d.freed_bytes ?? 0, candidates: d.candidates,
    candidates_count: Math.max(d.candidates.length, typeof d.candidates_count === 'number' ? d.candidates_count : ids.length), candidate_ids: ids,
  }
}

export interface RotationQuestionRow {
  postId: number
  /** Titre, ou clé « Sans titre » (`untitled`). */
  title: string
  untitled: boolean
  /** Clé de la nature (« Vidéo », « Image »…). */
  kind: string
  sizeBytes: number
  /** Date ISO de publication, formatée par le projet ; null : inconnue. */
  publishedAt: string | null
  /** Phrase de la ligne : `{title}`, `{kind}`, `{size}` et, s'il y a une date, `{date}`. */
  line: string
}
export interface RotationQuestion {
  title: string; message: string; confirm: string; cancel: string; rows: RotationQuestionRow[]
  /** Publications du plan non listées : clé « … et {n} autres » et leur nombre ; null : toutes sont listées. */
  more: { key: string; n: number } | null
}

/** Question à poser avant de retirer les médias de `r.candidates`, dans l'ordre de l'API ; `candidates_count` au-delà
 *  de la liste : ligne « … et N autres ». */
export function rotationQuestion(r: Pick<RotationRequired, 'candidates'> & Partial<Pick<RotationRequired, 'candidates_count'>>): RotationQuestion {
  const rows = r.candidates.map((c): RotationQuestionRow => {
    const title = (c.title ?? '').trim()
    return {
      postId: c.post_id, title: title || ROTATION_ASK.untitled, untitled: !title, kind: KIND[c.kind] ?? KIND_OTHER,
      sizeBytes: Math.max(0, c.size_bytes ?? 0), publishedAt: c.published_at ?? null, line: c.published_at ? ROTATION_ASK.line : ROTATION_ASK.lineUndated,
    }
  })
  const rest = (r.candidates_count ?? rows.length) - rows.length
  return { title: ROTATION_ASK.title, message: ROTATION_ASK.message, confirm: ROTATION_ASK.confirm, cancel: ROTATION_ASK.cancel, rows,
    more: rest > 0 ? { key: ROTATION_ASK.more, n: rest } : null }
}

/** Dépôt abandonné à la question « Supprimer et publier ? » : rien n'est envoyé, l'écran reste tel quel sans
 *  message d'erreur. */
export const ROTATION_CANCELLED = 'rotation_cancelled'
export const isRotationCancelled = (e: unknown): boolean => (e as { code?: unknown } | null)?.code === ROTATION_CANCELLED

/** Accord envoyé avec un dépôt : `false` tant que la personne n'a rien accepté, sinon les publications acceptées. */
export type RotationConsent = false | number[]

/** Envoie le dépôt (`send(false)`) ; sur un 409 rotation_required, pose la question (`ask`) et renvoie la même
 *  requête avec les publications acceptées (`candidate_ids`). Plan changé entre-temps : nouvelle question, au plus
 *  ROTATION_ASK_MAX fois. Refus : erreur reconnue par `isRotationCancelled`. Sans `ask`, l'erreur de l'API remonte
 *  telle quelle. */
export async function withRotationConsent<T>(send: (consent: RotationConsent) => Promise<T>, ask?: (q: RotationQuestion) => Promise<boolean>): Promise<T> {
  let consent: RotationConsent = false
  for (let asked = 0; ; asked++) {
    try {
      return await send(consent)
    } catch (e) {
      const r = rotationRequired(e)
      if (!r || !ask || asked >= ROTATION_ASK_MAX) throw e
      if (!(await ask(rotationQuestion(r)))) throw Object.assign(new Error(ROTATION_CANCELLED), { code: ROTATION_CANCELLED })
      consent = r.candidate_ids
    }
  }
}

/** Corps d'un dépôt (POST /api/cm/posts, PUT /api/cm/posts/{id}/video) avec l'accord, toujours présent : un corps
 *  sans `confirm_rotation` garde la rotation automatique. */
export const withRotationBody = <B extends object>(body: B, consent: RotationConsent): B & { confirm_rotation: RotationConsent } =>
  ({ ...body, confirm_rotation: consent })

/** Dépôt refusé faute de place (409 storage_full) : phrase et tailles, à formater par le projet dans `{needed}`,
 *  `{free}` et `{quota}`. `reason` 'file_too_large' : fichier plus grand que tout le quota ; 'owner_only' : tiroir
 *  d'une autre personne, seule à pouvoir faire de la place ; sinon la rotation ne suffirait pas. null pour toute
 *  autre erreur, ou s'il manque une taille (le projet montre alors le message du serveur). */
export function storageFullText(e: unknown): { key: string; neededBytes: number; freeBytes: number | null; quotaBytes: number | null } | null {
  const d = (e as { data?: { code?: unknown; reason?: unknown; needed_bytes?: unknown; free_bytes?: unknown; quota_bytes?: unknown } } | null)?.data
  if (d?.code !== 'storage_full' || typeof d.needed_bytes !== 'number') return null
  const free = typeof d.free_bytes === 'number' ? d.free_bytes : null
  const quota = typeof d.quota_bytes === 'number' ? d.quota_bytes : null
  if (d.reason === 'owner_only') return { key: ROTATION_ASK.ownerOnly, neededBytes: d.needed_bytes, freeBytes: free, quotaBytes: quota }
  if (d.reason === 'file_too_large') return quota == null ? null : { key: ROTATION_ASK.tooLarge, neededBytes: d.needed_bytes, freeBytes: free, quotaBytes: quota }
  return free == null ? null : { key: ROTATION_ASK.full, neededBytes: d.needed_bytes, freeBytes: free, quotaBytes: quota }
}

// --- conservation des médias publiés ---
/** Durées proposées, de la plus courte à la plus longue ; « Jamais » en plus (null). 0 : juste après publication. */
export const RETENTION_DAYS: readonly RetentionDays[] = [0, 1, 7, 30, 90]
const RETENTION = {
  label: 'Supprimer mes médias publiés',
  never: 'Jamais',
  afterPublish: 'Juste après publication (gardés 1 h)',
  day: '1 jour après publication',
  days: '{n} jours après publication',
  help: 'Seul le fichier part : la publication, sa couverture, sa légende et ses statistiques restent. Rien n’est supprimé d’une publication en brouillon, programmée, en cours ou en échec.',
  saved: 'Conservation enregistrée.',
} as const
const PURGE = {
  none: 'Rien à supprimer pour l’instant : chaque média partira de lui-même dans l’heure qui suit son échéance.',
  one: '1 fichier ({size}) a dépassé ce délai. Il partira de lui-même dans l’heure, ou tout de suite avec « Vider maintenant ».',
  many: '{n} fichiers ({size}) ont dépassé ce délai. Ils partiront d’eux-mêmes dans l’heure, ou tout de suite avec « Vider maintenant ».',
  button: 'Vider maintenant',
  confirmTitle: 'Supprimer ces médias ?',
  confirmOne: '1 fichier ({size}) sera supprimé définitivement du stockage. La publication, sa couverture, sa légende et ses statistiques restent.',
  confirmMany: '{n} fichiers ({size}) seront supprimés définitivement du stockage. Les publications, leurs couvertures, légendes et statistiques restent.',
  confirmOk: 'Supprimer',
  done: 'Médias supprimés : {size} libérés.',
  doneMore: 'Médias supprimés : {size} libérés. Le reste part de lui-même dans l’heure.',
} as const
export const RETENTION_PURGE_BUTTON = PURGE.button
export const RETENTION_PURGE_CONFIRM_TITLE = PURGE.confirmTitle
export const RETENTION_PURGE_CONFIRM_OK = PURGE.confirmOk
export const RETENTION_LABEL = RETENTION.label
export const RETENTION_HELP = RETENTION.help
export const RETENTION_SAVED = RETENTION.saved

export interface RetentionOption { value: RetentionDays | null; key: string; n?: number }
/** Choix « Jamais / juste après publication / 1, 7, 30, 90 jours après publication » : clé et nombre pour le `t` du
 *  projet. */
export const retentionOptions = (): RetentionOption[] =>
  [{ value: null, key: RETENTION.never }, ...RETENTION_DAYS.map((n): RetentionOption =>
    n === 0 ? { value: n, key: RETENTION.afterPublish } : n === 1 ? { value: n, key: RETENTION.day } : { value: n, key: RETENTION.days, n })]

/** Durée lue de l'API ; toute valeur hors des choix vaut « Jamais ». */
export const retentionValue = (v: unknown): RetentionDays | null => (RETENTION_DAYS as readonly unknown[]).includes(v) ? (v as RetentionDays) : null

/** Valeur d'un champ de formulaire (« never », « 7 »…) et retour. */
export const retentionField = (v: RetentionDays | null): string => (v == null ? 'never' : String(v))
export const parseRetentionField = (s: string): RetentionDays | null => retentionValue(Number(s))

/** Le réglage se montre si le serveur le connaît (`retention_days` présent) et se modifie pour mon tiroir seulement :
 *  le tiroir partagé avec moi (`not_needed`) est l'affaire de son propriétaire. */
export function retentionAccess(s: { retention_days?: unknown; not_needed?: boolean } | null | undefined): 'edit' | 'read' | null {
  if (!s || s.retention_days === undefined) return null
  return s.not_needed ? 'read' : 'edit'
}

/** Phrase sous le réglage quand une conservation est choisie : ce qui a dépassé le délai, avec `{n}` et `{size}` (taille
 *  à formater par le projet), et si « Vider maintenant » a quelque chose à faire. null : rien à montrer (pas de
 *  conservation choisie, tiroir d'une autre personne, serveur sans ce champ). */
export function retentionDueText(due: RetentionDue | null | undefined): { key: string; n: number; bytes: number; purgeable: boolean } | null {
  if (!due) return null
  const n = due.files
  return { key: n === 0 ? PURGE.none : n === 1 ? PURGE.one : PURGE.many, n, bytes: due.bytes, purgeable: n > 0 }
}

/** Texte de la confirmation avant « Vider maintenant », avec `{n}` et `{size}`. */
export const retentionPurgeConfirm = (due: RetentionDue): { key: string; n: number; bytes: number } =>
  ({ key: due.files === 1 ? PURGE.confirmOne : PURGE.confirmMany, n: due.files, bytes: due.bytes })

/** Message après « Vider maintenant », avec `{size}` (octets libérés). */
export const retentionPurgedText = (r: RetentionPurged): { key: string; bytes: number } =>
  ({ key: r.freed.remaining ? PURGE.doneMore : PURGE.done, bytes: r.freed.bytes })

/** Tous les textes (clés françaises) de ce module. */
export const STORAGE_TEXTS: readonly string[] = [...Object.values(TEXT), ...Object.values(SIZE), ...Object.values(IMPACT),
  ...Object.values(ROTATION_ASK), ...new Set(Object.values(KIND)), KIND_OTHER, ...Object.values(RETENTION), ...Object.values(PURGE)]
