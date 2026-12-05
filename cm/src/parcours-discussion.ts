// Logique pure de la conversation du parcours « discussion » (pages/parcours/Discussion.tsx ; testée :
// parcours-discussion.test.ts). La conversation est surtout scriptée : ce qui s'affiche se déduit des réponses
// (gardées sur le compte provisoire : PUT /api/cm/journeys/discussion/chat, et dans l'onglet avant qu'il existe)
// et de l'état du serveur (vidéo reçue, compte connecté, publication de test programmée, partie, en ligne).
// Rien n'est rejoué : recharger la page, ou revenir d'une connexion chez TikTok / Google / Instagram, retrouve la
// conversation au même endroit.
import type { Platform } from './api'
import type { Typical } from './parcours-estimate'

export type Who = 'own' | 'others' | 'both'
export type Count = '1' | '2-5' | '6-20' | '20+'
export type DriveSpace = '0' | '5' | '15' | '100' | 'unsure'
export type NotifChoice = 'all' | 'important' | 'minimum'
export type CommentOutcome = 'seen' | 'none' | 'unsupported' | 'skipped'

export interface Answers {
  who?: Who
  count?: Count
  platforms?: Platform[]
  drive?: DriveSpace
  per_time?: number
  typical?: Typical
  caption?: 'own' | 'help'
  caption_done?: boolean
  palette?: string
  theme?: string
  notif?: NotifChoice | 'skip'
  tour_done?: boolean
  comment?: CommentOutcome
  video_seconds?: number        // durée de la vidéo de test (lue par le navigateur)
  test_platform?: Platform      // plateforme choisie pour l'essai (avant la connexion)
  comment_text?: string         // le commentaire vu, pour le remontrer après un rechargement
  comment_author?: string
  comment_mine?: boolean
}

export type Step =
  | 'who' | 'count' | 'platforms' | 'drive' | 'per_time' | 'video' | 'typical' | 'caption' | 'caption_edit'
  | 'connect' | 'schedule' | 'palette' | 'theme' | 'notif' | 'tour' | 'waiting' | 'comment' | 'finalise'

/** Ce que l'écran sait du serveur (GET /api/cm/journeys/discussion/state). */
export interface ServerView {
  uploaded: boolean          // vidéo de test reçue en entier
  accounts: number           // comptes connectés
  scheduled: boolean         // publication de test programmée
  status: string | null      // statut de la cible de test (SCHEDULED, PUBLISHED, FAILED…)
}

/** Questions posées pendant les 3 minutes d'attente, dans l'ordre. */
export const WAIT_STEPS: Step[] = ['palette', 'theme', 'notif', 'tour']
const ENDED = new Set(['PUBLISHED', 'FAILED', 'INBOX', 'CANCELLED'])

/** La question en cours. Après la mise en ligne, les petites questions encore sans réponse sont laissées de côté :
 *  la conversation passe au commentaire puis à la finalisation. */
export function nextStep(a: Answers, s: ServerView): Step {
  if (!a.who) return 'who'
  if (!a.count) return 'count'
  if (!a.platforms?.length) return 'platforms'
  if (!a.drive) return 'drive'
  if (!a.per_time) return 'per_time'
  if (!s.uploaded && !s.scheduled) return 'video'
  if (!a.typical) return 'typical'
  if (!a.caption) return 'caption'
  if (!a.caption_done) return 'caption_edit'
  if (!s.scheduled) return s.accounts ? 'schedule' : 'connect'
  if (!s.status || !ENDED.has(s.status)) {
    if (!a.palette) return 'palette'
    if (!a.theme) return 'theme'
    if (!a.notif) return 'notif'
    if (!a.tour_done) return 'tour'
    return 'waiting'
  }
  if (s.status === 'PUBLISHED' && !a.comment) return 'comment'
  return 'finalise'
}

/** Ordre des étapes, pour savoir lesquelles sont « passées » dans la conversation affichée. */
export const STEP_ORDER: Step[] = ['who', 'count', 'platforms', 'drive', 'per_time', 'video', 'typical', 'caption',
  'caption_edit', 'connect', 'schedule', 'palette', 'theme', 'notif', 'tour', 'waiting', 'comment', 'finalise']

/** Vrai si l'étape `step` est déjà derrière l'étape en cours `current`. */
export const isPast = (step: Step, current: Step) => STEP_ORDER.indexOf(step) < STEP_ORDER.indexOf(current)

/** Place libre annoncée, en Go (null : « je ne sais pas »). */
export function driveGb(d: DriveSpace | undefined): number | null {
  return d == null || d === 'unsure' ? null : Number(d)
}

/** L'offre au Go « bientôt » : proposée quand la personne n'a pas de place ou ne sait pas. */
export const offerPlan = (d: DriveSpace | undefined) => d === '0' || d === 'unsure'

// --------------------------------------------------- notifications ---

export interface NotifTypeLite { key: string; level: 'critique' | 'important' | 'info'; channels: Partial<Record<'phone' | 'web' | 'email', { on: boolean; locked: boolean }>> }

/** Réglage général « Tout » / « Seulement l'important » / « Le strict minimum » traduit en réglages par type
 *  (PATCH /api/cm/notifications/settings `prefs`) : téléphone et navigateur ; l'e-mail garde son réglage par défaut
 *  (seulement l'important) ; un canal impossible à couper n'est jamais envoyé. */
export function notifPrefs(types: NotifTypeLite[], choice: NotifChoice): Record<string, { phone?: boolean; web?: boolean }> {
  const out: Record<string, { phone?: boolean; web?: boolean }> = {}
  for (const ty of types) {
    const on = choice === 'all' || (choice === 'important' ? ty.level !== 'info' : ty.level === 'critique')
    const patch: { phone?: boolean; web?: boolean } = {}
    for (const c of ['phone', 'web'] as const) {
      const ch = ty.channels[c]
      if (ch && !ch.locked && ch.on !== on) patch[c] = on
    }
    if (Object.keys(patch).length) out[ty.key] = patch
  }
  return out
}

// ------------------------------------------------- mémoire de l'onglet ---

// Avant la création du compte provisoire (première réponse), et en secours si l'enregistrement échoue.
const KEY = 'cm.parcours.discussion'
export function loadLocal(): Answers {
  try { const v = JSON.parse(sessionStorage.getItem(KEY) || 'null'); return v && typeof v === 'object' ? v : {} } catch { return {} }
}
export function saveLocal(a: Answers) {
  try { sessionStorage.setItem(KEY, JSON.stringify(a)) } catch { /* stockage indisponible */ }
}
export function clearLocal() {
  try { sessionStorage.removeItem(KEY) } catch { /* stockage indisponible */ }
}

/** Réponses du serveur et de l'onglet réunies : celles du serveur l'emportent (autre onglet, autre essai). */
export function mergeAnswers(server: Answers | null | undefined, local: Answers): Answers {
  return { ...local, ...(server || {}) }
}

/** Hashtags tapés librement (« coiffure, #tuto  #Tuto ») -> liste propre, sans doublon. */
export function parseTags(raw: string): string[] {
  const out: string[] = []
  for (const w of raw.split(/[\s,;]+/)) {
    const tag = w.replace(/^#+/, '').replaceAll(/[^\p{L}\p{N}_]/gu, '')
    if (tag && !out.some(x => x.toLowerCase() === `#${tag}`.toLowerCase())) out.push(`#${tag}`)
  }
  return out.slice(0, 10)
}

/** Légende envoyée : le texte puis les hashtags absents du texte. */
export function withTags(caption: string, tags: string[]): string {
  const missing = tags.filter(tag => !caption.toLowerCase().includes(tag.toLowerCase()))
  return [caption.trim(), missing.join(' ')].filter(Boolean).join('\n\n')
}
