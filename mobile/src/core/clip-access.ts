// FICHIER COPIÉ depuis shared/cm-core/clip-access.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : droits d'une personne (onglets, sources d'une vidéo), limites des invités et dépenses par personne,
// communs au site et à l'app (contrat : docs/PROTO_CUT.md, « Accès et limites »). Sans interface ; libellés en
// français comme dans clip.ts.
import type { ClipAccess, ClipQuota, CostUser, GuestLimitKey, LaunchSettings, Settings, Source } from './clip.ts'

// --------------------------------------------------------------------------- droits

export interface ClipRights { clip: boolean; relay: boolean; admin: boolean }

/** Droits d'après `/config` (`apps.clip`, `features.clip_relay`) et l'admin de CM ; `access` de GET /settings fait foi
 *  une fois lu (sa réponse prouve Clip). Un admin de CM a toujours Clip et la recherche. */
export function clipRights(o: { appsClip?: boolean | null; clipRelay?: boolean | null; admin?: boolean | null; access?: ClipAccess | null }): ClipRights {
  const admin = o.access ? o.access.admin : !!o.admin
  const clip = admin || !!o.access || !!o.appsClip
  const relay = clip && (admin || (o.access ? o.access.relay : !!o.clipRelay))
  return { clip, relay, admin }
}

export type ClipTab = 'nouveau' | 'projets' | 'reglages'
export const CLIP_TAB_LABEL: Record<ClipTab, string> = { nouveau: 'Nouveau', projets: 'Projets', reglages: 'Réglages' }

/** Onglets permis : Nouveau et Projets avec Clip ; Réglages (réglages globaux, dépenses, limites des invités) pour un
 *  admin de CM seulement. */
export function clipTabs(r: ClipRights): ClipTab[] {
  if (!r.clip) return []
  return r.admin ? ['nouveau', 'projets', 'reglages'] : ['nouveau', 'projets']
}

/** Onglet ouvert d'après `?onglet=` : un onglet inconnu ou non permis ouvre Nouveau. */
export function clipTabOf(raw: string | null | undefined, r: ClipRights): ClipTab {
  const tab = clipTabs(r).find(x => x === raw)
  return tab ?? 'nouveau'
}

/** Sources d'une vidéo : `upload` = fichier importé ; `url_upload` = fiche d'un lien + fichier importé. */
export type ClipSource = 'upload' | 'search' | 'filters' | 'trending' | 'url' | 'url_upload'

/** Sources permises : l'import d'un fichier avec Clip ; recherche, filtres, tendances, lien et « lien + fichier » (la
 *  fiche se lit par yt-dlp ou le relais du PC) seulement avec « recherche et liens ». */
export function clipSources(r: ClipRights): ClipSource[] {
  if (!r.clip) return []
  return r.relay ? ['upload', 'search', 'filters', 'trending', 'url', 'url_upload'] : ['upload']
}
export const canUseSource = (r: ClipRights, s: ClipSource): boolean => clipSources(r).includes(s)

/** Réglages complets d'un admin de CM. */
export const isAdminSettings = (s: LaunchSettings): s is Settings => s.access.admin === true

/** Claude disponible au lancement : la clé enregistrée pour un admin ; un invité ne voit rien de la clé, Claude est
 *  supposé là (sans clé, l'API choisit les moments sans IA). */
export const claudeReady = (s: LaunchSettings | null | undefined): boolean => !!s && (isAdminSettings(s) ? s.has_key : true)

// --------------------------------------------------------------------------- erreurs

export const CLIP_ERROR = { off: 'clip_off', relayOff: 'clip_relay_off', quota: 'clip_quota', adminOnly: 'admin_only' } as const
export type ClipErrorCode = (typeof CLIP_ERROR)[keyof typeof CLIP_ERROR]
const CODES = new Set<string>(Object.values(CLIP_ERROR))

/** Code d'un refus de Clip Maker lu dans `detail` d'une erreur (403 ou 429) ; le message s'affiche tel quel. */
export function clipErrorCode(detail: unknown): ClipErrorCode | null {
  const code = detail && typeof detail === 'object' ? (detail as { code?: unknown }).code : null
  return typeof code === 'string' && CODES.has(code) ? code as ClipErrorCode : null
}

// --------------------------------------------------------------------------- limites des invités

export interface QuotaLine { text: string; vars: Record<string, number>; tone: 'muted' | 'warn' | 'danger' }

const plural = (n: number, one: string, many: string) => n > 1 ? many : one

/** Un lancement reste possible aujourd'hui (projets, minutes, projet en cours) ; toujours vrai pour un admin. */
export const canLaunch = (q: ClipQuota | null | undefined): boolean =>
  !q || (q.left.projects > 0 && q.left.minutes > 0 && q.left.active > 0)

/** Écran Nouveau d'un invité : ce qui reste aujourd'hui (« 2 projets, 75 min ») et la durée par vidéo, ou ce qui bloque
 *  le lancement, dans les mots des refus de l'API ; rien pour un admin (`quota` null). */
export function quotaLines(q: ClipQuota | null | undefined): QuotaLine[] {
  if (!q) return []
  const { limits, left } = q
  if (left.projects <= 0) {
    const n = limits.projects_day
    return [{ text: plural(n, 'Limite du jour atteinte : {n} projet par jour. De nouveau possible demain.',
                              'Limite du jour atteinte : {n} projets par jour. De nouveau possible demain.'), vars: { n }, tone: 'danger' }]
  }
  if (left.minutes <= 0) {
    return [{ text: 'Limite du jour atteinte : {n} min de vidéo par jour. De nouveau possible demain.', vars: { n: limits.minutes_day }, tone: 'danger' }]
  }
  const projects = left.projects, minutes = Math.floor(left.minutes)
  const lines: QuotaLine[] = [
    { text: plural(projects, 'Reste aujourd’hui : {projects} projet, {minutes} min', 'Reste aujourd’hui : {projects} projets, {minutes} min'),
      vars: { projects, minutes }, tone: 'muted' },
    { text: '{n} min au plus par vidéo.', vars: { n: limits.minutes_video }, tone: 'muted' },
  ]
  if (left.active <= 0) {
    const n = limits.active
    lines.push({ text: plural(n, 'Un projet en file ou en cours : le suivant pourra partir à sa fin.',
                                 '{n} projets en file ou en cours : le suivant pourra partir à la fin de l’un d’eux.'), vars: { n }, tone: 'warn' })
  }
  return lines
}

/** Vidéo dont la durée est connue et dépasse ce qui est permis : limite des réglages, puis pour un invité minutes par
 *  vidéo et minutes qui restent aujourd'hui (la plus basse l'emporte). */
export function sourceTooLong(source: Pick<Source, 'duration'> | null | undefined, s: Pick<LaunchSettings, 'max_source_min' | 'quota'> | null | undefined): QuotaLine | null {
  if (!s || !source?.duration) return null
  const limits: [number, string][] = [[s.max_source_min, 'Vidéo plus longue que la limite ({n} min).']]
  if (s.quota) {
    limits.push([s.quota.limits.minutes_video, 'Vidéo trop longue : {n} min au plus par vidéo.'])
    limits.push([Math.floor(s.quota.left.minutes), 'Vidéo plus longue que ce qui reste aujourd’hui ({n} min).'])
  }
  const [n, text] = limits.reduce((a, b) => b[0] < a[0] ? b : a)
  return source.duration > n * 60 ? { text, vars: { n }, tone: 'danger' } : null
}

/** Réglages « Limites des invités », bornes de l'API (`PUT /settings`). */
export const GUEST_LIMITS: readonly { key: GuestLimitKey; label: string; hint: string; min: number; max: number }[] = [
  { key: 'guest_projects_day', label: 'Projets lancés par jour', hint: 'Jour de Paris.', min: 1, max: 50 },
  { key: 'guest_active', label: 'Projets en file ou en cours à la fois', hint: 'Rendu des clips validés compris.', min: 1, max: 5 },
  { key: 'guest_minutes_day', label: 'Minutes de vidéo par jour', hint: 'Durée des vidéos lancées.', min: 1, max: 1440 },
  { key: 'guest_minutes_video', label: 'Minutes au plus par vidéo', hint: 'Une vidéo plus longue est refusée.', min: 1, max: 240 },
  { key: 'guest_claude_day', label: 'Appels de Claude à la demande par jour',
    hint: 'Nouvelle sélection, idées de consignes, montage proposé, dérush, relecture des clips. 0 : aucun.', min: 0, max: 500 },
  { key: 'guest_keep', label: 'Projets gardés par personne', hint: 'Au-delà, ses projets les plus anciens sont effacés.', min: 1, max: 40 },
]

/** Valeur saisie d'une limite : un entier dans ses bornes, sinon null (rien n'est enregistré). */
export function guestLimitValue(key: GuestLimitKey, raw: string): number | null {
  const def = GUEST_LIMITS.find(l => l.key === key)
  const text = raw.trim()
  if (!def || !/^\d+$/.test(text)) return null
  const v = Number(text)
  return v >= def.min && v <= def.max ? v : null
}

// --------------------------------------------------------------------------- dépenses par personne

/** Nom affiché d'une personne dans les dépenses : son nom, sinon son e-mail, tels quels ; sans les deux, une phrase à
 *  traduire (numéro de la personne, ou appels sans personne connue). */
export function costUserLabel(u: Pick<CostUser, 'user_id' | 'name' | 'email'>): { name: string } | { text: string; vars: Record<string, number> } {
  if (u.user_id == null) return { text: 'Sans personne connue', vars: {} }
  const name = u.name || u.email
  return name ? { name } : { text: 'Personne n° {id}', vars: { id: u.user_id } }
}
