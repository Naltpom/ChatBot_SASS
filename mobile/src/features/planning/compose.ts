// Nouvelle publication : logique pure (mêmes règles que cm/src/pages/Composer.tsx).
// Options par plateforme, problèmes bloquants, corps de POST /api/cm/posts.
import type { Account, Config, CreatorInfo, Group } from '../../lib/api'

export interface TikTokOpts { mode: 'direct' | 'draft'; privacy: string; comment: boolean; duet: boolean; stitch: boolean
  commercial: boolean; yourBrand: boolean; branded: boolean; text: string
  /** Miniature : instant de la vidéo (ms) ; absent : TikTok choisit. */
  coverMs?: number | null
  /** Contenu généré par IA (étiquette TikTok). */
  aigc?: boolean }
export interface YouTubeOpts { title: string; description: string; privacy: string; kids: '' | 'yes' | 'no'; synthetic: boolean
  category: string; notify: boolean; tags: string }
/** Version d'essai Instagram en plus de la principale : vidéo (vide = celle de l'étape 1), couverture, légende. */
export interface TrialVersion { video: { uri: string; name: string; size: number } | null; cover: { uri: string; mime: string } | null; text: string }
export interface InstaOpts { text: string; feed: boolean; collaborators: string
  /** Couverture : instant de la vidéo (ms), sauf image envoyée à part ; absent : Instagram choisit. */
  coverMs?: number | null
  /** Reel d'essai (montré d'abord aux non-abonnés) : '' = Reel normal ; auto = partagé s'il marche. */
  trial?: '' | 'auto' | 'manual'; versions?: TrialVersion[] }
/** Versions d'un Reel d'essai, la principale comprise (CM_IG_TRIAL_MAX côté serveur). */
export const TRIAL_MAX = 3
export type Opts = TikTokOpts | YouTubeOpts | InstaOpts
export type CreatorState = CreatorInfo | 'loading' | { error: string }

/** Options de cible au format de l'API (brouillon préparé par l'assistant) → réglages de l'écran. */
export function fromApiOptions(k: string, v: Record<string, unknown>, base: Opts): Opts {
  const str = (x: unknown) => (typeof x === 'string' ? x : undefined)
  const bool = (x: unknown) => (typeof x === 'boolean' ? x : undefined)
  const num = (x: unknown) => (typeof x === 'number' ? x : undefined)
  if (k.startsWith('tiktok:')) {
    const b = base as TikTokOpts
    return { ...b, mode: v.mode === 'draft' ? 'draft' : b.mode, privacy: str(v.privacy_level) ?? b.privacy,
      comment: bool(v.allow_comment) ?? b.comment, duet: bool(v.allow_duet) ?? b.duet, stitch: bool(v.allow_stitch) ?? b.stitch,
      text: str(v.caption) ?? str(v.title) ?? b.text, coverMs: num(v.cover_timestamp_ms) ?? b.coverMs, aigc: bool(v.is_aigc) ?? b.aigc }
  }
  if (k.startsWith('youtube:')) {
    const b = base as YouTubeOpts
    return { ...b, title: str(v.title) ?? b.title, description: str(v.description) ?? b.description,
      tags: Array.isArray(v.tags) ? (v.tags as unknown[]).map(String).join(', ') : b.tags, privacy: str(v.privacy_status) ?? b.privacy,
      kids: typeof v.made_for_kids === 'boolean' ? (v.made_for_kids ? 'yes' : 'no') : b.kids,
      synthetic: bool(v.synthetic_media) ?? b.synthetic, category: str(v.category_id) ?? b.category }
  }
  const b = base as InstaOpts
  return { ...b, text: str(v.caption) ?? b.text, feed: bool(v.share_to_feed) ?? b.feed, coverMs: num(v.thumb_offset_ms) ?? b.coverMs,
    trial: v.trial === 'auto' || v.trial === 'manual' ? v.trial : b.trial }
}

export const accKey = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
export const YT_CATEGORIES: [string, string][] = [['10', 'Musique'], ['22', 'Personnes et blogs'], ['24', 'Divertissement'], ['27', 'Éducation'], ['26', 'Vie pratique et style']]
export const YT_PRIVACY: [string, string][] = [['public', 'Publique'], ['unlisted', 'Non répertoriée'], ['private', 'Privée']]
export const CAPTION_MAX = 2200

export function defaults(a: Pick<Account, 'platform' | 'can_direct'>): Opts {
  if (a.platform === 'tiktok') return { mode: a.can_direct === false ? 'draft' : 'direct', privacy: '', comment: false, duet: false, stitch: false, commercial: false, yourBrand: false, branded: false, text: '' }
  if (a.platform === 'youtube') return { title: '', description: '', privacy: 'public', kids: '', synthetic: false, category: '10', notify: true, tags: '' }
  return { text: '', feed: true, collaborators: '' }
}

/** Heure proposée : l'heure pile suivante. */
export function nextHour(now = new Date()): Date {
  const d = new Date(now.getTime() + 3600e3)
  d.setMinutes(0, 0, 0)
  return d
}

/** Créneaux de publication : tous les quarts d'heure (00, 15, 30, 45). */
export const SLOT_MIN = 15
/** Premier créneau possible : au moins 15 minutes après maintenant, arrondi au quart d'heure suivant. */
export function earliestSlot(now = new Date()): Date {
  const d = new Date(now.getTime() + SLOT_MIN * 60e3)
  const m = d.getMinutes(), extra = (SLOT_MIN - (m % SLOT_MIN)) % SLOT_MIN
  if (extra || d.getSeconds() || d.getMilliseconds()) d.setMinutes(m + (extra || (d.getSeconds() || d.getMilliseconds() ? SLOT_MIN : 0)), 0, 0)
  return d
}
/** Créneaux d'un jour, à partir du premier possible si c'est aujourd'hui. */
export function daySlots(day: Date, now = new Date()): Date[] {
  const start = new Date(day); start.setHours(0, 0, 0, 0)
  const min = earliestSlot(now).getTime(), out: Date[] = []
  for (let i = 0; i < (24 * 60) / SLOT_MIN; i++) {
    const d = new Date(start); d.setMinutes(i * SLOT_MIN)
    if (d.getDate() !== start.getDate()) break        // changement d'heure : pas de créneau du lendemain
    if (d.getTime() >= min) out.push(d)
  }
  return out
}
/** Ramène une heure sur un créneau valable : quart d'heure, et pas avant le premier créneau possible. */
export function toSlot(d: Date, now = new Date()): Date {
  const x = new Date(d)
  const m = x.getMinutes(), extra = (SLOT_MIN - (m % SLOT_MIN)) % SLOT_MIN
  x.setMinutes(m + extra, 0, 0)
  const min = earliestSlot(now)
  return x.getTime() < min.getTime() ? min : x
}

/** Compteurs de la légende. */
export const captionCount = (s: string) => ({ chars: s.length, tags: (s.match(/#/g) || []).length })

/** Pseudos des collaborateurs Instagram (séparés par virgules ou espaces, sans @). */
export const parseCollaborators = (s: string) => [...new Set(s.split(/[\s,;]+/).map(x => x.trim().replace(/^@/, '')).filter(Boolean))]

/** Comptes d'un groupe parmi ceux qu'on connaît. */
export function groupAccounts(g: Group, all: Account[]): Account[] {
  return all.filter(a => g.accounts.some(x => x.platform === a.platform && x.id === a.id))
}

/** Raison pour laquelle un compte ne peut pas être choisi (ou null). */
export const unavailable = (a: Pick<Account, 'can_publish' | 'needs_reconnect' | 'role'>) =>
  a.role === 'viewer' ? 'Lecture seule'
    : !a.can_publish ? `Indisponible${a.needs_reconnect ? ' : à reconnecter' : ''}` : null

/** Espace (propriétaire) où créer la publication : celui des comptes choisis ; `mixed` s'ils sont chez plusieurs propriétaires. */
export function postOrg(chosen: Pick<Account, 'org_id'>[], fallback: number | null): { org: number | null; mixed: boolean } {
  const orgs = new Set(chosen.map(a => (a.org_id === undefined ? fallback : a.org_id)))
  if (orgs.size > 1) return { org: fallback, mixed: true }
  return { org: orgs.size ? [...orgs][0] : fallback, mixed: false }
}

export interface ComposeState {
  hasVideo: boolean
  /** Taille du fichier envoyé depuis le téléphone (null : vidéo de la bibliothèque). */
  size: number | null
  /** Durée en secondes (null : inconnue). */
  duration: number | null
  title: string
  chosen: Account[]
  opts: Record<string, Opts>
  creators: Record<string, CreatorState | undefined>
  when: 'now' | 'at'
  at: Date
  sameTime: boolean
  times: Record<string, Date | undefined>
  /** Une image Instagram est envoyée à part (prioritaire sur l'instant choisi pour Instagram). */
  coverImage?: boolean
}

type Fmt = (n: number) => string

/** Problèmes bloquants, en général puis par compte. */
export function problems(s: ComposeState, config: Config | null, now = Date.now(), fmtSize: Fmt = b => `${b} o`,
  fmtDuration: Fmt = sec => `${sec} s`): string[] {
  const p = stepProblems(s, config, now, fmtSize, fmtDuration)
  return [...p.content.slice(0, 2), ...p.targets.slice(0, 2), ...p.content.slice(2), ...p.targets.slice(2), ...p.options]
}

/** Problèmes d'un compte (sans son nom), pour la fenêtre de validation et l'étape des réglages. */
export function accountProblems(a: Account, s: Pick<ComposeState, 'opts' | 'creators' | 'duration'>, config: Config | null,
  fmtDuration: Fmt = sec => `${sec} s`): string[] {
  const k = accKey(a), o = s.opts[k], out: string[] = []
  if (!o) return out
  if (a.platform === 'tiktok') {
    const t = o as TikTokOpts, ci = s.creators[k]
    if (ci === 'loading') out.push(`options du compte en cours de lecture…`)
    else if (!ci || 'error' in ci) out.push(`options du compte TikTok illisibles.`)
    else if (!ci.can_post) out.push(`${ci.message || 'publication impossible sur ce compte.'}`)
    else {
      const max = Math.min(ci.creator?.max_video_post_duration_sec || 600, 600)
      if (s.duration != null && s.duration > max) out.push(`vidéo trop longue (${fmtDuration(max)} au plus sur ce compte).`)
      if (t.mode === 'direct' && !t.privacy) out.push(`choisissez qui peut voir la vidéo.`)
      if (t.mode === 'direct' && t.commercial && !t.yourBrand && !t.branded) out.push(`indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux.`)
    }
  } else if (a.platform === 'youtube') {
    const y = o as YouTubeOpts
    if (!y.kids) out.push(`indiquez si la vidéo est conçue pour les enfants.`)
    if (s.duration != null && s.duration > (config?.youtube_max_duration_sec || 180)) out.push(`vidéo trop longue pour un Short (3 min au plus).`)
  } else {
    if (s.duration != null && (s.duration < 3 || s.duration > (config?.instagram_max_duration_sec || 900))) out.push(`un Reel dure de 3 s à 15 min.`)
    if (parseCollaborators((o as InstaOpts).collaborators).length > 3) out.push(`3 collaborateurs au plus.`)
  }
  return out
}

/** Problèmes rangés par étape du parcours : 1 contenu, 2 comptes et heure, 3 réglages par réseau. */
export function stepProblems(s: ComposeState, config: Config | null, now = Date.now(), fmtSize: Fmt = b => `${b} o`,
  fmtDuration: Fmt = sec => `${sec} s`): { content: string[]; targets: string[]; options: string[] } {
  const content: string[] = [], targets: string[] = [], out: string[] = []
  if (!s.hasVideo) content.push('Choisissez une vidéo.')
  if (!s.title.trim()) content.push('Donnez un titre à la publication.')
  if (!s.chosen.length) targets.push('Choisissez au moins un compte.')
  if (postOrg(s.chosen, null).mixed) targets.push('Choisissez des comptes d’un même propriétaire (une publication par propriétaire).')
  if (s.size != null && config && s.size > config.max_upload_bytes) content.push(`Vidéo trop volumineuse (${fmtSize(config.max_upload_bytes)} au plus).`)
  const soon = (d: Date) => (d.getTime() < now - 60000 ? 'déjà passée' : d.getTime() < earliestSlot(new Date(now)).getTime() - 60000 ? 'trop proche (15 minutes d’avance au minimum)' : null)
  if (s.when === 'at' && s.sameTime && soon(s.at)) targets.push(soon(s.at) === 'déjà passée' ? "L'heure choisie est déjà passée." : `L'heure choisie est ${soon(s.at)}.`)
  for (const a of s.chosen) {
    const k = accKey(a), n = a.name || a.platform
    for (const p of accountProblems(a, s, config, fmtDuration)) out.push(`${n} : ${p}`)
    const own = s.times[k]
    if (s.when === 'at' && !s.sameTime && own && soon(own)) targets.push(`${n} : l'heure choisie est ${soon(own)}.`)
  }
  return { content, targets, options: out }
}

/** Faut-il passer par l'étape des réglages ? Oui pour TikTok en publication directe (la visibilité se choisit
 *  toujours à la main, règles TikTok) ou si un compte a un réglage obligatoire à remplir ; sinon « Planifier » direct. */
export function needsOptions(chosen: Account[], opts: Record<string, Opts>): boolean {
  return chosen.some(a => {
    const o = opts[accKey(a)]
    if (!o) return false
    if (a.platform === 'youtube') return !(o as YouTubeOpts).kids
    if (a.platform === 'tiktok') return (o as TikTokOpts).mode === 'direct'
    return false
  })
}

/** Ordre des champs de date dans la langue (jour/mois/année) : ex. fr → d m y, en-US → m d y, ja → y m d. */
export function dateOrder(locale?: string): ('day' | 'month' | 'year')[] {
  try {
    const parts = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(new Date(2026, 10, 25))
    const order = parts.map(p => p.type).filter((t): t is 'day' | 'month' | 'year' => t === 'day' || t === 'month' || t === 'year')
    if (order.length === 3) return order
  } catch { /* Intl incomplet */ }
  return ['day', 'month', 'year']
}

/** Date complète en toutes lettres, dans la langue : « lundi 30 novembre 2026 à 19:10 ». */
export function longDate(d: Date, locale?: string): string {
  try {
    return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d)
  } catch { return d.toString() }
}

/** Date construite depuis les 5 champs (null si invalide : 31 février, 25 h…). */
export function fromParts(p: { day: number; month: number; year: number; hour: number; minute: number }): Date | null {
  const d = new Date(p.year, p.month - 1, p.day, p.hour, p.minute, 0, 0)
  if ([p.day, p.month, p.year, p.hour, p.minute].some(x => !Number.isFinite(x))) return null
  if (d.getFullYear() !== p.year || d.getMonth() !== p.month - 1 || d.getDate() !== p.day || d.getHours() !== p.hour || d.getMinutes() !== p.minute) return null
  return d
}

/** Publication déjà prévue (ou publiée) sur un compte, vue depuis le calendrier. */
export interface Nearby { at: Date; title: string; minutes: number }

/** Pour chaque compte choisi : ses autres publications le même jour, et l'écart en minutes avec l'heure choisie. */
export function nearbyPosts(items: { kind: string; platform: string; account_id: number; at: string; title?: string | null; status?: string }[],
  chosen: Pick<Account, 'platform' | 'id'>[], timeOf: (k: string) => Date): Record<string, Nearby[]> {
  const out: Record<string, Nearby[]> = {}
  for (const a of chosen) {
    const k = accKey(a), t = timeOf(k)
    out[k] = items
      .filter(i => i.platform === a.platform && i.account_id === a.id && i.status !== 'failed' && i.status !== 'cancelled')
      .map(i => ({ at: new Date(i.at), title: i.title || 'Sans titre', minutes: Math.round(Math.abs(new Date(i.at).getTime() - t.getTime()) / 60000) }))
      .filter(x => x.at.toDateString() === t.toDateString())
      .sort((x, y) => x.at.getTime() - y.at.getTime())
  }
  return out
}

/** Comptes qui auront une autre publication à moins d'une heure de celle-ci. */
export const tooClose = (near: Record<string, Nearby[]>) => Object.keys(near).filter(k => near[k].some(x => x.minutes < 60))

/** Une cible de POST /posts. */
export function buildTarget(a: Account, o: Opts, s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times' | 'coverImage'>) {
  const k = accKey(a)
  const scheduled_at = s.when === 'now' ? null : (s.sameTime ? s.at : (s.times[k] || s.at)).toISOString()
  if (a.platform === 'tiktok') {
    const t = o as TikTokOpts
    return { platform: a.platform, account_id: a.id, scheduled_at, options: {
      mode: t.mode, privacy_level: t.mode === 'direct' ? t.privacy : null, allow_comment: t.comment, allow_duet: t.duet,
      allow_stitch: t.stitch, brand_organic: t.commercial && t.yourBrand, brand_content: t.commercial && t.branded,
      ...(t.mode === 'direct' && t.coverMs != null ? { cover_timestamp_ms: Math.round(t.coverMs) } : {}),
      ...(t.mode === 'direct' && t.aigc ? { is_aigc: true } : {}),
      ...(t.text.trim() ? { title: t.text } : {}) } }
  }
  if (a.platform === 'youtube') {
    const y = o as YouTubeOpts
    return { platform: a.platform, account_id: a.id, scheduled_at, options: {
      ...(y.title.trim() ? { title: y.title.trim() } : {}), ...(y.description.trim() ? { description: y.description } : {}),
      tags: y.tags.split(',').map(x => x.trim()).filter(Boolean), privacy_status: y.privacy, made_for_kids: y.kids === 'yes',
      synthetic_media: y.synthetic, category_id: y.category, notify_subscribers: y.notify } }
  }
  const i = o as InstaOpts
  const collaborators = parseCollaborators(i.collaborators)
  return { platform: a.platform, account_id: a.id, scheduled_at, options: {
    share_to_feed: i.feed, ...(i.coverMs != null && !s.coverImage ? { thumb_offset_ms: Math.round(i.coverMs) } : {}),
    ...(i.text.trim() ? { caption: i.text } : {}), ...(collaborators.length ? { collaborators } : {}),
    ...(i.trial ? { trial: i.trial } : {}) } }
}

/** Corps de POST /api/cm/posts : vidéo du téléphone (file_name + video_size) ou de la bibliothèque (asset_id). */
export function buildBody(org: number | null, s: ComposeState & { caption: string; rights?: string; rightsNote?: string },
  video: { kind: 'file'; name: string; size: number } | { kind: 'asset'; id: number }) {
  const targets = s.chosen.map(a => buildTarget(a, s.opts[accKey(a)] || defaults(a), s))
  const rights = s.rights ? { rights: s.rights, ...(s.rightsNote?.trim() ? { rights_note: s.rightsNote.trim() } : {}) } : {}
  const base = { org_id: org, title: s.title.trim(), caption: s.caption, ...rights, targets }
  return video.kind === 'asset' ? { ...base, asset_id: video.id } : { ...base, file_name: video.name, video_size: video.size }
}

/** Jour (AAAA-MM-JJ) à montrer dans le planning après l'envoi. */
export function landingDay(s: Pick<ComposeState, 'when' | 'at' | 'sameTime' | 'times' | 'chosen'>, now = new Date()): string {
  let d = now
  if (s.when === 'at') {
    const all = s.sameTime ? [s.at] : s.chosen.map(a => s.times[accKey(a)] || s.at)
    d = all.reduce((m, x) => (x < m ? x : m), all[0] || s.at)
  }
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** Nom de fichier : celui de la galerie, sinon tiré de l'adresse (avec une extension vidéo). */
export function fileNameOf(uri: string, fileName?: string | null, mime?: string | null): string {
  const raw = fileName || decodeURIComponent(uri.split('/').pop() || '') || 'video'
  if (/\.(mp4|mov|webm|m4v)$/i.test(raw)) return raw
  return `${raw.replace(/\.[^.]+$/, '')}.${mime === 'video/quicktime' ? 'mov' : mime === 'video/webm' ? 'webm' : 'mp4'}`
}

/** Titre proposé à partir du nom de fichier. */
export const titleFromFile = (name: string) => name.replace(/\.[^.]+$/, '').slice(0, 100)

/** Ce qui partira sur un compte, ligne par ligne (fenêtre de validation avant de planifier). */
export function recapOf(a: Pick<Account, 'platform'>, o: Opts, common: { title: string; caption: string },
  extra: { privacyLabel?: (v: string) => string; coverImage?: boolean; fmtMs?: (ms: number) => string } = {}): [string, string][] {
  const ms = (v: number | null | undefined) => (v == null ? 'choisie par le réseau' : `image à ${extra.fmtMs ? extra.fmtMs(v) : `${(v / 1000).toFixed(2)} s`}`)
  const yes = (b: boolean) => (b ? 'oui' : 'non')
  if (a.platform === 'tiktok') {
    const t = o as TikTokOpts
    if (t.mode === 'draft') return [['Mode', 'brouillon dans l’app TikTok'], ['Légende', 'à écrire dans l’app']]
    const allow = [t.comment && 'commentaires', t.duet && 'duos', t.stitch && 'collages'].filter(Boolean).join(', ')
    return [
      ['Légende', (t.text || common.caption || common.title).trim() || '—'],
      ['Visibilité', t.privacy ? (extra.privacyLabel ? extra.privacyLabel(t.privacy) : t.privacy) : 'à choisir'],
      ['Autorisés', allow || 'rien'],
      ['Miniature', ms(t.coverMs)],
      ['Contenu IA', yes(!!t.aigc)],
      ...(t.commercial ? [['Contenu commercial', [t.yourBrand && 'votre marque', t.branded && 'contenu de marque'].filter(Boolean).join(' + ') || 'à préciser'] as [string, string]] : []),
    ]
  }
  if (a.platform === 'youtube') {
    const y = o as YouTubeOpts
    return [
      ['Titre', (y.title || common.title).trim() || '—'],
      ['Description', (y.description || common.caption).trim() || '—'],
      ['Visibilité', YT_PRIVACY.find(([v]) => v === y.privacy)?.[1] || y.privacy],
      ['Catégorie', YT_CATEGORIES.find(([v]) => v === y.category)?.[1] || y.category],
      ['Pour les enfants', y.kids ? yes(y.kids === 'yes') : 'à indiquer'],
      ['Contenu IA', yes(y.synthetic)],
      ['Miniature', 'choisie par YouTube'],
    ]
  }
  const i = o as InstaOpts
  const collab = parseCollaborators(i.collaborators)
  return [
    ['Légende', (i.text || common.caption).trim() || '—'],
    ['Fil', i.feed ? 'Reel + fil' : 'Reel seulement'],
    ...(collab.length ? [['Collaborateurs', collab.map(x => `@${x}`).join(', ')] as [string, string]] : []),
    ['Couverture', extra.coverImage ? 'image envoyée à part' : ms(i.coverMs)],
    ...(i.trial ? [['Reel d’essai', `${1 + (i.versions || []).length} version(s), montrées d’abord aux non-abonnés · ${i.trial === 'auto' ? 'partage automatique s’il marche' : 'partage depuis Instagram'}`] as [string, string]] : []),
  ]
}
